"""Tests for Stage 2 features:
- 2A Glossary CSV/TSV/JSON import & export
- 2B Numeric-Normalized Fuzzy Translation Memory (0-cost cache hit)
- 2C Subtitle Smart Line-Wrap Guard
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.router import api_router
from export.srt_exporter import SrtExporter
from export.subtitle_wrap import wrap_subtitle_line
from translation.translation_cache import TranslationCache


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(api_router)
    return TestClient(app)


def test_glossary_csv_and_json_roundtrip(client, tmp_path):
    proj_root = tmp_path / "proj"
    (proj_root / "knowledge").mkdir(parents=True)
    fake_pm = MagicMock()
    fake_pm.get_project = AsyncMock(return_value={"id": "p1", "name": "Test", "root_path": str(proj_root), "target_lang": "vi"})

    csv_data = "source,target,category,locked\nDragon God,Long Thần,title,true\nOrsted,Orsted,name,true\n"
    with patch("orchestration.project_manager.get_project_manager", new=AsyncMock(return_value=fake_pm)):
        imp = client.post("/api/projects/p1/dictionary/import", json={"content": csv_data, "format": "csv"})
        assert imp.status_code == 200, imp.text
        assert imp.json()["added"] == 2

        exp_csv = client.get("/api/projects/p1/dictionary/export?format=csv")
        assert exp_csv.status_code == 200
        assert "Dragon God,Long Thần,title,true" in exp_csv.json()["content"]

        exp_json = client.get("/api/projects/p1/dictionary/export?format=json")
        assert exp_json.status_code == 200
        assert exp_json.json()["count"] == 2


def test_numeric_fuzzy_tm_cache_hit(tmp_path):
    cache = TranslationCache(tmp_path)
    cache.set(
        chunk_text="You obtained 50 Gold and 3 Potions!",
        translation="Bạn nhận được 50 Vàng và 3 Bình thuốc!",
        dictionary_version=1,
        wiki_version=1,
        style_version=1,
        prompt_fingerprint="fp1",
    )
    # Different numbers -> 0-cost Fuzzy TM hit!
    hit = cache.get(
        chunk_text="You obtained 1,250 Gold and 10 Potions!",
        dictionary_version=1,
        wiki_version=1,
        style_version=1,
        prompt_fingerprint="fp1",
    )
    assert hit == "Bạn nhận được 1,250 Vàng và 10 Bình thuốc!"


def test_subtitle_smart_wrap_and_srt_export(tmp_path):
    long_line = "Đây là một câu phụ đề tiếng Việt khá dài cần tự động ngắt thành hai dòng cân đối."
    wrapped = wrap_subtitle_line(long_line, max_chars_per_line=42)
    lines = wrapped.split("\n")
    assert len(lines) == 2
    assert abs(len(lines[0]) - len(lines[1])) <= 12

    # Already wrapped -> untouched
    already = "Dòng một\nDòng hai"
    assert wrap_subtitle_line(already, max_chars_per_line=5) == already

    # End-to-end SRT export applies wrap automatically
    out_srt = tmp_path / "sub.srt"
    SrtExporter().export(
        [{"translated": True, "items": [{"start": "00:00:01,000", "end": "00:00:04,000", "text": "src", "translation": long_line}]}],
        out_srt,
        mode="translation_only",
    )
    assert "\n" in out_srt.read_text(encoding="utf-8").split("00:00:04,000\n", 1)[1].strip()
