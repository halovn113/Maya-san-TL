"""Tests for Group 1.2 (Batch Folder Import/Export) and Group 1.3 (Local AI Auto-Detect)."""

import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.router import api_router


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(api_router)
    return TestClient(app)


def test_import_and_export_folder_preserves_structure(client, tmp_path):
    # Create a mini nested game/subtitle folder
    src_folder = tmp_path / "game_src"
    (src_folder / "chapter1").mkdir(parents=True)
    (src_folder / "ui").mkdir(parents=True)
    (src_folder / "chapter1" / "intro.txt").write_text("Hello world.\nWelcome hero.", encoding="utf-8")
    (src_folder / "ui" / "menu.ini").write_text("[Menu]\nstart=Start Game\nquit=Quit\n", encoding="utf-8")
    (src_folder / "ignore.bin").write_bytes(b"\x00\x01\x02")

    proj_root = tmp_path / "project_root"
    for sub in ("source", "translated", "exports", "knowledge", "sessions", "memory"):
        (proj_root / sub).mkdir(parents=True)

    fake_pm = MagicMock()
    fake_pm.get_project = AsyncMock(return_value={"id": "p1", "name": "Test", "root_path": str(proj_root), "target_lang": "vi"})

    with patch("orchestration.project_manager.get_project_manager", new=AsyncMock(return_value=fake_pm)):
        res = client.post("/api/projects/p1/import-folder", json={"folder_path": str(src_folder), "recursive": True})

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["total_imported"] == 2
    assert len(body["skipped"]) == 1
    rels = {item["relative_path"] for item in body["imported"]}
    assert rels == {"chapter1/intro.txt", "ui/menu.ini"}

    # Simulate translated outputs for both imported files
    for item in body["imported"]:
        fid = item["file_id"]
        src_chunks = json.loads((proj_root / "source" / f"{fid}_chunks.json").read_text(encoding="utf-8"))
        translated_chunks = []
        for ch in src_chunks.get("chunks", []):
            translated_chunks.append({
                **ch,
                "translated": True,
                "items": [{**it, "translation": f"[VI] {it.get('text', '')}"} for it in ch.get("items", [])],
            })
        (proj_root / "translated" / f"{fid}_translated.json").write_text(
            json.dumps(translated_chunks, ensure_ascii=False), encoding="utf-8"
        )

    out_dir = tmp_path / "exported_tree"
    with patch("orchestration.project_manager.get_project_manager", new=AsyncMock(return_value=fake_pm)):
        exp_res = client.post(
            "/api/projects/p1/export-folder",
            json={"format": "auto", "mode": "translation_only", "output_dir": str(out_dir)},
        )

    assert exp_res.status_code == 200, exp_res.text
    exp_body = exp_res.json()
    assert exp_body["exported_count"] == 2
    assert (out_dir / "chapter1" / "intro.txt").is_file()
    assert (out_dir / "ui" / "menu.ini").is_file()
    assert "[VI] Hello world." in (out_dir / "chapter1" / "intro.txt").read_text(encoding="utf-8")


def test_discover_local_providers(client):
    class _FakeResp:
        def __init__(self, status_code, data):
            self.status_code = status_code
            self._data = data

        def json(self):
            return self._data

    class _FakeClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url):
            if "11434" in url:
                return _FakeResp(200, {"models": [{"name": "qwen2.5:7b", "size": 4_700_000_000}]})
            if "1234" in url:
                return _FakeResp(200, {"data": [{"id": "gemma-3-12b-it"}]})
            return _FakeResp(404, {})

    with patch("httpx.AsyncClient", _FakeClient):
        res = client.get("/api/providers/discover-local")

    assert res.status_code == 200
    body = res.json()
    assert body["ollama"]["running"] is True
    assert body["ollama"]["models"][0]["id"] == "qwen2.5:7b"
    assert body["lmstudio"]["running"] is True
    assert body["lmstudio"]["models"][0]["id"] == "gemma-3-12b-it"
    assert body["total_models"] == 2
