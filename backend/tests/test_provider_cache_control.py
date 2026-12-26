"""Tests for T3 — Provider prompt-cache opt-in (gated).

Verifies cache_control is added ONLY for deepseek and openrouter,
NOT for openai, groq, or ollama.

Uses a MagicMock _client to avoid slow httpx.AsyncClient() init on Windows.
"""

from unittest.mock import MagicMock, patch
import httpx
import pytest
from director.ai_provider import OpenAICompatibleProvider


def _role_config(provider_name: str, base_url_val: str):
    """Build a minimal RoleConfig stub."""
    from dataclasses import dataclass, field

    @dataclass
    class RoleConfigStub:
        provider: str = provider_name
        model: str = "test-model"
        base_url: str = base_url_val
        api_key: str = "sk-test"
        temperature: float = 0.3
        max_tokens: int = 512
        gguf_path: str = ""
        api_version: str = ""
        api_format: str = "openai"
        enable_thinking: bool = False
        reasoning_effort: str = ""
        top_p: float = 1.0
        top_k: int = 0
        repeat_penalty: float = 1.0
        min_p: float = 0.0
        presence_penalty: float = 0.0
        frequency_penalty: float = 0.0
        seed: int = 0
        stop: list[str] = field(default_factory=list)
        n_ctx: int = 4096
        n_gpu_layers: int = 0
        n_threads: int = 4
        is_local: bool = False

    return RoleConfigStub()


def _make_provider(provider_name: str, base_url_val: str) -> OpenAICompatibleProvider:
    """Create a provider with a mock _client to skip slow httpx.AsyncClient init."""
    cfg = _role_config(provider_name, base_url_val)
    provider = OpenAICompatibleProvider(cfg)
    provider._client = MagicMock(spec=httpx.AsyncClient)
    return provider


def _fake_ok(url, **kwargs):
    """Return a fake 200 response."""
    return MagicMock(
        status_code=200,
        raise_for_status=lambda: None,
        json=lambda: {
            "choices": [{"message": {"content": "ok"}}],
            "usage": {"total_tokens": 5, "prompt_tokens": 3, "completion_tokens": 2},
        },
    )


class TestProviderCacheControl:
    """T3 — cache_control on system message for allow-listed providers only."""

    @pytest.mark.asyncio
    async def test_deepseek_has_cache_control(self):
        """deepseek payload includes cache_control on system message."""
        provider = _make_provider("deepseek", "https://api.deepseek.com/v1")
        captured = {"payload": None}

        async def capture_post(url, **kwargs):
            captured["payload"] = kwargs.get("json", {})
            return _fake_ok(url, **kwargs)

        with patch.object(provider._client, "post", capture_post):
            await provider.generate(system_prompt="You are a translator.", user_prompt="Hello")
        msgs = captured["payload"]["messages"]
        assert msgs[0].get("cache_control") == {"type": "ephemeral"}

    @pytest.mark.asyncio
    async def test_openrouter_has_cache_control(self):
        """openrouter payload includes cache_control on system message."""
        provider = _make_provider("openrouter", "https://openrouter.ai/api/v1")
        captured = {"payload": None}

        async def capture_post(url, **kwargs):
            captured["payload"] = kwargs.get("json", {})
            return _fake_ok(url, **kwargs)

        with patch.object(provider._client, "post", capture_post):
            await provider.generate(system_prompt="You are a translator.", user_prompt="Hello")
        msgs = captured["payload"]["messages"]
        assert msgs[0].get("cache_control") == {"type": "ephemeral"}

    @pytest.mark.asyncio
    async def test_openai_no_cache_control(self):
        """openai payload does NOT include cache_control."""
        provider = _make_provider("openai", "https://api.openai.com/v1")
        captured = {"payload": None}

        async def capture_post(url, **kwargs):
            captured["payload"] = kwargs.get("json", {})
            return _fake_ok(url, **kwargs)

        with patch.object(provider._client, "post", capture_post):
            await provider.generate(system_prompt="You are a translator.", user_prompt="Hello")
        msgs = captured["payload"]["messages"]
        assert "cache_control" not in msgs[0]

    @pytest.mark.asyncio
    async def test_groq_no_cache_control(self):
        """groq payload does NOT include cache_control."""
        provider = _make_provider("groq", "https://api.groq.com/openai/v1")
        captured = {"payload": None}

        async def capture_post(url, **kwargs):
            captured["payload"] = kwargs.get("json", {})
            return _fake_ok(url, **kwargs)

        with patch.object(provider._client, "post", capture_post):
            await provider.generate(system_prompt="You are a translator.", user_prompt="Hello")
        msgs = captured["payload"]["messages"]
        assert "cache_control" not in msgs[0]

    @pytest.mark.asyncio
    async def test_ollama_no_cache_control(self):
        """ollama payload does NOT include cache_control."""
        provider = _make_provider("ollama", "http://localhost:11434/v1")
        captured = {"payload": None}

        async def capture_post(url, **kwargs):
            captured["payload"] = kwargs.get("json", {})
            return _fake_ok(url, **kwargs)

        with patch.object(provider._client, "post", capture_post):
            await provider.generate(system_prompt="You are a translator.", user_prompt="Hello")
        msgs = captured["payload"]["messages"]
        assert "cache_control" not in msgs[0]
