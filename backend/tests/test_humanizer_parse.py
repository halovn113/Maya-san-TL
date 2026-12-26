"""Tests for Humanizer._parse_humanize_response.

Verifies parsing of structured (dict-array), plain-string-array, and
short-response (backfill) patterns.
"""

from humanizer.humanizer import Humanizer


class TestHumanizerParse:
    """_parse_humanize_response output shape and backfill."""

    def test_dict_array(self):
        """[{"i":0,"translation":"a"},{"i":1,"translation":"b"}] → ["a","b"]."""
        result = Humanizer._parse_humanize_response(
            '[{"i":0,"translation":"a"},{"i":1,"translation":"b"}]',
            expected=2,
        )
        assert result == ["a", "b"]

    def test_plain_string_array(self):
        """["a","b"] → ["a","b"] (positional)."""
        result = Humanizer._parse_humanize_response(
            '["a", "b"]',
            expected=2,
        )
        assert result == ["a", "b"]

    def test_short_response_raises_value_error(self):
        """Short response (1 item, expected 2) now raises ValueError
        per Q5 guard — partial humanizer responses are rejected."""
        import pytest
        with pytest.raises(ValueError, match="count mismatch"):
            Humanizer._parse_humanize_response(
                '[{"i":0,"translation":"only"}]',
                expected=2,
            )
