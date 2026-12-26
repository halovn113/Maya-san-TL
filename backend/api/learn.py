"""
Learning API — endpoints for the "Học" (Learn) feature.

Upload translated works → extract knowledge → review → apply to project knowledge.

Endpoints:
  POST   /projects/{id}/learn/upload         — upload file(s) for learning
  POST   /projects/{id}/learn/{sid}/parse    — parse uploaded files
  POST   /projects/{id}/learn/{sid}/extract  — run AI extraction
  GET    /projects/{id}/learn/{sid}/review   — get extracted knowledge for review
  POST   /projects/{id}/learn/{sid}/apply   — apply selected knowledge
  GET    /projects/{id}/learn/sessions       — list all learning sessions
  DELETE /projects/{id}/learn/{sid}          — delete a session
"""

import logging
import shutil
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from pydantic import BaseModel

from learning import LearningService, SUPPORTED_FORMATS
from usage.meter import track_usage

logger = logging.getLogger("novelflow.api.learn")

# No prefix: each route already includes the full /projects/{project_id}/learn/...
# path. A "/learn" prefix here would double it to /api/learn/projects/.../learn/...
# and the frontend's /api/projects/.../learn/upload would 404.
router = APIRouter(tags=["learning"])


# ─── Models ──────────────────────────────────────────────────

class LearnParseRequest(BaseModel):
    session_id: str


class LearnExtractRequest(BaseModel):
    session_id: str


class LearnApplyRequest(BaseModel):
    session_id: str
    selections: dict  # {"terms": "all" | [0,1,2], "patterns": "all" | [...], "style": "all" | [...]}
    confidence_threshold: str = "medium"  # "high" | "medium" | "low"


# ─── Dependencies ─────────────────────────────────────────────

def _get_project_root(project_id: str) -> Path:
    """Resolve project ID to its root directory."""
    from database.project_db import get_project_db
    db = get_project_db()
    project = db.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")
    root = Path(project["root_path"])
    if not root.exists():
        raise HTTPException(status_code=404, detail=f"Project directory not found: {root}")
    return root


def _get_ai_config(project_id: str):
    """Get AI configuration for the project."""
    from database.project_db import get_project_db
    db = get_project_db()
    return db.get_ai_config(project_id)


# ─── Endpoints ───────────────────────────────────────────────

@router.post("/projects/{project_id}/learn/upload")
async def upload_learning_files(
    project_id: str,
    files: list[UploadFile] = File(...),
    mode: str = Form("auto"),  # "auto" | "monolingual" | "bilingual"
    target_lang: str = Form("vi"),
    source_lang: Optional[str] = Form(None),
):
    """
    Upload file(s) for learning.

    - Monolingual mode: 1 file (the translated work)
    - Bilingual mode: 2 files (source + translated)
    """
    root = _get_project_root(project_id)
    ai_config = _get_ai_config(project_id)

    # Create learning/uploads directory
    uploads_dir = root / "learning" / "uploads"
    uploads_dir.mkdir(parents=True, exist_ok=True)

    if len(files) < 1:
        raise HTTPException(status_code=400, detail="At least one file required")

    if mode == "bilingual" and len(files) < 2:
        raise HTTPException(status_code=400, detail="Bilingual mode requires 2 files (source + target)")

    # Save uploaded files
    saved_paths = []
    for f in files:
        suffix = Path(f.filename or "file.txt").suffix.lower()
        if suffix not in SUPPORTED_FORMATS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported format: {suffix}. Supported: {', '.join(SUPPORTED_FORMATS.keys())}",
            )

        dest = uploads_dir / f.filename
        with open(dest, "wb") as out:
            shutil.copyfileobj(f.file, out)
        saved_paths.append(str(dest))
        logger.info(f"Saved learning file: {dest}")

    # Determine source/target
    if mode == "bilingual" or (mode == "auto" and len(files) >= 2):
        source_file = saved_paths[0]
        target_file = saved_paths[1]
        mode = "bilingual"
    else:
        source_file = None
        target_file = saved_paths[0]
        mode = "monolingual"

    # Create learning session
    learner = LearningService(root, ai_config)
    session = learner.create_session(
        source_file=source_file,
        target_file=target_file,
        target_lang=target_lang,
        mode=mode,
        source_lang=source_lang or "",
    )

    # Auto-parse after upload
    try:
        parse_result = learner.parse_uploaded_files(session["id"])
        session = learner.get_session(session["id"])
    except Exception as e:
        logger.error(f"Auto-parse failed: {e}")
        # Session is still in "uploaded" state, user can try parsing again

    return {
        "session_id": session["id"],
        "mode": session["mode"],
        "status": session["status"],
        "source_file": session.get("source_file"),
        "target_file": session.get("target_file"),
        "stats": session.get("stats", {}),
    }


@router.post("/projects/{project_id}/learn/{session_id}/parse")
async def parse_learning_files(project_id: str, session_id: str):
    """Parse uploaded files into text segments."""
    root = _get_project_root(project_id)
    ai_config = _get_ai_config(project_id)
    learner = LearningService(root, ai_config)

    try:
        result = learner.parse_uploaded_files(session_id)
        return {"session_id": session_id, "status": "parsed", "stats": result}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Parse failed: {e}")


@router.post("/projects/{project_id}/learn/{session_id}/extract")
@track_usage
async def extract_knowledge(project_id: str, session_id: str):
    """Run AI extraction on parsed segments."""
    root = _get_project_root(project_id)
    ai_config = _get_ai_config(project_id)
    learner = LearningService(root, ai_config)

    # Tag the extraction's AI calls so they show up in usage history (the learner
    # uses the director-role provider). Tasks spawned inside inherit this context.
    try:
        from usage.meter import UsageMeter
        UsageMeter.set_context(project_id=project_id, role="director")
    except Exception:
        pass

    try:
        result = await learner.extract_knowledge(session_id)
        session = learner.get_session(session_id)
        return {
            "session_id": session_id,
            "status": session["status"],
            "extracted": result,
            "stats": session.get("stats", {}),
        }
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Extraction failed: {e}")


@router.get("/projects/{project_id}/learn/{session_id}/review")
async def review_knowledge(project_id: str, session_id: str):
    """Get extracted knowledge for user review."""
    root = _get_project_root(project_id)
    ai_config = _get_ai_config(project_id)
    learner = LearningService(root, ai_config)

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
    }


@router.post("/projects/{project_id}/learn/{session_id}/apply")
async def apply_knowledge(project_id: str, session_id: str, request: LearnApplyRequest):
    """Apply selected extracted knowledge to the project."""
    root = _get_project_root(project_id)
    ai_config = _get_ai_config(project_id)
    learner = LearningService(root, ai_config)

    try:
        result = learner.apply_knowledge(
            session_id=session_id,
            selections=request.selections,
            confidence_threshold=request.confidence_threshold,
        )
        return {"session_id": session_id, "status": "applied", "applied": result}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Apply failed: {e}")


@router.get("/projects/{project_id}/learn/sessions")
async def list_learning_sessions(project_id: str):
    """List all learning sessions for a project."""
    root = _get_project_root(project_id)
    ai_config = _get_ai_config(project_id)
    learner = LearningService(root, ai_config)

    sessions = learner.list_sessions()
    return {"sessions": sessions}


@router.delete("/projects/{project_id}/learn/{session_id}")
async def delete_learning_session(project_id: str, session_id: str):
    """Delete a learning session."""
    root = _get_project_root(project_id)
    ai_config = _get_ai_config(project_id)
    learner = LearningService(root, ai_config)

    if learner.delete_session(session_id):
        return {"status": "deleted", "session_id": session_id}
    raise HTTPException(status_code=404, detail=f"Session not found: {session_id}")