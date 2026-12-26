"""Tests for POST /api/ai/test-translate endpoint.

Covers:
- Success path (translator returns output, latency measured)
- Missing config → 400
- Error path → ok=False with error field, never leaks the API key
"""

import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, patch


@pytest.fixture
def client():
    from main import app
    with TestClient(app) as c:
        yield c


class TestAiTestTranslate:
    """POST /api/ai/test-translate"""

    def test_missing_config_rejected(self, client):
        resp = client.post("/api/ai/test-translate", json={})
        assert resp.status_code == 400

    def test_success_shape(self, client):
        payload = {
            "config": {
                "mode": "shared",
                "provider": "openai",
                "model": "gpt-4o-mini",
                "base_url": "https://api.openai.com/v1",
                "api_key": "sk-test-not-real",
            },
            "text": "Hello world",
            "source_lang": "en",
            "target_lang": "vi",
        }
        # Mock the translator to avoid a real network call.
        async def fake_translate(self, *args, **kwargs):
            return {"translation": "Xin chào thế giới", "model": "gpt-4o-mini"}

        with patch("translator.translator_ai.TranslatorAI", autospec=True) as mock_cls:
            mock_inst = mock_cls.return_value
            mock_inst.translate = fake_translate
            with patch("director.ai_provider.create_provider") as mock_create:
                mock_provider = AsyncMock()
                mock_provider.close = AsyncMock()
                mock_create.return_value = mock_provider
                resp = client.post("/api/ai/test-translate", json=payload)

        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is True
        assert data["output"] == "Xin chào thế giới"
        assert data["model"] == "gpt-4o-mini"
        assert data["provider"] == "openai"
        assert isinstance(data["latency_ms"], int)
        # API key must never appear in the response.
        assert "sk-test-not-real" not in resp.text

    def test_error_path_no_key_leak(self, client):
        payload = {
            "config": {
                "mode": "shared",
                "provider": "openai",
                "model": "gpt-4o-mini",
                "api_key": "sk-secret-123",
            },
            "text": "Hello",
        }
        with patch("translator.translator_ai.TranslatorAI", autospec=True) as mock_cls:
            mock_inst = mock_cls.return_value
            mock_inst.translate = AsyncMock(side_effect=RuntimeError("boom"))
            with patch("director.ai_provider.create_provider") as mock_create:
                mock_provider = AsyncMock()
                mock_provider.close = AsyncMock()
                mock_create.return_value = mock_provider
                resp = client.post("/api/ai/test-translate", json=payload)

        assert resp.status_code == 200
        data = resp.json()
        assert data["ok"] is False
        assert data["error"] == "boom"
        assert "sk-secret-123" not in resp.text


class TestAiTestConfig:
    """POST /api/ai/test-config"""

    def test_deepseek_ignores_malformed_nested_roles(self, client):
        payload = {
            "mode": "shared",
            "provider": "deepseek",
            "model": "deepseek-chat",
            "base_url": "https://api.deepseek.com/v1",
            "api_key": "sk-secret-deepseek",
            "director": "[object Object]",
            "translator": "[object Object]",
            "assistant": "[object Object]",
        }
        provider = AsyncMock()
        provider.check_connection.return_value = True

        with patch("director.ai_provider.create_provider", return_value=provider):
            resp = client.post("/api/ai/test-config", json=payload)

        assert resp.status_code == 200
        assert resp.json() == {
            "connected": True,
            "provider": "deepseek",
            "model": "deepseek-chat",
            "status": "ready",
        }
        assert "sk-secret-deepseek" not in resp.text

    def test_separate_role_config_is_preserved(self):
        from director.ai_provider import AiConfig

        config = AiConfig.from_dict({
            "mode": "separate",
            "director": {"provider": "deepseek", "model": "deepseek-reasoner"},
            "translator": {"provider": "openai", "model": "gpt-4o-mini"},
        })

        assert config.get_role_config("director").provider == "deepseek"
        assert config.get_role_config("director").model == "deepseek-reasoner"
        assert config.get_role_config("translator").provider == "openai"
