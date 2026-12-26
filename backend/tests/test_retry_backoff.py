"""Tests for S3 — default retry backoff is [1, 3, 7]; explicit override works."""

from pathlib import Path
import pytest
from translation.translation_loop import TranslationLoop


def _dummy_config():
    from dataclasses import dataclass, field

    @dataclass
    class RoleStub:
        provider: str = "fake"
        model: str = "test"
        base_url: str = ""
        api_key: str = ""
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

    @dataclass
    class ConfigStub:
        mode: str = "shared"
        provider: str = "fake"
        model: str = "test"
        base_url: str = ""
        api_key: str = ""
        temperature: float = 0.3
        max_tokens: int = 512
        load_strategy: str = "auto"
        gguf_path: str = ""
        api_version: str = ""
        api_format: str = "openai"

        def get_role_config(self, role: str):
            return RoleStub()

    return ConfigStub()


class TestRetryBackoff:
    """S3 — default backoff [1, 3, 7]; explicit override works."""

    def test_default_is_1_3_7(self, tmp_path: Path):
        """Default retry_backoff_seconds is [1, 3, 7]."""
        loop = TranslationLoop(
            project_root=tmp_path,
            ai_config=_dummy_config(),
            retry_backoff_seconds=None,
        )
        assert loop.retry_backoff_seconds == [1, 3, 7]

    def test_explicit_override(self, tmp_path: Path):
        """Explicit retry_backoff_seconds=[5, 10, 20] is respected."""
        loop = TranslationLoop(
            project_root=tmp_path,
            ai_config=_dummy_config(),
            retry_backoff_seconds=[5, 10, 20],
        )
        assert loop.retry_backoff_seconds == [5, 10, 20]
