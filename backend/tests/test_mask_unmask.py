"""Tests for _mask_locked_terms / _unmask_locked_terms round-trip.

Verifies that locked terms are replaced with opaque tokens during translation
and correctly substituted back after.
"""

from translation.translation_loop import TranslationLoop


class TestMaskUnmask:
    """Round-trip and consistency tests for locked-term masking."""

    def test_round_trip_single(self):
        """A single locked term masks to ⟦0⟧ and unmask recovers the target."""
        ph_map: dict[str, str] = {}
        src_to_ph: dict[str, str] = {}
        locked = [("John", "Locke")]
        text = "John went to the store."
        masked = TranslationLoop._mask_locked_terms(text, locked, src_to_ph, ph_map)
        assert "⟦0⟧" in masked
        assert "John" not in masked  # locked source replaced

        unmasked = TranslationLoop._unmask_locked_terms(masked, ph_map)
        assert "Locke" in unmasked  # target substituted
        assert "⟦0⟧" not in unmasked

    def test_two_distinct_terms(self):
        """Two distinct terms map to two distinct tokens."""
        ph_map: dict[str, str] = {}
        src_to_ph: dict[str, str] = {}
        locked = [("John", "John"), ("Alice", "Alice")]
        text = "John met Alice."
        masked = TranslationLoop._mask_locked_terms(text, locked, src_to_ph, ph_map)
        assert "⟦0⟧" in masked
        assert "⟦1⟧" in masked
        assert len(ph_map) == 2

    def test_same_term_twice(self):
        """Same locked term appearing twice uses the same token both times."""
        ph_map: dict[str, str] = {}
        src_to_ph: dict[str, str] = {}
        locked = [("John", "Locke")]
        text = "John said John was here."
        masked = TranslationLoop._mask_locked_terms(text, locked, src_to_ph, ph_map)
        count = masked.count("⟦0⟧")
        assert count == 2, f"Expected 2 occurrences, got {count}"

    def test_tolerant_unmask_spaces(self):
        """Unmask tolerates spaces inside the bracket: ⟦ 0 ⟧."""
        ph_map = {"⟦0⟧": "Locke"}
        result = TranslationLoop._unmask_locked_terms("Hello ⟦ 0 ⟧ world", ph_map)
        assert "Locke" in result
        assert "⟦" not in result

    def test_unmask_untouched_if_no_map(self):
        """Unmask with empty ph_map leaves text unchanged."""
        result = TranslationLoop._unmask_locked_terms("Hello world", {})
        assert result == "Hello world"
