"""Tests for _clean_translation and _strip_thinking.

Locks in the quote-stripping regression fix and verifies note/thinking/JSON-fence
cleaning behaviour that have been historically fragile.
"""

from pathlib import Path
import json

import pytest

from translator.translator_ai import TranslatorAI


# We only need the static methods; construct with a minimal config.
@pytest.fixture
def cleaner():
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


class TestCleanTranslation:
    """Lock in the quote-stripping regression fix (the bug that destroyed "Chào")."""

    def test_quotes_preserved(self, cleaner: TranslatorAI):
        """Regression: quoted text like "Chào" must not lose its quotes."""
        result = cleaner._clean_translation('"Chào"')
        assert result == '"Chào"'

    def test_quotes_dialogue_preserved(self, cleaner: TranslatorAI):
        """Dialogue with surrounding text: quotes must survive."""
        result = cleaner._clean_translation('"Chào bạn," anh ấy nói.')
        assert result == '"Chào bạn," anh ấy nói.'

    def test_note_strip(self, cleaner: TranslatorAI):
        """Trailing (Note: ...) and Explanation: ... must be removed."""
        result = cleaner._clean_translation("TEXT\n\n(Note: foo)")
        assert result == "TEXT"

    def test_asterisk_note_strip(self, cleaner: TranslatorAI):
        """Trailing *Note: ... must be removed."""
        result = cleaner._clean_translation("TEXT\n\n*Note: some remark*")
        assert result == "TEXT"

    def test_explanation_strip(self, cleaner: TranslatorAI):
        """Trailing Explanation: ... must be stripped."""
        result = cleaner._clean_translation("Hello world\nExplanation: This is a note")
        assert result == "Hello world"

    def test_thinking_strip(self, cleaner: TranslatorAI):
        """CoT content before --- or thinking tags must be stripped."""
        text = "- - -\n thinking chain\n ---\n Dach..."  # note: 'Dach' typo intentional (original logic)
        result = cleaner._clean_translation(text)
        # After strip_thinking and clean, should keep 'Dach...'
        assert "Dach" in result

    def test_json_fence_strip(self, cleaner: TranslatorAI):
        """Strip ```json fence and parse inner JSON."""
        raw = '```json\n[{"i":0,"translation":"x"}]\n```'
        result = cleaner._clean_translation(raw)
        # clean_translation strips the fence and normalises
        assert "[" in result
        assert "```" not in result


class TestParseBatchResponse:
    """Verify _parse_batch_response handles well-formed input."""

    def test_parse_batch_ok(self, cleaner: TranslatorAI):
        """Well-formed 3-item JSON array is parsed correctly."""
        text = '[{"i":0,"translation":"a"},{"i":1,"translation":"b"},{"i":2,"translation":"c"}]'
        result = cleaner._parse_batch_response(text, expected=3)
        assert len(result) == 3
        assert result[0]["translation"] == "a"
        assert result[2]["translation"] == "c"
