"""Tests for S1 — cloud parallelism default is 4, local is 1, clamp 1-8 intact."""

from pathlib import Path
import pytest
from translation.translation_loop import TranslationLoop


def _make_config(provider_name: str, base_url_val: str, is_local_val: bool):
    """Build a minimal AiConfig stub with a given provider config."""
    from dataclasses import dataclass, field

    @dataclass
    class RoleConfigStub:
        provider: str = provider_name
        model: str = "test"
        base_url: str = base_url_val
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
        is_local: bool = is_local_val

    @dataclass
    class AiConfigStub:
        mode: str = "shared"
        provider: str = provider_name
        model: str = "test"
        base_url: str = base_url_val
        api_key: str = ""
        temperature: float = 0.3
        max_tokens: int = 512
        load_strategy: str = "auto"
        gguf_path: str = ""
        api_version: str = ""
        api_format: str = "openai"

        def get_role_config(self, role: str):
            return RoleConfigStub()

    return AiConfigStub()


class TestParallelismDefault:
    """S1 — Cloud parallelism default is 4, local stays 1, explicit clamp 1-8."""

    def test_cloud_default_4(self, tmp_path: Path):
        """DeepSeek cloud provider -> max_parallel == 4."""
        cfg = _make_config("deepseek", "https://api.deepseek.com/v1", is_local_val=False)
        loop = TranslationLoop(project_root=tmp_path, ai_config=cfg, max_parallel=None)
        assert loop.max_parallel == 4

    def test_local_default_1(self, tmp_path: Path):
        """Ollama local provider -> max_parallel == 1."""
        cfg = _make_config("ollama", "http://localhost:11434/v1", is_local_val=True)
        loop = TranslationLoop(project_root=tmp_path, ai_config=cfg, max_parallel=None)
        assert loop.max_parallel == 1

    def test_explicit_2(self, tmp_path: Path):
        """Explicit max_parallel=2 -> respects value."""
        cfg = _make_config("deepseek", "https://api.deepseek.com/v1", is_local_val=False)
        loop = TranslationLoop(project_root=tmp_path, ai_config=cfg, max_parallel=2)
        assert loop.max_parallel == 2

    def test_explicit_clamp_99_to_8(self, tmp_path: Path):
        """Explicit max_parallel=99 clamped to 8."""
        cfg = _make_config("deepseek", "https://api.deepseek.com/v1", is_local_val=False)
        loop = TranslationLoop(project_root=tmp_path, ai_config=cfg, max_parallel=99)
        assert loop.max_parallel == 8

    def test_explicit_clamp_0_to_1(self, tmp_path: Path):
        """Explicit max_parallel=0 clamped to 1."""
        cfg = _make_config("deepseek", "https://api.deepseek.com/v1", is_local_val=False)
        loop = TranslationLoop(project_root=tmp_path, ai_config=cfg, max_parallel=0)
        assert loop.max_parallel == 1
