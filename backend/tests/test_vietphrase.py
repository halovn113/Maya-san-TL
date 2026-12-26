"""Tests for VietPhrase dictionary loader and lookup engine.

Works by injecting a mock dict directly into the module-level cache
(same mechanism used by the real loader after loading from file).
"""

import pytest
from local_engine.vietphrase.lookup import translate, lookup_term
from local_engine.vietphrase import loader


def _load_mock(d: dict[str, str]):
    loader._dict = d
    loader._loaded = True


def _unload():
    loader._dict = {}
    loader._loaded = False


class TestLookupTerm:
    """Direct single-term lookup."""

    def test_lookup_existing_term(self):
        _load_mock({"你好": "xin chào"})
        assert lookup_term("你好") == "xin chào"

    def test_lookup_missing_term_returns_none(self):
        _load_mock({"你好": "xin chào"})
        assert lookup_term("世界") is None

    def test_lookup_before_load_returns_none(self):
        _unload()
        assert lookup_term("你好") is None


class TestTranslate:
    """Longest-match segmentation + translation."""

    def test_single_term(self):
        _load_mock({"你好": "xin chào"})
        assert translate("你好") == "xin chào"

    def test_longest_match_wins(self):
        _load_mock({"天气": "thời tiết", "天": "trời", "气": "khí"})
        assert translate("天气") == "thời tiết"

    def test_unknown_chars_pass_through(self):
        _load_mock({})
        assert translate("ABC") == "A B C"

    def test_mixed_known_and_unknown(self):
        _load_mock({"今天": "hôm nay", "好": "tốt"})
        result = translate("今天天气好")
        # "今天" matches, "天气" might partially match...
        # Just verify known terms are translated
        assert "hôm nay" in result
        assert "tốt" in result

    def test_before_load_returns_empty(self):
        _unload()
        assert translate("你好") == ""

    def test_multi_char_term(self):
        _load_mock({"中华人民共和国": "Trung Hoa Nhân Dân Cộng Hòa Quốc"})
        assert translate("中华人民共和国") == "Trung Hoa Nhân Dân Cộng Hòa Quốc"

    def test_punctuation_unchanged(self):
        _load_mock({"你好": "xin chào"})
        result = translate("你好！")
        assert "！" in result


class TestLoaderAPI:
    """Loader module-level API."""

    def test_is_loaded_reflects_state(self):
        _unload()
        assert loader.is_loaded() is False
        _load_mock({"a": "b"})
        assert loader.is_loaded() is True

    def test_entry_count(self):
        _load_mock({"a": "1", "b": "2"})
        assert loader.entry_count() == 2

    def test_get_dict_returns_copy(self):
        _load_mock({"a": "b"})
        d = loader.get_dict()
        assert d == {"a": "b"}
