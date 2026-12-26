"""Tests for T4 — KnowledgeCompiler.build calls get_chapter_context(max_chars=600)."""

from pathlib import Path
import pytest

from knowledge.knowledge_compiler import KnowledgeCompiler


class TestSummaryTrim:
    """T4 — Summary context trim to 600 chars."""

    def test_build_passes_max_chars_600(self, tmp_project_root: Path):
        """KnowledgeCompiler.build passes max_chars=600 to get_chapter_context."""
        compiler = KnowledgeCompiler(
            tmp_project_root, target_lang="vi", content_type="novel",
        )

        # Record the max_chars argument
        recorded_kwargs = {}

        original_method = compiler.summary.get_chapter_context

        def recording_get_chapter_context(max_chars: int = 1500) -> str:
            recorded_kwargs["max_chars"] = max_chars
            return original_method(max_chars=max_chars)

        compiler.summary.get_chapter_context = recording_get_chapter_context

        # Call build
        _ = compiler.build(chunk_text="some text here", chunk_id="test_id")

        assert "max_chars" in recorded_kwargs, "get_chapter_context was not called"
        assert recorded_kwargs["max_chars"] == 600, (
            f"Expected max_chars=600, got {recorded_kwargs['max_chars']}"
        )
