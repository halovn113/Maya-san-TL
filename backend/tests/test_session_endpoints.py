"""Tests for ephemeral (standalone) session endpoints.

Covers:
- GET /api/session — creates and returns a session
- GET /api/session — idempotent (returns same session_id)
- DELETE /api/session/{id} — discards session
- GET /api/session — creates fresh session after delete
- POST /api/session/{id}/save-as-project — saves session as real project
"""

import os
import pytest
from pathlib import Path
from fastapi.testclient import TestClient

# Ensure we're in the backend dir so imports resolve
os.chdir(Path(__file__).resolve().parent.parent)

from main import app
from orchestration.session_store import _TEMP_DIR


@pytest.fixture(autouse=True)
def _cleanup_temp_sessions():
    """Clean ephemeral session dir before and after each test."""
    import shutil
    if _TEMP_DIR.exists():
        shutil.rmtree(str(_TEMP_DIR))
    _TEMP_DIR.mkdir(parents=True, exist_ok=True)
    yield
    if _TEMP_DIR.exists():
        shutil.rmtree(str(_TEMP_DIR))


@pytest.fixture
def client():
    """FastAPI TestClient with lifecycle."""
    with TestClient(app) as c:
        yield c


class TestGetSession:
    """GET /api/session"""

    def test_creates_and_returns_session(self, client):
        resp = client.get("/api/session")
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data["session_id"], str) and len(data["session_id"]) == 8
        assert data["source_lang"] == "auto"
        assert data["target_lang"] == "vi"
        assert data["mode"] == "ai"
        assert data["has_content"] is False
        assert "created_at" in data

    def test_idempotent_returns_same_session(self, client):
        first = client.get("/api/session").json()
        second = client.get("/api/session").json()
        assert first["session_id"] == second["session_id"]

    def test_creates_new_after_delete(self, client):
        first = client.get("/api/session").json()
        sid = first["session_id"]

        resp = client.delete(f"/api/session/{sid}")
        assert resp.status_code == 200

        second = client.get("/api/session").json()
        assert second["session_id"] != sid


class TestDeleteSession:
    """DELETE /api/session/{session_id}"""

    def test_deletes_existing_session(self, client):
        session = client.get("/api/session").json()
        sid = session["session_id"]

        resp = client.delete(f"/api/session/{sid}")
        assert resp.status_code == 200
        assert resp.json()["status"] == "deleted"

        # Verify directory gone
        assert not (_TEMP_DIR / sid).exists()

    def test_returns_200_on_nonexistent_session(self, client):
        resp = client.delete("/api/session/nonexistent")
        assert resp.status_code == 200
        # delete is idempotent — missing session still returns OK


class TestSaveAsProject:
    """POST /api/session/{session_id}/save-as-project"""

    def test_saves_session_as_project(self, client):
        import asyncio
        import shutil

        session = client.get("/api/session").json()
        sid = session["session_id"]

        # Add a marker file in the session source dir so we can verify copy
        from orchestration import session_store as ss
        session_dir = ss.get_session_path(sid)
        (session_dir / "source" / "test.txt").write_text("hello")

        resp = client.post(f"/api/session/{sid}/save-as-project", json={
            "name": "Test Project From Session",
            "description": "Created from ephemeral session",
        })
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["status"] == "saved"
        assert isinstance(data["project_id"], str)

        # Verify project was created and files copied
        project_id = data["project_id"]
        from orchestration.project_manager import get_project_manager

        async def _check():
            pm = await get_project_manager()
            proj = await pm.get_project(project_id)
            assert proj is not None, f"Project {project_id} not found"
            root = Path(proj["root_path"])
            assert (root / "source" / "test.txt").exists()
            assert (root / "config.json").exists()
        asyncio.run(_check())

        # Session should be deleted
        assert not (_TEMP_DIR / sid).exists()

    def test_returns_404_for_nonexistent_session(self, client):
        resp = client.post("/api/session/badbad12/save-as-project", json={
            "name": "Ghost Project",
        })
        assert resp.status_code == 404

    def test_requires_name_field(self, client):
        session = client.get("/api/session").json()
        sid = session["session_id"]

        resp = client.post(f"/api/session/{sid}/save-as-project", json={})
        assert resp.status_code == 422  # name is required

        resp2 = client.post(f"/api/session/{sid}/save-as-project", json={"name": ""})
        assert resp2.status_code == 422  # empty name rejected

        resp3 = client.post(f"/api/session/{sid}/save-as-project", json={"name": "   "})
        assert resp3.status_code == 422  # whitespace-only rejected
