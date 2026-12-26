"""Tests for Group 2 features:
- 2.1 Layout-Preserving PDF export (translation_only + bilingual)
- 2.2 Live Screen Region OCR + translate endpoint
- 2.3 Video / Audio Whisper ASR -> SRT import
"""

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.router import api_router
from export.pdf_layout_exporter import PdfLayoutExporter
from parser.media_transcriber import segments_to_srt


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(api_router)
    return TestClient(app)


def test_pdf_layout_exporter_translation_only_and_bilingual(tmp_path):
    pymupdf = pytest.importorskip("pymupdf")
    src_pdf = tmp_path / "sample.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 100), "The ancient dragon slept on the mountain.", fontsize=12)
    page.draw_rect(pymupdf.Rect(72, 150, 220, 220), color=(0, 0, 1))
    doc.save(str(src_pdf))
    doc.close()

    chunks = [
        {
            "chunk_index": 0,
            "items": [
                {
                    "text": "The ancient dragon slept on the mountain.",
                    "translation": "Con rồng cổ đại ngủ say trên ngọn núi.",
                }
            ],
        }
    ]

    exporter = PdfLayoutExporter()

    out_mono = tmp_path / "out_mono.pdf"
    exporter.export(chunks, out_mono, source_path=src_pdf, mode="translation_only")
    assert out_mono.is_file()
    with pymupdf.open(str(out_mono)) as d_mono:
        assert len(d_mono) == 1
        txt = d_mono[0].get_text("text").replace("\xa0", " ")
        assert "rồng cổ đại" in txt

    out_bi = tmp_path / "out_bi.pdf"
    exporter.export(chunks, out_bi, source_path=src_pdf, mode="bilingual")
    assert out_bi.is_file()
    with pymupdf.open(str(out_bi)) as d_bi:
        assert len(d_bi) == 2
        assert "ancient dragon" in d_bi[0].get_text("text").replace("\xa0", " ")
        assert "rồng cổ đại" in d_bi[1].get_text("text").replace("\xa0", " ")


def test_screen_region_ocr_endpoint(client):
    from PIL import Image

    fake_img = Image.new("RGB", (80, 40), (255, 255, 255))
    with patch("PIL.ImageGrab.grab", return_value=fake_img), \
         patch("parser.ocr_engine.ocr_image", return_value=(["Start New Game"], "windows_ocr")), \
         patch("api.router._instant_translate_dispatch", new=AsyncMock(return_value=("Bắt đầu trò chơi mới", "google"))):
        res = client.post(
            "/api/ocr/screen-region",
            json={"x": 100, "y": 100, "width": 300, "height": 120, "translate": True, "mode": "instant"},
        )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["text"] == "Start New Game"
    assert body["translation"] == "Bắt đầu trò chơi mới"
    assert body["ocr_engine"] == "windows_ocr"


def test_segments_to_srt_and_transcribe_media_endpoint(client, tmp_path):
    srt = segments_to_srt([(0.5, 2.25, "Hello world"), (3.0, 5.5, "Welcome to Maya-san TL")])
    assert "00:00:00,500 --> 00:00:02,250" in srt
    assert "Welcome to Maya-san TL" in srt

    media_file = tmp_path / "clip.mp4"
    media_file.write_bytes(b"fake-mp4-bytes")
    proj_root = tmp_path / "proj"
    for sub in ("source", "translated", "exports", "knowledge", "sessions", "memory"):
        (proj_root / sub).mkdir(parents=True)

    fake_pm = MagicMock()
    fake_pm.get_project = AsyncMock(return_value={"id": "p1", "name": "Test", "root_path": str(proj_root), "target_lang": "vi"})

    with patch("orchestration.project_manager.get_project_manager", new=AsyncMock(return_value=fake_pm)), \
         patch("parser.media_transcriber.transcribe_media_to_srt", new=AsyncMock(return_value=(srt, "faster-whisper:base"))):
        res = client.post("/api/projects/p1/transcribe-media", json={"file_path": str(media_file)})

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["asr_backend"] == "faster-whisper:base"
    assert body["format"] == "srt"
    assert body["chunks"]["total_chunks"] >= 1
