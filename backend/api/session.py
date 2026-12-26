"""
Session endpoints - session management for projects.
"""

import logging
from fastapi import APIRouter, HTTPException

from api.models import SessionCreate, SessionResponse
from pathlib import Path

logger = logging.getLogger("novelflow.api.sessions")
router = APIRouter(prefix="", tags=["sessions"])


@router.get("/projects/{project_id}/sessions")
async def list_sessions(project_id: str):
    """List all translation sessions for a project."""
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    sessions = await pm.list_sessions(project_id)
    return {"sessions": sessions}


@router.post("/projects/{project_id}/sessions", response_model=SessionResponse, status_code=201)
async def create_session(project_id: str, data: SessionCreate):
    """Create a new translation session."""
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    session = await pm.create_session(project_id, data.source_path)
    return SessionResponse(**session)

# ─── Ephemeral Session (no-project) ──────────────────────────


@router.get("/session")
async def get_ephemeral_session():
    """Get or create the ephemeral (no-project) translation session."""
    from orchestration.session_store import get_or_create
    return get_or_create()


@router.delete("/session/{session_id}")
async def delete_ephemeral_session(session_id: str):
    """Discard an ephemeral session."""
    from orchestration.session_store import delete_session
    delete_session(session_id)
    return {"status": "deleted"}


@router.post("/session/{session_id}/save-as-project")
async def save_session_as_project(session_id: str, body: dict):
    """Convert an ephemeral session to a real project."""
    import uuid, shutil
    from pathlib import Path
    from orchestration.session_store import get_session_path, delete_session
    from orchestration.project_manager import get_project_manager

    session_path = get_session_path(session_id)
    if not session_path.exists():
        raise HTTPException(status_code=404, detail="Session not found")

    name = body.get("name")
    if not name or not name.strip():
        raise HTTPException(status_code=422, detail="Field 'name' is required")

    # Build project at backend/data/projects/<project_name>
    projects_root = Path(__file__).resolve().parent.parent / "data" / "projects"
    projects_root.mkdir(parents=True, exist_ok=True)
    root_path = str(projects_root / name.replace(" ", "_"))

    pm = await get_project_manager()
    merged_metadata = {}
    if body.get("description"):
        merged_metadata["description"] = body["description"]
    project = await pm.create_project(
        name=name.strip(),
        root_path=root_path,
        source_lang=body.get("source_lang", "auto"),
        target_lang=body.get("target_lang", "vi"),
        metadata=merged_metadata,
    )
    project_path = Path(project["root_path"])

    # Copy session files into project
    for subdir in ["source", "translated"]:
        src = session_path / subdir
        dst = project_path / subdir
        if src.exists():
            for f in src.iterdir():
                shutil.copy2(f, dst / f.name)

    delete_session(session_id)
    return {"status": "saved", "project_id": project["id"]}
