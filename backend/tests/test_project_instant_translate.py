"""
Tests for project-level Instant translation mode (pure MT).

Covers:
- POST /projects/{id}/translate/start accepts mode='instant'
- Instant mode calls _instant_translate_dispatch, not _fast_translate_dispatch
- Writes translated output file
- Invalid mode returns 400
- Multi-file start rejects non-ai mode
"""

import asyncio
import json
import sys
import pytest
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient


@pytest.fixture
def client():
    from main import app
    with TestClient(app) as c:
        yield c


def _seed_project(root: Path):
    """Create minimal project directory structure on disk."""
    for d in ("dictionary", "wiki", "summary", "style", "cache/translation", "lessons"):
        (root / "knowledge" / d).mkdir(parents=True, exist_ok=True)
    (root / "source").mkdir(exist_ok=True)
    (root / "translated").mkdir(exist_ok=True)
    cfg = {
        "name": "test-instant",
        "source_lang": "en",
        "target_lang": "vi",
        "genre": "western_fantasy",
        "content_type": "novel",
        "ai": {"mode": "shared", "provider": "fake"},
    }
    (root / "config.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    (root / "knowledge" / "style" / "default.json").write_text(
        json.dumps({"genre": "western_fantasy", "tone": "neutral", "source_language": "en"}),
        encoding="utf-8",
    )


def _create_project(client, root: Path) -> str:
    """Create project via API and return project id."""
    resp = client.post("/api/projects", json={
        "name": "test-instant",
        "root_path": str(root),
        "source_lang": "en",
        "target_lang": "vi",
        "genre": ["western_fantasy"],
    })
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _import_file(client, project_id: str, filename: str, content: str) -> str:
    """Import text via the paste endpoint, return file_id."""
    resp = client.post(f"/api/projects/{project_id}/paste", json={
        "text": content,
        "title": filename,
    })
    assert resp.status_code == 200, resp.text
    return resp.json()["file_id"]


class TestProjectInstantMode:
    """POST /projects/{id}/translate/start with mode='instant'."""

    def test_accepts_instant_and_writes_output(self, client, tmp_path, monkeypatch):
        root = tmp_path / "proj"
        root.mkdir()
        _seed_project(root)
        project_id = _create_project(client, root)
        file_id = _import_file(client, project_id, "novel.txt", "Hello world.\nGood morning.\n")

        # Patch dispatch so no network and no AI happens.
        from api import router
        async def fake_instant(text, source_lang, target_lang):
            return ("Xin chào", "google")
        monkeypatch.setattr(router, "_instant_translate_dispatch", fake_instant)

        resp = client.post(f"/api/projects/{project_id}/translate/start", json={
            "project_id": project_id,
            "file_id": file_id,
            "mode": "instant",
            "target_lang": "vi",
        })
        assert resp.status_code == 200, resp.text
        task_id = resp.json()["task_id"]

        # Wait for background task to finish.
        for _ in range(50):
            st = client.get(f"/api/tasks/{task_id}").json()
            if st["status"] in ("completed", "failed"):
                break
            import time
            time.sleep(0.1)
        assert st["status"] == "completed", st

        # Translated output file exists with items.
        out = root / "translated" / f"{file_id}_translated.json"
        assert out.exists(), "translated output file missing"
        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["file_id"] == file_id
        assert len(data["chunks"]) >= 1
        items = data["chunks"][0]["items"]
        assert items[0]["text"] == "Xin chào"

    def test_instant_never_calls_fast_dispatch(self, client, tmp_path, monkeypatch):
        """mode='instant' must use _instant_translate_dispatch, not fast."""
        root = tmp_path / "proj"
        root.mkdir()
        _seed_project(root)
        project_id = _create_project(client, root)
        file_id = _import_file(client, project_id, "novel.txt", "Hello world.\n")

        from api import router
        async def fake_instant(text, source_lang, target_lang):
            return ("Xin chào", "google")
        monkeypatch.setattr(router, "_instant_translate_dispatch", fake_instant)

        async def boom_fast(*args, **kwargs):
            raise AssertionError("Instant mode must not call fast dispatch")
        monkeypatch.setattr(router, "_fast_translate_dispatch", boom_fast)

        resp = client.post(f"/api/projects/{project_id}/translate/start", json={
            "project_id": project_id,
            "file_id": file_id,
            "mode": "instant",
            "target_lang": "vi",
        })
        assert resp.status_code == 200, resp.text
        task_id = resp.json()["task_id"]

        for _ in range(50):
            st = client.get(f"/api/tasks/{task_id}").json()
            if st["status"] in ("completed", "failed"):
                break
            import time
            time.sleep(0.1)
        assert st["status"] == "completed", st

    def test_invalid_mode_rejected(self, client, tmp_path):
        root = tmp_path / "proj"
        root.mkdir()
        _seed_project(root)
        project_id = _create_project(client, root)
        file_id = _import_file(client, project_id, "novel.txt", "Hello world.\n")

        resp = client.post(f"/api/projects/{project_id}/translate/start", json={
            "project_id": project_id,
            "file_id": file_id,
            "mode": "bogus",
            "target_lang": "vi",
        })
        assert resp.status_code == 400, resp.text

    def test_multi_rejects_non_ai(self, client, tmp_path):
        root = tmp_path / "proj"
        root.mkdir()
        _seed_project(root)
        project_id = _create_project(client, root)
        file_id = _import_file(client, project_id, "novel.txt", "Hello world.\n")

        resp = client.post(f"/api/projects/{project_id}/translate/start-multi", json={
            "project_id": project_id,
            "file_ids": [file_id],
            "mode": "instant",
            "target_lang": "vi",
        })
        assert resp.status_code == 400, resp.text
        assert "mode" in resp.json().get("detail", "")
