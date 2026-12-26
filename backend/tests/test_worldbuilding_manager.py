"""Tests for WorldManager (backend/memory/worldbuilding.py)."""
import pytest
from pathlib import Path

from memory.worldbuilding import WorldManager


def test_add_get_update_delete(tmp_path: Path):
    wm = WorldManager(tmp_path)

    entry = wm.add_entry(
        "magic_system", "Phép thuật máu",
        description="Dùng máu làm giá", rules=["Trả giá bằng tuổi thọ"], keywords=["phép thuật máu"],
    )
    assert entry["category"] == "magic_system"
    assert wm.get("magic_system", entry["id"]) == entry

    updated = wm.update_entry("magic_system", entry["id"], description="Dùng máu tươi làm giá")
    assert "tươi" in updated["description"]

    assert wm.delete_entry("magic_system", entry["id"]) is True
    assert wm.get("magic_system", entry["id"]) is None
    assert wm.delete_entry("magic_system", entry["id"]) is False


def test_invalid_category_raises(tmp_path: Path):
    wm = WorldManager(tmp_path)
    with pytest.raises(ValueError):
        wm.add_entry("not_a_category", "X")


def test_duplicate_name_gets_deduped_id(tmp_path: Path):
    wm = WorldManager(tmp_path)
    e1 = wm.add_entry("lore", "Truyền thuyết")
    e2 = wm.add_entry("lore", "Truyền thuyết")
    assert e1["id"] != e2["id"]


def test_get_all_scoped_to_category(tmp_path: Path):
    wm = WorldManager(tmp_path)
    wm.add_entry("magic_system", "A")
    wm.add_entry("geography", "B")
    assert list(wm.get_all("magic_system").values())[0]["name"] == "A"
    assert list(wm.get_all("geography").values())[0]["name"] == "B"


def test_find_relevant_matches_across_categories(tmp_path: Path):
    wm = WorldManager(tmp_path)
    wm.add_entry("magic_system", "Phép thuật máu", keywords=["phép thuật máu"])
    wm.add_entry("geography", "Núi Bạc", keywords=["núi bạc"])

    results = wm.find_relevant("Anh ta dùng phép thuật máu để trốn thoát.")
    assert len(results) == 1
    assert results[0]["name"] == "Phép thuật máu"

    assert wm.find_relevant("Không liên quan.") == []
