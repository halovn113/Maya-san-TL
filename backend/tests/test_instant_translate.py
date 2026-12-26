"""Tests for Instant Translate endpoint and dispatch logic.

Covers:
- Language detection (_detect_lang)
- Pure-MT dispatch never calls AI
- 503 when no MT backend is available
- Response backend never equals "ai"
"""

import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, patch
from api.router import _detect_lang, _instant_translate_dispatch


class TestDetectLang:
    """Language detection heuristics."""

    def test_detects_chinese(self):
        text = "今天天气很好"
        assert _detect_lang(text) == "zh"

    def test_detects_japanese(self):
        text = "今日は天気がいいです"
        assert _detect_lang(text) == "ja"

    def test_detects_english_fallback(self):
        text = "Hello, how are you?"
        assert _detect_lang(text) == "en"

    def test_empty_text_returns_en(self):
        assert _detect_lang("") == "en"

    def test_30pct_cjk_threshold(self):
        # 2 CJK out of 7 = 28.5% < 30% → english
        assert _detect_lang("Hello 你好") == "en"

    def test_above_30pct_cjk_is_chinese(self):
        # 3 CJK out of 7 = 42.8% > 30% → chinese
        assert _detect_lang("Hey 你好吗") == "zh"


class TestInstantDispatchPureMt:
    """_instant_translate_dispatch must never call AI."""

    @pytest.mark.asyncio
    async def test_never_calls_ai(self, monkeypatch):
        """Monkeypatch _ai_translate to explode if called."""
        async def boom_ai(*args, **kwargs):
            raise AssertionError("Instant must not call AI")

        monkeypatch.setattr("api.router._ai_translate", boom_ai)
        monkeypatch.setattr("api.router._google_translate", AsyncMock(return_value=None))

        result = await _instant_translate_dispatch("hello world", "en", "vi")
        assert result == ("", "")

    @pytest.mark.asyncio
    async def test_google_path_returns_google_backend(self, monkeypatch):
        async def boom_ai(*args, **kwargs):
            raise AssertionError("Instant must not call AI")

        monkeypatch.setattr("api.router._ai_translate", boom_ai)
        monkeypatch.setattr("api.router._google_translate", AsyncMock(return_value="Xin chào"))

        result = await _instant_translate_dispatch("hello", "en", "vi")
        assert result == ("Xin chào", "google")

    @pytest.mark.asyncio
    async def test_zh_vi_vietphrase_path(self, monkeypatch):
        """ZH→VI with VietPhrase loaded returns backend='vietphrase'."""
        async def boom_ai(*args, **kwargs):
            raise AssertionError("Instant must not call AI")

        monkeypatch.setattr("api.router._ai_translate", boom_ai)
        monkeypatch.setattr("api.router._google_translate", AsyncMock(return_value=None))

        # Simulate VietPhrase loaded
        import types
        fake_module = types.ModuleType("local_engine.vietphrase")
        fake_module.is_loaded = lambda: True
        fake_module.translate = lambda text: "Xin chào"
        monkeypatch.setitem(__import__("sys").modules, "local_engine.vietphrase", fake_module)

        result = await _instant_translate_dispatch("你好", "zh", "vi")
        assert result == ("Xin chào", "vietphrase")


class TestInstantTranslateEndpoint:
    """POST /api/instant-translate"""

    @pytest.fixture
    def client(self):
        from main import app
        with TestClient(app) as c:
            yield c

    def test_requires_text(self, client):
        resp = client.post("/api/instant-translate", json={})
        assert resp.status_code == 422

    def test_empty_text_rejected(self, client):
        resp = client.post("/api/instant-translate", json={"text": ""})
        assert resp.status_code == 422

    def test_response_shape(self, client, monkeypatch):
        from api import router
        monkeypatch.setattr(router, "_google_translate", AsyncMock(return_value="Xin chào"))
        resp = client.post("/api/instant-translate", json={
            "text": "good morning",
            "source_lang": "en",
            "target_lang": "vi",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert set(data.keys()) == {"translation", "backend", "latency_ms"}
        assert isinstance(data["latency_ms"], int)
        assert data["backend"] != "ai"

    def test_quality_flag_ignored_no_ai(self, client, monkeypatch):
        """quality=True is deprecated/ignored — Instant never calls AI."""
        from api import router
        async def boom_ai(*args, **kwargs):
            raise AssertionError("Instant must not call AI")
        monkeypatch.setattr(router, "_ai_translate", boom_ai)
        monkeypatch.setattr(router, "_google_translate", AsyncMock(return_value="Xin chào"))

        resp = client.post("/api/instant-translate", json={
            "text": "hello",
            "quality": True,
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["backend"] != "ai"
        assert data["translation"] == "Xin chào"

    def test_no_mt_backend_returns_503(self, client, monkeypatch):
        """When no MT backend works, endpoint returns 503, not AI fallback."""
        from api import router
        async def boom_ai(*args, **kwargs):
            raise AssertionError("Instant must not call AI")
        monkeypatch.setattr(router, "_ai_translate", boom_ai)
        monkeypatch.setattr(router, "_google_translate", AsyncMock(return_value=None))

        resp = client.post("/api/instant-translate", json={
            "text": "hello",
            "source_lang": "en",
            "target_lang": "vi",
        })
        assert resp.status_code == 503

    def test_zh_path_backend_never_ai(self, client, monkeypatch):
        """ZH→VI without VietPhrase falls back to Google, never AI."""
        from api import router
        async def boom_ai(*args, **kwargs):
            raise AssertionError("Instant must not call AI")
        monkeypatch.setattr(router, "_ai_translate", boom_ai)
        monkeypatch.setattr(router, "_google_translate", AsyncMock(return_value="Xin chào"))

        resp = client.post("/api/instant-translate", json={
            "text": "你好",
            "source_lang": "zh",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["backend"] != "ai"
