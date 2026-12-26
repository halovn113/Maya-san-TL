"""Regression test: _apply_consistency_fix_pipelined must patch the chunk the
consistency pass actually flagged, even when the session was created from a
chapter-filtered subset of the full file's chunks. Before the fix, it indexed
the full unfiltered `chunks` list with a position taken from the filtered
session's chunk_ids, patching an unrelated chunk instead.
"""

import asyncio
import json

from orchestration.session_manager import SessionManager
from api.translation import _apply_consistency_fix_pipelined


def _chunk(text: str, chapter: int) -> dict:
    return {"items": [{"text": text, "chapter": chapter}]}


class StubHumanizer:
    async def humanize_items(self, source_items, draft_items, chunk_id=""):
        return [f"[polished] {d}" for d in draft_items]


class StubPipeline:
    """Minimal stand-in exposing only what _apply_consistency_fix_pipelined uses."""

    def __init__(self, session_manager):
        self.session_manager = session_manager

    @staticmethod
    def _chunk_chapter(chunk: dict) -> int:
        return chunk["items"][0]["chapter"]

    async def _translate_single_chunk(self, chunk, chunk_index, prev_lines=None):
        text = chunk["items"][0]["text"]
        return {"items": [{"i": 0, "text": text, "translation": f"FIXED({text})"}], "cached": False}


def test_consistency_fix_patches_flagged_chunk_under_chapter_filter(tmp_path):
    root = tmp_path / "proj"
    (root / "translated").mkdir(parents=True)
    sm = SessionManager(root)

    # Full book has 3 chapters; only chapter 2 was selected for this translation run.
    all_chunks = [_chunk("Chapter one text.", 1), _chunk("Chapter two text.", 2), _chunk("Chapter three text.", 3)]
    working_chunks = [all_chunks[1]]  # what TranslationLoop.translate_chunks would have filtered to

    session = sm.create_session(file_id="book", total_chunks=1, content_type="novel", chunk_data=working_chunks)
    cid = session["chunk_ids"][0]
    sm.save_chunk_translation(session["id"], cid, [{"i": 0, "text": "Chapter two text.", "translation": "draft two"}])

    # Seed the saved output file the way assemble_translated_content/save_translated_output would.
    assembled = sm.assemble_translated_content(session["id"], all_chunks)
    out_path = root / "translated" / "book_translated.json"
    out_path.write_text(json.dumps(assembled, ensure_ascii=False, indent=2), encoding="utf-8")

    pipeline = StubPipeline(sm)
    humanizer = StubHumanizer()

    fixed = asyncio.run(_apply_consistency_fix_pipelined(
        pipeline, humanizer, root, "book", session["id"], [cid], all_chunks, chapter_indices=[2],
    ))

    assert fixed == 1
    saved = json.loads(out_path.read_text(encoding="utf-8"))
    # Chapter two's chunk (index 1) got the fix; chapters one and three are untouched.
    assert "FIXED(Chapter two text.)" in saved[1]["items"][0]["translation"]
    assert saved[0].get("translated") is False
    assert saved[2].get("translated") is False
