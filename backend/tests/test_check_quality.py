"""Tests for _check_translation_quality — both existing and new guards.

Includes quote-preservation, subtitle line-count, and existing path guards
(empty, echo, JSON leak, thinking leak, missing placeholders).

Function signature:
  _check_translation_quality(text=translation_output, source_text=source, target_lang, *, content_type="")
"""

import pytest
from translator.translator_ai import TranslatorAI


@pytest.fixture
def qc():
    """Build a minimal TranslatorAI instance for the static quality checker."""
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


class TestQuotePreservation:
    """§3.2 Q1 guard — quote preservation."""

    def test_quotes_preserved_vietnamese(self, qc: TranslatorAI):
        """Quotes in translation: 2 quotes → passes (preserved)."""
        # text=translation, source_text=source, target_lang
        assert qc._check_translation_quality(
            'Anh ấy nói "chào".', '"Hello," he said.', "vi",
        )

    @pytest.mark.parametrize('opening,closing', [('“', '”'), ('«', '»'), ('「', '」'), ('『', '』'), ('„', '“')])
    def test_translated_quote_typography(self, qc: TranslatorAI, opening, closing):
        assert qc._check_translation_quality(
            f'{opening}Ranh giới{closing} là bức tường phân cách các thế giới.',
            'The "Boundary" refers to a wall-like barrier between worlds.', 'vi', content_type='novel',
        )
        assert not qc._check_translation_quality('Ranh giới phân cách các thế giới.',
                                                  f'The {opening}Boundary{closing} separates worlds.', 'vi')

    def test_apostrophes_do_not_replace_missing_quotes(self, qc: TranslatorAI):
        assert not qc._check_translation_quality("It's a wall and it's tall.", 'The "Boundary" is a wall.', 'vi')

    def test_no_quotes_to_preserve(self, qc: TranslatorAI):
        """No quotes in source: pass."""
        assert qc._check_translation_quality("Anh ấy nói chào.", "Hello, he said.", "vi")

    def test_quotes_dropped(self, qc: TranslatorAI):
        """Source had 4 quotes, translation has 0 → dropped ≥2 → reject."""
        assert not qc._check_translation_quality("A và B", '"A" and "B"', "vi")

    def test_single_quote_dropped(self, qc: TranslatorAI):
        """Source had 2 quotes, translation has 1 -> dropped exactly 1 (allowed)."""
        assert qc._check_translation_quality('This is "A', '"A"', "vi")


class TestSubtitleLineCount:
    """§3.2 Q1 guard — subtitle line count matching."""

    def test_subtitle_mismatch(self, qc: TranslatorAI):
        """Subtitle with mismatched line count → reject."""
        assert not qc._check_translation_quality(
            "x\ny", "a\nb\nc", "vi", content_type="srt",
        )

    def test_subtitle_match(self, qc: TranslatorAI):
        """Subtitle with matching line count → pass."""
        assert qc._check_translation_quality(
            "x\ny", "a\nb", "vi", content_type="srt",
        )

    def test_novel_line_count_ignored(self, qc: TranslatorAI):
        """Novel content_type: line count is NOT enforced."""
        assert qc._check_translation_quality(
            "x\ny\nz", "a\nb\nc", "vi", content_type="novel",
        )

    def test_ass_subtitle_enforced(self, qc: TranslatorAI):
        """ASS subtitle format: line count enforced."""
        assert not qc._check_translation_quality(
            "x\ny", "a\nb\nc\nd", "vi", content_type="ass",
        )


class TestExistingGuards:
    """Existing quality guards should still work."""

    def test_empty_output(self, qc: TranslatorAI):
        """Empty output must be rejected."""
        assert not qc._check_translation_quality("", "Hello", "vi")

    def test_source_echo(self, qc: TranslatorAI):
        """Source echo (identical) must be rejected."""
        assert not qc._check_translation_quality("Hello", "Hello", "vi")

    def test_json_leak(self, qc: TranslatorAI):
        """JSON array leaking into output must be rejected."""
        assert not qc._check_translation_quality('[{"x":1}]', "Hello", "vi")

    def test_thinking_leak(self, qc: TranslatorAI):
        """Thinking prefix must be rejected."""
        assert not qc._check_translation_quality("Okay, the user said", "Hello", "vi")

    def test_missing_placeholder(self, qc: TranslatorAI):
        """Source had ⟦0⟧ but translation does not → reject."""
        assert not qc._check_translation_quality("hi there", "Hello ⟦0⟧ world", "vi")
