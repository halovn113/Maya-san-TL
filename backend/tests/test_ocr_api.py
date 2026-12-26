"""Tests for instant image OCR API endpoints (/api/ocr/status and /api/ocr/image)."""

import base64
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.router import api_router


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(api_router)
    return TestClient(app)


def test_ocr_status(client):
    with patch("parser.ocr_engine.available_engine", return_value="windows_ocr"):
        res = client.get("/api/ocr/status")
    assert res.status_code == 200
    body = res.json()
    assert body["available"] is True
    assert body["engine"] == "windows_ocr"


def test_ocr_image_data_url_success(client):
    # Minimal 1x1 PNG bytes
    png_bytes = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )
    data_url = "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")

    with patch("parser.ocr_engine.ocr_image", return_value=(["Hello Maya-san", "Second line"], "windows_ocr")):
        res = client.post("/api/ocr/image", json={"image_base64": data_url, "filename": "clip.png"})

    assert res.status_code == 200
    body = res.json()
    assert body["text"] == "Hello Maya-san\nSecond line"
    assert body["lines"] == ["Hello Maya-san", "Second line"]
    assert body["engine"] == "windows_ocr"
    assert body["char_count"] == len("Hello Maya-san\nSecond line")
    assert isinstance(body["latency_ms"], int)


def test_ocr_image_rejects_missing_or_invalid_payload(client):
    res_empty = client.post("/api/ocr/image", json={})
    assert res_empty.status_code == 400

    res_bad = client.post("/api/ocr/image", json={"image_base64": "not-valid-base64!!!"})
    assert res_bad.status_code == 400
