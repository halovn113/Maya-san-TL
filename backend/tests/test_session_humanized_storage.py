"""Tests for the humanized (polished) chunk overlay storage in SessionManager.

Covers the new humanized.json file: round-trip, empty-session behavior, and
overwrite semantics (same chunk_id overwrites, never duplicates).
"""

import json

from orchestration.session_manager import SessionManager


def _make_session(root) -> SessionManager:
    sm = SessionManager(root)
    sm.create_session(file_id="file_x", total_chunks=2, content_type="novel")
    return sm


def _session_id(sm: SessionManager) -> str:
    sessions = sm.list_sessions()
    assert sessions, "expected a session to exist"
    return sessions[0]["id"]


def test_save_and_get_round_trip(tmp_path):
    sm = _make_session(tmp_path)
    sid = _session_id(sm)
    items = [{"i": 0, "text": "Hi.", "translation": "Chào."}]

    sm.save_chunk_humanized(sid, "chunk_0000_abc", items)

    humanized = sm.get_humanized_chunks(sid)
    assert "chunk_0000_abc" in humanized
    assert humanized["chunk_0000_abc"] == items


def test_get_empty_session_returns_empty_dict(tmp_path):
    sm = _make_session(tmp_path)
    sid = _session_id(sm)

    assert sm.get_humanized_chunks(sid) == {}


def test_save_twice_overwrites_not_duplicates(tmp_path):
    sm = _make_session(tmp_path)
    sid = _session_id(sm)

    sm.save_chunk_humanized(sid, "chunk_0000_abc", [{"i": 0, "translation": "v1"}])
    sm.save_chunk_humanized(sid, "chunk_0000_abc", [{"i": 0, "translation": "v2"}])

    humanized = sm.get_humanized_chunks(sid)
    assert len(humanized) == 1, "same chunk_id must overwrite, not grow the file"
    assert humanized["chunk_0000_abc"][0]["translation"] == "v2"


def test_draft_translations_untouched_by_humanized(tmp_path):
    """Saving humanized output must not clobber the draft translations file."""
    sm = _make_session(tmp_path)
    sid = _session_id(sm)

    sm.save_chunk_translation(sid, "chunk_0000_abc", [{"i": 0, "translation": "draft"}])
    sm.save_chunk_humanized(sid, "chunk_0000_abc", [{"i": 0, "translation": "polished"}])

    drafts = sm.get_translated_chunks(sid)
    assert drafts["chunk_0000_abc"][0]["translation"] == "draft"

    humanized = sm.get_humanized_chunks(sid)
    assert humanized["chunk_0000_abc"][0]["translation"] == "polished"


def test_corrupt_humanized_file_returns_empty(tmp_path):
    sm = _make_session(tmp_path)
    sid = _session_id(sm)

    humanized_path = tmp_path / "sessions" / sid / "humanized.json"
    humanized_path.write_text("{not valid json", encoding="utf-8")

    assert sm.get_humanized_chunks(sid) == {}
