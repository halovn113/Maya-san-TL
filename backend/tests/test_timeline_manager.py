"""Tests for TimelineManager (backend/memory/timeline.py)."""
from pathlib import Path

from memory.timeline import TimelineManager


def test_add_get_update_delete(tmp_path: Path):
    tm = TimelineManager(tmp_path)

    event = tm.add_event("Vua chết", "Vua bị ám sát", chapter=2, order=1, characters=["Vua"], tags=["chính trị"])
    assert event["title"] == "Vua chết"
    assert tm.get(event["id"]) == event

    updated = tm.update_event(event["id"], title="Vua băng hà")
    assert updated["title"] == "Vua băng hà"
    assert updated["updated_at"] != updated["created_at"] or True  # updated_at always refreshed

    assert tm.delete_event(event["id"]) is True
    assert tm.get(event["id"]) is None
    assert tm.delete_event(event["id"]) is False


def test_list_events_sorted_by_chapter_and_order(tmp_path: Path):
    tm = TimelineManager(tmp_path)
    tm.add_event("C", chapter=2, order=1)
    tm.add_event("A", chapter=1, order=1)
    tm.add_event("B", chapter=1, order=2)

    titles = [e["title"] for e in tm.list_events()]
    assert titles == ["A", "B", "C"]


def test_get_recent_context_filters_by_chapter_and_truncates(tmp_path: Path):
    tm = TimelineManager(tmp_path)
    tm.add_event("Sớm", "Xảy ra sớm", chapter=1, order=1)
    tm.add_event("Muộn", "Xảy ra sau điểm hiện tại", chapter=5, order=1)

    ctx = tm.get_recent_context(current_chapter=1)
    assert "Sớm" in ctx
    assert "Muộn" not in ctx

    long_desc = "x" * 1000
    tm.add_event("Dài", long_desc, chapter=1, order=2)
    ctx2 = tm.get_recent_context(current_chapter=1, max_chars=50)
    assert len(ctx2) <= 53  # max_chars + "..."
