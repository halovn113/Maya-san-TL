"""Tests for C1 — dead-path cleanup: pipeline.py and context_builder.py removed."""

import orchestration
import translator
import pytest


class TestDeadPathRemoved:
    """C1 — dead-path cleanup verification."""

    def test_pipeline_not_in_orchestration_all(self):
        """"TranslationPipeline" no longer in orchestration.__all__."""
        assert "TranslationPipeline" not in orchestration.__all__

    def test_context_builder_not_in_translator_all(self):
        """"ContextBuilder" no longer in translator.__all__."""
        assert "ContextBuilder" not in translator.__all__

    def test_import_pipeline_raises(self):
        """from orchestration import TranslationPipeline raises AttributeError."""
        import importlib
        with pytest.raises((ImportError, AttributeError)):
            importlib.import_module("orchestration").TranslationPipeline

    def test_import_context_builder_raises(self):
        """from translator import ContextBuilder raises ImportError/AttributeError."""
        import importlib
        with pytest.raises((ImportError, AttributeError)):
            getattr(importlib.import_module("translator"), "ContextBuilder")

    def test_translation_loop_still_importable(self):
        """TranslationLoop remains importable."""
        from translation.translation_loop import TranslationLoop
        assert TranslationLoop is not None
