"""Tests for X2 — KB snippets max_chars capped at 800."""

from pathlib import Path
import pytest
from knowledge.knowledge_compiler import KnowledgeCompiler


class TestKbTrim:
    """X2 — KB snippets cap to 800 chars."""

    def test_build_passes_kb_max_chars_800(self, tmp_project_root: Path):
        """KnowledgeCompiler.build() calls _get_kb_snippets which calls
        kb.get_snippets with max_chars=800."""
        compiler = KnowledgeCompiler(tmp_project_root, target_lang="vi", content_type="novel")

        # Monkey-patch kb.get_kb_manager to wrap get_snippets with a recorder
        from knowledge.kb_manager import get_kb_manager
        kb = get_kb_manager()
        original_get_snippets = kb.get_snippets
        recorded = {}

        def recording_get_snippets(**kwargs):
            recorded.update(kwargs)
            return original_get_snippets(**kwargs)

        kb.get_snippets = recording_get_snippets
        try:
            # Call build with some text that triggers KB lookup
            _ = compiler.build(chunk_text="castle sword magic", chunk_id="test_kb")
        finally:
            kb.get_snippets = original_get_snippets  # restore singleton state

        assert "max_chars" in recorded, "get_snippets was not called"
        assert recorded["max_chars"] == 800, (
            f"Expected max_chars=800, got {recorded['max_chars']}"
        )
        assert recorded.get("max_snippets") == 3, (
            f"Expected max_snippets=3 unchanged, got {recorded.get('max_snippets')}"
        )
