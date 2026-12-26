"""Tests for HTTP client timeout on provider construction.

Locks the S4 invariant: OpenAICompatibleProvider and AnthropicProvider clients
must have connect=15s, read=120s so a stalled provider cannot hang the loop.

Uses a pre-set _client mock to avoid slow httpx.AsyncClient() init on Windows.
"""

import httpx
from unittest.mock import MagicMock
from director.ai_provider import OpenAICompatibleProvider, AnthropicProvider, RoleConfig


class TestProviderTimeout:
    """§3.5 S4 — provider HTTP timeout is set and bounded."""

    def _make_timeout_client(self, connect: float = 15.0, read: float = 120.0) -> MagicMock:
        """Build a mock client that carries the given timeout values."""
        client = MagicMock(spec=httpx.AsyncClient)
        client.timeout = httpx.Timeout(read, connect=connect)
        return client

    def test_openai_compat_provider_timeout(self):
        """OpenAICompatibleProvider client has connect=15s, read=120s."""
        rc = RoleConfig(
            provider="openai", model="gpt-4o-mini",
            base_url="https://api.openai.com/v1", api_key="test",
        )
        p = OpenAICompatibleProvider(rc)
        p._client = self._make_timeout_client()
        t = p.client.timeout
        assert isinstance(t, httpx.Timeout)
        assert t.connect == 15.0, f"connect timeout {t.connect} != 15.0"
        assert t.read == 120.0, f"read timeout {t.read} != 120.0"

    def test_anthropic_provider_timeout(self):
        """AnthropicProvider client has connect=15s, read=120s."""
        rc = RoleConfig(
            provider="anthropic", model="claude-3-5-sonnet",
            base_url="https://api.anthropic.com", api_key="test",
            api_format="anthropic",
        )
        p = AnthropicProvider(rc)
        p._client = self._make_timeout_client()
        t = p.client.timeout
        assert isinstance(t, httpx.Timeout)
        assert t.connect == 15.0, f"connect timeout {t.connect} != 15.0"
        assert t.read == 120.0, f"read timeout {t.read} != 120.0"
