"""Tests for _parse_batch_response error handling.

Uses fixture JSON files simulating LLM responses (some malformed).
"""

from pathlib import Path
import pytest

from translator.translator_ai import TranslatorAI


@pytest.fixture
def parser():
    """Build a minimal TranslatorAI for the parser."""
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
        gguf_path: str = ""
        api_version: str = ""
        api_format: str = "openai"

        def get_role_config(self, role: str):
            return RoleStub()

    return TranslatorAI(ConfigStub())


FIXTURES = Path(__file__).parent / "fixtures"


class TestParseBatch:
    """_parse_batch_response error handling."""

    def test_ok_json_parses(self, parser: TranslatorAI):
        """batch_ok.json parses to 3 entries."""
        raw = (FIXTURES / "batch_ok.json").read_text(encoding="utf-8")
        result = parser._parse_batch_response(raw, expected=3)
        assert len(result) == 3
        assert result[0]["translation"] == "Hello world"

    def test_unescaped_quotes_raises(self, parser: TranslatorAI):
        """batch_unescaped_quotes.json (malformed JSON) must raise ValueError,
        not silently return an empty list."""
        raw = (FIXTURES / "batch_unescaped_quotes.json").read_text(encoding="utf-8")
        with pytest.raises(ValueError):
            parser._parse_batch_response(raw, expected=2)

    def test_count_mismatch_raises(self, parser: TranslatorAI):
        """batch_count_mismatch.json (1 item, expected 3) raises ValueError."""
        raw = (FIXTURES / "batch_count_mismatch.json").read_text(encoding="utf-8")
        with pytest.raises(ValueError):
            parser._parse_batch_response(raw, expected=3)
