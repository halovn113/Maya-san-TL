"""
Manages the single ephemeral (no-project) translation session.

An ephemeral session is a lightweight project-like container that lives
in a temp directory. It is created on first request and persists until
the user explicitly saves or discards it. At most one ephemeral session
exists at a time.
"""

import json
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

_TEMP_DIR = Path(__file__).resolve().parent.parent / "data" / "temp_sessions"
_ACTIVE_FILE = _TEMP_DIR / "active_session.json"


def get_or_create(
    source_lang: str = "auto",
    target_lang: str = "vi",
    mode: str = "ai",
) -> dict:
    """Return the active ephemeral session, creating one if none exists."""
    _TEMP_DIR.mkdir(parents=True, exist_ok=True)
    existing = _read_active()
    if existing is not None:
        return existing
    return _create_new(source_lang, target_lang, mode)


def _read_active() -> dict | None:
    if not _ACTIVE_FILE.exists():
        return None
    try:
        meta = json.loads(_ACTIVE_FILE.read_text(encoding="utf-8"))
        session_dir = _TEMP_DIR / meta["session_id"]
        if session_dir.exists():
            return meta
    except Exception:
        pass
    return None


def _create_new(
    source_lang: str = "auto",
    target_lang: str = "vi",
    mode: str = "ai",
) -> dict:
    session_id = str(uuid.uuid4())[:8]
    session_dir = _TEMP_DIR / session_id
    (session_dir / "source").mkdir(parents=True)
    (session_dir / "translated").mkdir(parents=True)
    meta = {
        "session_id": session_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_lang": source_lang,
        "target_lang": target_lang,
        "mode": mode,
        "has_content": False,
    }
    _write_config(session_dir, meta)
    _write_active(meta)
    return meta


def _write_config(session_dir: Path, meta: dict):
    (session_dir / "config.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def _write_active(meta: dict):
    _ACTIVE_FILE.write_text(
        json.dumps(meta, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def get_session_path(session_id: str) -> Path:
    return _TEMP_DIR / session_id


def update_session(
    session_id: str,
    *,
    source_lang: str | None = None,
    target_lang: str | None = None,
    mode: str | None = None,
    has_content: bool | None = None,
) -> dict | None:
    """Update fields on an existing ephemeral session. Returns updated meta or None."""
    session_dir = _TEMP_DIR / session_id
    config_path = session_dir / "config.json"
    if not config_path.exists():
        return None
    try:
        meta = json.loads(config_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if source_lang is not None:
        meta["source_lang"] = source_lang
    if target_lang is not None:
        meta["target_lang"] = target_lang
    if mode is not None:
        meta["mode"] = mode
    if has_content is not None:
        meta["has_content"] = has_content
    _write_config(session_dir, meta)
    _write_active(meta)
    return meta


def mark_has_content(session_id: str) -> dict | None:
    """Call this after a successful translate in ephemeral session."""
    return update_session(session_id, has_content=True)


def delete_session(session_id: str):
    path = _TEMP_DIR / session_id
    if path.exists():
        shutil.rmtree(path)
    if _ACTIVE_FILE.exists():
        try:
            meta = json.loads(_ACTIVE_FILE.read_text(encoding="utf-8"))
            if meta.get("session_id") == session_id:
                _ACTIVE_FILE.unlink()
        except Exception:
            pass


def clear_all():
    """Called on app shutdown after user decides. Removes all temp data."""
    if _TEMP_DIR.exists():
        shutil.rmtree(_TEMP_DIR)
    _TEMP_DIR.mkdir(parents=True, exist_ok=True)
