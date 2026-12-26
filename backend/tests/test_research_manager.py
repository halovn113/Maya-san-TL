"""Tests for ResearchManager (backend/memory/research.py)."""
from pathlib import Path

from memory.research import ResearchManager


def test_add_get_update_delete(tmp_path: Path):
    rm = ResearchManager(tmp_path)

    fact = rm.add_fact("Katana", "Rèn từ tamahagane", keywords=["katana", "kiếm Nhật"], category="historical")
    assert fact["category"] == "historical"
    assert rm.get(fact["id"]) == fact

    updated = rm.update_fact(fact["id"], note="Rèn từ thép tamahagane nhiều lớp")
    assert "nhiều lớp" in updated["note"]

    assert rm.delete_fact(fact["id"]) is True
    assert rm.get(fact["id"]) is None
    assert rm.delete_fact(fact["id"]) is False


def test_invalid_category_falls_back_to_general(tmp_path: Path):
    rm = ResearchManager(tmp_path)
    fact = rm.add_fact("X", "note", category="not_a_real_category")
    assert fact["category"] == "general"


def test_find_relevant_matches_keyword_substring(tmp_path: Path):
    rm = ResearchManager(tmp_path)
    rm.add_fact("Katana", "Kiếm truyền thống Nhật Bản", keywords=["katana"], category="historical")
    rm.add_fact("Núi lửa", "Phun trào theo chu kỳ", keywords=["núi lửa"], category="scientific")

    results = rm.find_relevant("Anh ta rút katana ra khỏi vỏ.")
    assert len(results) == 1
    assert results[0]["topic"] == "Katana"

    assert rm.find_relevant("Không liên quan gì cả.") == []


def test_list_all(tmp_path: Path):
    rm = ResearchManager(tmp_path)
    rm.add_fact("A", "a")
    rm.add_fact("B", "b")
    assert len(rm.list_all()) == 2
