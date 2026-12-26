"""Durable task wall-clock intervals, independent of token/cost events."""
import asyncio
import contextvars
import inspect
import json
import logging
import threading
import time
import uuid
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path

logger = logging.getLogger("novelflow.usage.runtime")
TIME_FILE = Path(__file__).resolve().parent.parent / "data" / "processing_time.jsonl"
HEARTBEAT_SECONDS = 10
_lock = threading.RLock()
_current = contextvars.ContextVar("processing_interval", default=None)
_latest: dict[str, dict] = {}
_active: dict[str, tuple[dict, float]] = {}
_loaded = False


def _now():
    return datetime.now(timezone.utc).isoformat()


def _load():
    global _loaded
    with _lock:
        if _loaded:
            return
        if TIME_FILE.exists():
            with TIME_FILE.open(encoding="utf-8") as handle:
                for line in handle:
                    try:
                        record = json.loads(line)
                        if not isinstance(record, dict) or not isinstance(record.get("run_id"), str) or not isinstance(record.get("elapsed_ms"), (int, float)) or record["elapsed_ms"] < 0:
                            raise ValueError("Invalid duration record")
                        _latest[record["run_id"]] = record
                    except (ValueError, TypeError):
                        logger.warning("Skipping malformed processing-time record")
        _loaded = True


def _persist(record):
    with _lock:
        TIME_FILE.parent.mkdir(parents=True, exist_ok=True)
        with TIME_FILE.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        _latest[record["run_id"]] = dict(record)


def _snapshot(record, started):
    return {**record, "elapsed_ms": max(0, int((time.monotonic() - started) * 1000)), "updated_at": _now()}


@asynccontextmanager
async def processing_scope(project_id: str, file_id: str = "", operation: str = "translation"):
    """Nested tasks sharing a file inherit the outer timer instead of billing twice."""
    if not project_id:
        yield
        return
    parent = _current.get()
    with _lock:
        existing = _active.get(parent)
    if existing and existing[0]["project_id"] == project_id and existing[0]["file_id"] == file_id:
        yield
        return
    _load()
    run_id = uuid.uuid4().hex
    timestamp = _now()
    record = {"run_id": run_id, "project_id": project_id, "file_id": file_id, "operation": operation,
              "status": "running", "started_at": timestamp, "updated_at": timestamp, "elapsed_ms": 0}
    started = time.monotonic()
    _persist(record)
    with _lock:
        _active[run_id] = (record, started)
    token = _current.set(run_id)

    async def heartbeat():
        while True:
            await asyncio.sleep(HEARTBEAT_SECONDS)
            try:
                _persist(_snapshot(record, started))
            except OSError:
                logger.exception("Could not checkpoint processing time")

    task = asyncio.create_task(heartbeat())
    status = "completed"
    try:
        yield
    except asyncio.CancelledError:
        status = "cancelled"
        raise
    except BaseException:
        status = "failed"
        raise
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        final = {**_snapshot(record, started), "status": status}
        try:
            _persist(final)
        except OSError:
            logger.exception("Could not save final processing time")
            with _lock:
                _latest[run_id] = final  # keep live-session accounting even if disk fails
        finally:
            with _lock:
                _active.pop(run_id, None)
            _current.reset(token)


def track_processing(function):
    signature = inspect.signature(function)

    @wraps(function)
    async def run(*args, **kwargs):
        arguments = signature.bind(*args, **kwargs).arguments
        project = arguments.get("project") or {}
        data = arguments.get("data")
        project_id = project.get("id", "") or arguments.get("project_id", "") or getattr(arguments.get("self"), "project_id", "")
        file_id = arguments.get("file_id", "") or (data.get("file_id", "") if isinstance(data, dict) else getattr(data, "file_id", ""))
        async with processing_scope(project_id, file_id, function.__name__):
            return await function(*args, **kwargs)
    return run


def _bucket():
    return {"elapsed_ms": 0, "run_count": 0, "active_runs": 0, "interrupted_runs": 0}


def summary(project_id: str | None = None):
    _load()
    with _lock:
        records = {key: dict(value) for key, value in _latest.items()}
        for run_id, (record, started) in _active.items():
            records[run_id] = _snapshot(record, started)
        active_ids = set(_active)
    total, by_file, unassigned = _bucket(), {}, _bucket()
    first = None
    for record in records.values():
        if project_id and record.get("project_id") != project_id:
            continue
        running = record["run_id"] in active_ids
        interrupted = record.get("status") == "running" and not running
        file_id = record.get("file_id", "")
        bucket = by_file.setdefault(file_id, _bucket()) if file_id else unassigned
        for group in (total, bucket):
            group["elapsed_ms"] += int(record["elapsed_ms"])
            group["run_count"] += 1
            group["active_runs"] += int(running)
            group["interrupted_runs"] += int(interrupted)
        timestamp = record.get("started_at")
        if timestamp and (first is None or timestamp < first):
            first = timestamp
    return {**total, "tracking_started_at": first, "by_file": by_file, "unassigned": unassigned}
