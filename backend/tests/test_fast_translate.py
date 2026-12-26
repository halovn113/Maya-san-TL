"""
Tests for Fast Translate endpoint (bare AI, no pipeline).
"""

import pytest
from fastapi.testclient import TestClient
from main import app

client = TestClient(app)


class TestSplitText:
    """Test the _split_text helper used by fast translate."""

    def test_split_by_paragraph_boundary(self):
        from api.router import _split_text
        text = "Para one.\n\nPara two.\n\nPara three."
        # Each para is ~9 chars; max_chars=10 means each becomes its own chunk
        chunks = _split_text(text, max_chars=10)
        assert len(chunks) == 3
        assert all("Para" in c for c in chunks)

    def test_split_large_text(self):
        from api.router import _split_text
        long_para = "A" * 150
        text = long_para + "\n\n" + long_para
        chunks = _split_text(text, max_chars=200)
        assert len(chunks) == 2
        assert len(chunks[0]) <= 200

    def test_split_empty_text(self):
        from api.router import _split_text
        assert _split_text("") == [""]

    def test_split_single_para(self):
        from api.router import _split_text
        text = "Just one paragraph without line breaks."
        chunks = _split_text(text, max_chars=2000)
        assert len(chunks) == 1
        assert chunks[0] == text


class TestFastTranslateEndpoint:
    """Test the POST /api/fast-translate endpoint."""

    def test_endpoint_exists(self):
        """Endpoint returns 422 for empty body (validation), not 404."""
        resp = client.post("/api/fast-translate", json={})
        assert resp.status_code == 422

    def test_requires_text(self):
        """Empty text should fail validation."""
        resp = client.post("/api/fast-translate", json={"text": ""})
        assert resp.status_code == 422

    def test_response_shape_on_success(self, monkeypatch):
        """When AI works, response should have the expected fields (mocked offline)."""
        from tests.fake_provider import FakeAiProvider
        monkeypatch.setattr("director.ai_provider.create_provider", lambda cfg: FakeAiProvider(["Xin chào thế giới"]))
        resp = client.post("/api/fast-translate", json={
            "text": "Hello world",
            "source_lang": "en",
            "target_lang": "vi",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["translation"] == "Xin chào thế giới"
        assert "chunks_processed" in data
        assert "latency_ms" in data
        assert "provider" in data

    def test_auto_detect_lang(self, monkeypatch):
        """source_lang='auto' should detect and translate (mocked offline)."""
        from tests.fake_provider import FakeAiProvider
        monkeypatch.setattr("director.ai_provider.create_provider", lambda cfg: FakeAiProvider(["Xin chào thế giới"]))
        resp = client.post("/api/fast-translate", json={
            "text": "你好世界",
            "source_lang": "auto",
        })
        assert resp.status_code == 200
        assert resp.json()["translation"] == "Xin chào thế giới"

    def test_max_length_text(self, monkeypatch):
        """Should accept text up to 20000 chars (mocked offline)."""
        from tests.fake_provider import FakeAiProvider
        monkeypatch.setattr("director.ai_provider.create_provider", lambda cfg: FakeAiProvider({"Hello": "Xin chào."}))
        text = "Hello. " * 2000
        resp = client.post("/api/fast-translate", json={
            "text": text,
            "source_lang": "en",
        })
        assert resp.status_code == 200
        assert resp.json()["chunks_processed"] >= 1

    def test_cjk_detection_heuristic(self):
        from api.router import _detect_lang
        assert _detect_lang("这是一个测试。这段文字是中文的。") == "zh"

    def test_japanese_detection(self):
        from api.router import _detect_lang
        assert _detect_lang("これは日本語のテストです。") == "ja"

    def test_english_detection(self):
        from api.router import _detect_lang
        assert _detect_lang("The quick brown fox jumps over the lazy dog.") == "en"

    def test_get_mini_glossary_empty_for_nonexistent_project(self):
        import asyncio
        from api.router import _get_mini_glossary
        result = asyncio.run(_get_mini_glossary("nonexistent_project", "test text"))
        assert result == ""
