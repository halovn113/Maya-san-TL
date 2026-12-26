"""
Global API — endpoints that do NOT require a project.

These features (Learning, Console) work equally well with or without
a project context. When a project IS available, they operate on the
project's data. When not, they use a global temporary directory and
contribute only to the global learning store.
"""

import json
import logging
import shutil
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, UploadFile, File, Form

from learning import LearningService, SUPPORTED_FORMATS

logger = logging.getLogger("novelflow.api.global")
router = APIRouter(prefix="/global", tags=["global"])

# ─── Global temp directory (used when no project is open) ───
_GLOBAL_TEMP_DIR: Path | None = None


def _global_root() -> Path:
    """Get or create a global temporary project root."""
    global _GLOBAL_TEMP_DIR
    if _GLOBAL_TEMP_DIR is None:
        _GLOBAL_TEMP_DIR = Path(__file__).parent.parent / "data" / "global_temp"
        _GLOBAL_TEMP_DIR.mkdir(parents=True, exist_ok=True)
        # Create minimal structure for LearningService
        (_GLOBAL_TEMP_DIR / "learning" / "sessions").mkdir(parents=True, exist_ok=True)
        (_GLOBAL_TEMP_DIR / "learning" / "staging").mkdir(parents=True, exist_ok=True)
        (_GLOBAL_TEMP_DIR / "learning" / "uploads").mkdir(parents=True, exist_ok=True)
        (_GLOBAL_TEMP_DIR / "knowledge" / "style").mkdir(parents=True, exist_ok=True)
        # Global console temp
        (_GLOBAL_TEMP_DIR / "console").mkdir(parents=True, exist_ok=True)
    return _GLOBAL_TEMP_DIR


# ─── Helpers ────────────────────────────────────────────────


def _get_global_ai_config():
    """Get the global AI config (no project)."""
    from orchestration.global_config import load_global_config
    return load_global_config()


def _make_learner(root: Optional[Path] = None) -> LearningService:
    """Create a LearningService for the given root or global temp root."""
    target_root = root if root else _global_root()
    ai_config = _get_global_ai_config()
    return LearningService(target_root, ai_config)


# ─── Global Learning Endpoints ─────────────────────────────
# These mirror the project-specific learn endpoints but use a
# global temp directory when no project is open.
# When a project_id IS provided, they delegate to the existing
# project-specific learn router (different URL prefix).

@router.post("/learn/upload")
async def global_upload_learning_files(
    files: list[UploadFile] = File(...),
    mode: str = Form("auto"),
    target_lang: str = Form("vi"),
    source_lang: Optional[str] = Form(None),
):
    """Upload file(s) for learning. No project required."""
    root = _global_root()
    uploads_dir = root / "learning" / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)

    if len(files) < 1:
        raise HTTPException(status_code=400, detail="At least one file required")

    saved_paths = []
    for f in files:
        suffix = Path(f.filename or "file.txt").suffix.lower()
        if suffix not in SUPPORTED_FORMATS:
            raise HTTPException(status_code=400, detail=f"Unsupported format: {suffix}")
        dest = uploads_dir / f.filename
        with open(dest, "wb") as out:
            shutil.copyfileobj(f.file, out)
        saved_paths.append(str(dest))

    if mode == "bilingual" or (mode == "auto" and len(files) >= 2):
        source_file = saved_paths[0]
        target_file = saved_paths[1]
        mode = "bilingual"
    else:
        source_file = None
        target_file = saved_paths[0]
        mode = "monolingual"

    learner = _make_learner()
    session = learner.create_session(
        source_file=source_file,
        target_file=target_file,
        target_lang=target_lang,
        mode=mode,
        source_lang=source_lang or "",
    )

    try:
        parse_result = learner.parse_uploaded_files(session["id"])
        session = learner.get_session(session["id"])
    except Exception as e:
        logger.error(f"Global auto-parse failed: {e}")

    return {
        "session_id": session["id"],
        "mode": session["mode"],
        "status": session["status"],
        "source_file": session.get("source_file"),
        "target_file": session.get("target_file"),
        "stats": session.get("stats", {}),
        "global_mode": True,
    }


@router.post("/learn/{session_id}/parse")
async def global_parse_learning_files(session_id: str):
    """Parse uploaded files. No project required."""
    learner = _make_learner()
    try:
        result = learner.parse_uploaded_files(session_id)
        return {"session_id": session_id, "status": "parsed", "stats": result, "global_mode": True}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/learn/{session_id}/extract")
async def global_extract_knowledge(session_id: str):
    """Run AI extraction. No project required."""
    learner = _make_learner()
    try:
        result = await learner.extract_knowledge(session_id)
        session = learner.get_session(session_id)
        return {
            "session_id": session_id,
            "status": session["status"],
            "extracted": result,
            "stats": session.get("stats", {}),
            "global_mode": True,
        }
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/learn/{session_id}/review")
async def global_review_knowledge(session_id: str):
    """Get extracted knowledge for review. No project required."""
    learner = _make_learner()
    session = learner.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail=f"Session not found: {session_id}")
    staging = learner.get_staging(session_id)
    if not staging:
        raise HTTPException(status_code=404, detail="No staging data. Run extraction first.")
    return {
        "session_id": session_id,
        "mode": session["mode"],
        "status": session["status"],
        "staging": staging,
        "stats": session.get("stats", {}),
        "global_mode": True,
    }


@router.post("/learn/{session_id}/apply")
async def global_apply_knowledge(session_id: str, data: dict):
    """Apply knowledge globally (writes to global store, no project memory)."""
    root = _global_root()
    ai_config = _get_global_ai_config()
    learner = LearningService(root, ai_config)

    selections = data.get("selections", {})
    confidence_threshold = data.get("confidence_threshold", "medium")

    try:
        result = learner.apply_knowledge(
            session_id=session_id,
            selections=selections,
            confidence_threshold=confidence_threshold,
        )
        return {
            "session_id": session_id,
            "status": "applied",
            "applied": result,
            "global_mode": True,
            "note": "Applied to global knowledge store (no project memory).",
        }
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/learn/sessions")
async def global_list_learning_sessions():
    """List all global learning sessions. No project required."""
    learner = _make_learner()
    sessions = learner.list_sessions()
    return {"sessions": sessions, "global_mode": True}


@router.delete("/learn/{session_id}")
async def global_delete_learning_session(session_id: str):
    """Delete a global learning session."""
    learner = _make_learner()
    if learner.delete_session(session_id):
        return {"status": "deleted", "session_id": session_id, "global_mode": True}
    raise HTTPException(status_code=404, detail=f"Session not found: {session_id}")


# ─── Global Console Endpoints ──────────────────────────────
# A simplified console that works even without a project.
# It manages the global knowledge store (terms learned globally).

@router.post("/console/chat")
async def global_console_chat(data: dict):
    """Global assistant chat. No project required."""
    from console import ConsoleService
    from orchestration.global_config import load_global_config

    message = (data or {}).get("message", "").strip()
    if not message:
        raise HTTPException(status_code=400, detail="message required")

    root = _global_root()
    ai_config = load_global_config()
    svc = ConsoleService(root, ai_config)
    try:
        return await svc.chat(message)
    except Exception as e:
        logger.exception("Global console chat failed")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/console/execute")
async def global_console_execute(data: dict):
    """Execute a confirmed action globally."""
    from console import ConsoleService
    from orchestration.global_config import load_global_config

    action = (data or {}).get("action")
    if not action:
        raise HTTPException(status_code=400, detail="action required")

    root = _global_root()
    ai_config = load_global_config()
    svc = ConsoleService(root, ai_config)
    try:
        return await svc.execute(action, (data or {}).get("params") or {})
    except Exception as e:
        logger.exception("Global console execute failed")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/console/undo")
async def global_console_undo(data: dict):
    """Undo a global console action."""
    from console import ConsoleService
    from orchestration.global_config import load_global_config

    action_id = (data or {}).get("action_id")
    if not action_id:
        raise HTTPException(status_code=400, detail="action_id required")

    root = _global_root()
    ai_config = load_global_config()
    svc = ConsoleService(root, ai_config)
    return svc.undo(action_id)


# ─── Global KB Files Endpoints ─────────────────────────────
# Built-in genre/language conventions stored in knowledge/kb/

KB_DIR = Path(__file__).parent.parent / "knowledge" / "kb"
WORKS_DB_DIR = Path(__file__).parent.parent / "knowledge" / "works_db"


@router.get("/kb")
async def list_kb_files():
    """List all KB convention files with genre info."""
    if not KB_DIR.exists():
        return {"files": []}
    files = []
    for f in sorted(KB_DIR.glob("*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            files.append({
                "name": f.stem,
                "label": data.get("name", f.stem),
                "genre_match": data.get("genre_match", []),
                "keywords_count": len(data.get("keywords", [])),
                "has_render": bool(data.get("render")),
            })
        except Exception:
            pass
    return {"files": files}


@router.get("/kb/{file_name}")
async def get_kb_file(file_name: str):
    """Get full content of a KB convention file."""
    path = KB_DIR / f"{file_name}.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"KB file not found: {file_name}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        data["_file"] = file_name
        return data
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/kb/{file_name}")
async def update_kb_file(file_name: str, data: dict):
    """Update a KB convention file."""
    path = KB_DIR / f"{file_name}.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"KB file not found: {file_name}")
    try:
        data.pop("_file", None)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"updated": True, "file": file_name}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ─── Global WorksDB Endpoints ──────────────────────────────
# Known works database (curated work profiles)

@router.get("/works-db")
async def list_works_db():
    """List all known works in the works database."""
    if not WORKS_DB_DIR.exists():
        return {"works": []}
    works = []
    for f in sorted(WORKS_DB_DIR.glob("*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            works.append({
                "id": data.get("id", f.stem),
                "titles": data.get("titles", []),
                "type": data.get("type", ""),
                "genre": data.get("genre", ""),
                "author": data.get("author", ""),
                "origin": data.get("origin", "curated"),
                "characters_count": len(data.get("characters", [])),
                "glossary_count": len(data.get("glossary", [])),
            })
        except Exception:
            pass
    return {"works": works}


@router.get("/works-db/{work_id}")
async def get_work(work_id: str):
    """Get full details of a known work."""
    path = WORKS_DB_DIR / f"{work_id}.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Work not found: {work_id}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ─── VietPhrase Dictionary Management ───────────────────────

@router.get("/vietphrase/status")
async def vietphrase_status():
    """Return loaded status and entry count for the local VietPhrase dictionary."""
    from local_engine.vietphrase import loader
    loader.load()
    return {"loaded": loader.is_loaded(), "entries": loader.entry_count()}


@router.post("/vietphrase/import")
async def vietphrase_import(file: UploadFile = File(...)):
    """Upload a VietPhrase.txt, Names.txt, or LuatNhan.txt dictionary and reload live."""
    from local_engine.vietphrase import loader
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Empty dictionary file")
    content = raw.decode("utf-8", errors="ignore")
    return loader.import_dictionary(content, filename=file.filename or "VietPhrase.txt")
