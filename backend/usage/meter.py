"""Durable request usage, attributed by async context and priced at record time."""

import contextvars
import json
import logging
import threading
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .pricing import cost as compute_cost, pricing_status

logger = logging.getLogger("novelflow.usage.meter")
USAGE_DIR = Path(__file__).resolve().parent.parent / "data"
USAGE_FILE = USAGE_DIR / "usage.jsonl"
_lock = threading.RLock()
_ctx_var = contextvars.ContextVar("usage_ctx", default={})
_events: list[dict] = []
_loaded = False


def _breakdown():
    return {kind: {"input_tokens": 0, "output_tokens": 0, "cache_tokens": 0,
                   "estimated_input_tokens": 0, "estimated_output_tokens": 0,
                   "event_count": 0, "cost": 0.0, "estimated_cost": 0.0,
                   "unpriced_count": 0, "approximate_count": 0}
            for kind in ("cloud", "local", "unknown")}


def _add(breakdown, event):
    local = event.get("is_local")
    bucket = breakdown["local" if local is True else "cloud" if local is False else "unknown"]
    estimated = bool(event.get("estimated"))
    prefix = "estimated_" if estimated else ""
    bucket[prefix + "input_tokens"] += event.get("input_tokens", 0)
    bucket[prefix + "output_tokens"] += event.get("output_tokens", 0)
    if not estimated:
        bucket["cache_tokens"] += event.get("cache_tokens", 0)
    bucket["event_count"] += 1
    bucket["estimated_cost" if estimated else "cost"] += event.get("cost", 0) or 0
    status = event.get("pricing_status", "legacy")
    if local is not True and status in {"unknown", "legacy"}:
        bucket["unpriced_count"] += 1
    if status == "fallback":
        bucket["approximate_count"] += 1


def track_usage(function):
    """Scope file/project entry points; child tasks inherit attribution, callers do not."""
    import inspect
    from functools import wraps
    signature = inspect.signature(function)

    @wraps(function)
    async def run(*args, **kwargs):
        bound = signature.bind(*args, **kwargs).arguments
        project = bound.get("project") or {}
        project_id = project.get("id", "") or bound.get("project_id", "") or getattr(bound.get("self"), "project_id", "")
        data = bound.get("data") or bound.get("req")
        project_id = project_id or (data.get("project_id", "") if isinstance(data, dict) else getattr(data, "project_id", "")) or ""
        file_id = bound.get("file_id", "") or (data.get("file_id", "") if isinstance(data, dict) else getattr(data, "file_id", ""))
        with UsageMeter.scope(project_id, file_id):
            return await function(*args, **kwargs)
    return run


class UsageMeter:
    @staticmethod
    def set_context(project_id: str | None = None, role: str | None = None,
                    file_id: str | None = None) -> None:
        ctx = dict(_ctx_var.get())
        for key, value in (("project_id", project_id), ("role", role), ("file_id", file_id)):
            if value is not None:
                ctx[key] = value
        _ctx_var.set(ctx)

    @staticmethod
    @contextmanager
    def scope(project_id: str, file_id: str = "", role: str = ""):
        token = _ctx_var.set({"project_id": project_id, "file_id": file_id, "role": role})
        try:
            yield
        finally:
            _ctx_var.reset(token)

    @staticmethod
    def get_context() -> dict:
        return dict(_ctx_var.get())

    @staticmethod
    def _ensure_loaded() -> None:
        global _loaded
        with _lock:
            if _loaded:
                return
            if USAGE_FILE.exists():
                try:
                    with USAGE_FILE.open(encoding="utf-8") as handle:
                        for line in handle:
                            try:
                                event = json.loads(line)
                                if isinstance(event, dict):
                                    _events.append(event)
                            except ValueError:
                                logger.warning("Skipping malformed usage event")
                except OSError:
                    logger.warning("Failed to load usage log", exc_info=True)
                    raise
            _loaded = True

    @staticmethod
    def record(model: str, input_tokens: int, output_tokens: int, cache_tokens: int = 0,
               role: str = "", project_id: str = "", estimated: bool = False,
               file_id: str | None = None, provider: str = "", is_local: bool | None = None,
               cache_creation_tokens: int = 0) -> dict:
        if min(input_tokens, output_tokens, cache_tokens, cache_creation_tokens) < 0 or cache_tokens > input_tokens:
            raise ValueError("Invalid token counts")
        ctx = UsageMeter.get_context()
        status = "local" if is_local is True else pricing_status(model)
        # Input counts include cache hits. Charge cached input only once.
        cst = 0.0 if is_local is True else compute_cost(model, input_tokens - cache_tokens, output_tokens, cache_tokens)
        if cache_creation_tokens and status not in {"unknown", "local"}:
            status = "fallback"  # provider-specific cache-write rate is not known
        event = {"ts": datetime.now(timezone.utc).isoformat(), "model": model,
                 "role": role or ctx.get("role", ""), "project_id": project_id or ctx.get("project_id", ""),
                 "file_id": ctx.get("file_id", "") if file_id is None else file_id,
                 "provider": provider, "is_local": is_local,
                 "input_tokens": input_tokens, "output_tokens": output_tokens, "cache_tokens": cache_tokens,
                 "cache_creation_tokens": cache_creation_tokens, "cost": cst,
                 "pricing_status": status, "estimated": estimated}
        UsageMeter._ensure_loaded()
        with _lock:
            USAGE_FILE.parent.mkdir(parents=True, exist_ok=True)
            with USAGE_FILE.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(event, ensure_ascii=False) + "\n")
            _events.append(event)
        return event

    @staticmethod
    def summary(project_id: Optional[str] = None) -> dict:
        UsageMeter._ensure_loaded()
        breakdown, unassigned, by_file = _breakdown(), _breakdown(), {}
        by_model = defaultdict(lambda: {"input_tokens": 0, "output_tokens": 0,
                                        "cache_tokens": 0, "cost": 0.0, "count": 0})
        by_project = defaultdict(lambda: {"input_tokens": 0, "output_tokens": 0,
                                          "cache_tokens": 0, "cost": 0.0, "count": 0})
        totals = {"total_cost": 0.0, "total_input_tokens": 0, "total_output_tokens": 0,
                  "total_cache_tokens": 0, "event_count": 0}
        with _lock:
            events = list(_events)
        for event in events:
            if project_id and event.get("project_id") != project_id:
                continue
            _add(breakdown, event)
            file_id = event.get("file_id", "")
            _add(by_file.setdefault(file_id, _breakdown()) if file_id else unassigned, event)
            model = by_model[event.get("model", "unknown")]
            proj_key = event.get("project_id") or "_standalone"
            proj = by_project[proj_key]
            for key in ("input_tokens", "output_tokens", "cache_tokens"):
                value = event.get(key, 0)
                totals["total_" + key] += value
                model[key] += value
                proj[key] += value
            cst = event.get("cost", 0) or 0
            totals["total_cost"] += cst
            model["cost"] += cst
            model["count"] += 1
            proj["cost"] += cst
            proj["count"] += 1
            totals["event_count"] += 1
        totals["total_cost"] = round(totals["total_cost"], 6)
        for proj_data in by_project.values():
            proj_data["cost"] = round(proj_data["cost"], 6)
        for group in (breakdown, unassigned, *by_file.values()):
            for bucket in group.values():
                for key in ("cost", "estimated_cost"):
                    bucket[key] = round(bucket[key], 6)
        return {**totals, "by_model": dict(by_model), "by_project": dict(by_project),
                "breakdown": breakdown, "by_file": by_file, "unassigned": unassigned,
                "is_local": totals["event_count"] > 0 and breakdown["local"]["event_count"] == totals["event_count"]}

    @staticmethod
    def history(limit: int = 100, project_id: Optional[str] = None) -> list[dict]:
        UsageMeter._ensure_loaded()
        with _lock:
            return [dict(event) for event in reversed(_events)
                    if not project_id or event.get("project_id") == project_id][:max(0, limit)]

    @staticmethod
    def reset(project_id: Optional[str] = None) -> int:
        global _events
        UsageMeter._ensure_loaded()
        with _lock:
            remaining = [event for event in _events if project_id and event.get("project_id") != project_id]
            removed = len(_events) - len(remaining)
            USAGE_FILE.parent.mkdir(parents=True, exist_ok=True)
            # Do not discard the in-memory ledger if writing the replacement fails.
            import os
            import tempfile
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=USAGE_FILE.parent, delete=False) as handle:
                    temporary = Path(handle.name)
                    for event in remaining:
                        handle.write(json.dumps(event, ensure_ascii=False) + "\n")
                os.replace(temporary, USAGE_FILE)
                _events = remaining
            finally:
                if temporary and temporary.exists():
                    temporary.unlink()
            return removed
