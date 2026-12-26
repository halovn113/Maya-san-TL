"""
Project endpoints - project CRUD operations.
"""

import json
import logging
from pathlib import Path
from fastapi import APIRouter, HTTPException, UploadFile, File
from fastapi.responses import FileResponse

from api.models import (
    ProjectCreate,
    ProjectOpen,
    ProjectUpdate,
    ProjectResponse,
    ProjectList,
)
from orchestration.genres import GENRES, GENRE_TO_KB, GENRE_CATALOG
from orchestration.project_manager import get_project_manager

logger = logging.getLogger("novelflow.api.projects")
router = APIRouter(prefix="", tags=["projects"])

# Helper: extract genre/description/cover from metadata dict and
# merge them into the project response dict so ProjectResponse works.
def _enrich_project(p: dict) -> dict:
    md = p.get("metadata", {}) or {}
    genres = md.get("genre", []) if isinstance(md, dict) else []
    desc = md.get("description", "") if isinstance(md, dict) else ""
    cover = md.get("cover") if isinstance(md, dict) else None
    p["genre"] = genres
    p["description"] = desc
    p["cover"] = cover
    return p


@router.get("/genres")
async def list_genres():
    """Return canonical genre list + KB mapping + categorized catalog."""
    return {"genres": GENRES, "genre_to_kb": GENRE_TO_KB, "catalog": GENRE_CATALOG}


@router.get("/projects", response_model=ProjectList)
async def list_projects():
    """List all registered projects."""
    pm = await get_project_manager()
    projects = await pm.list_projects()
    return ProjectList(projects=[_enrich_project(p) for p in projects])


@router.post("/projects", response_model=ProjectResponse, status_code=201)
async def create_project(data: ProjectCreate):
    """Create a new translation project."""
    pm = await get_project_manager()
    try:
        # Merge genre/description/cover into metadata for storage
        merged_metadata = dict(data.metadata) if data.metadata else {}
        if data.genre:
            merged_metadata["genre"] = data.genre
        if data.description:
            merged_metadata["description"] = data.description
        if data.cover:
            merged_metadata["cover"] = data.cover

        project = await pm.create_project(
            name=data.name,
            root_path=data.root_path,
            source_lang=data.source_lang,
            target_lang=data.target_lang,
            metadata=merged_metadata,
        )
        return ProjectResponse(**_enrich_project(project))
    except Exception as e:
        logger.exception("Failed to create project")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/projects/{project_id}", response_model=ProjectResponse)
async def get_project(project_id: str):
    """Get project details."""
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return ProjectResponse(**_enrich_project(project))


@router.post("/projects/open", response_model=ProjectResponse)
async def open_project(data: ProjectOpen):
    """Open an existing project by root path (name read from config.json).
    
    If the project is already in the DB, returns it even if config.json
    is missing (e.g. project was opened before and the folder still exists).
    """
    pm = await get_project_manager()
    try:
        project = await pm.open_project(data.root_path)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if project is None:
        raise HTTPException(
            status_code=400,
            detail=f"No valid project found at path: {data.root_path}. "
                   f"Make sure config.json exists in the project folder, "
                   f"or create a new project first.",
        )
    return ProjectResponse(**_enrich_project(project))


@router.post("/projects/{project_id}/duplicate", response_model=ProjectResponse, status_code=201)
async def duplicate_project(project_id: str):
    pm = await get_project_manager()
    try:
        project = await pm.duplicate_project(project_id)
        return ProjectResponse(**_enrich_project(project))
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception("Failed to duplicate project")
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/projects/{project_id}")
async def delete_project(project_id: str):
    """Delete a project from the registry."""
    pm = await get_project_manager()
    deleted = await pm.delete_project(project_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Project not found")
    return {"deleted": True}


@router.patch("/projects/{project_id}")
async def update_project(project_id: str, data: ProjectUpdate):
    """Update project settings (e.g., target language, genre, description, cover)."""
    pm = await get_project_manager()
    update_data = data.model_dump(exclude_none=True)
    updated = await pm.update_project(project_id, update_data)
    if not updated:
        raise HTTPException(status_code=404, detail="Project not found")
    # Fetch updated project to return full state
    project = await pm.get_project(project_id)
    if project is None:
        return {"updated": True}
    return ProjectResponse(**_enrich_project(project))


@router.get("/projects/{project_id}/summary")
async def get_project_summary(project_id: str):
    """Lightweight project stats for the feed dashboard."""
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return await pm.get_project_summary(project_id)


ALLOWED_COVER_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


@router.post("/projects/{project_id}/cover")
async def upload_cover(project_id: str, file: UploadFile = File(...)):
    """Upload a cover image for a project.
    
    Saves to project_root/cover.{ext} and updates metadata.cover.
    Returns updated project data.
    """
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    ext = Path(file.filename or "cover.jpg").suffix.lower()
    if ext not in ALLOWED_COVER_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported format: {ext}. Use jpg, png, webp, or gif.")

    root = Path(project["root_path"])
    cover_path = root / f"cover{ext}"

    # Save file
    try:
        with open(cover_path, "wb") as f:
            content = await file.read()
            f.write(content)
    except Exception as e:
        logger.exception("Failed to save cover")
        raise HTTPException(status_code=500, detail=f"Failed to save cover: {e}")

    # Update metadata
    cover_rel = f"cover{ext}"
    metadata = dict(project.get("metadata", {}) or {})
    metadata["cover"] = cover_rel
    await pm.update_project(project_id, {"metadata": metadata})

    # Return updated project
    updated = await pm.get_project(project_id)
    return ProjectResponse(**_enrich_project(updated))


@router.get("/projects/{project_id}/cover")
async def get_cover(project_id: str):
    """Serve the cover image for a project."""
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    metadata = project.get("metadata", {}) or {}
    cover_rel = metadata.get("cover", "")
    if not cover_rel:
        raise HTTPException(status_code=404, detail="No cover image")

    root = Path(project["root_path"])
    cover_path = root / cover_rel
    if not cover_path.exists():
        raise HTTPException(status_code=404, detail="Cover file not found")

    return FileResponse(str(cover_path))
