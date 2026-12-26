"""Regression test: assemble_translated_content must pair each original chunk
with its own translation by content hash, not by raw list position, when the
session was created from a chapter-filtered subset (fewer chunk_ids than
original_chunks). Before the fix, translating one chapter out of many wrote
that chapter's translation onto original_chunks[0] instead of onto itself,
leaving the actually-requested chapter untranslated.
"""

from orchestration.session_manager import SessionManager


def _chunk(text: str) -> dict:
    return {"items": [{"text": text}]}


def test_chapter_filtered_translation_lands_on_correct_chunk(tmp_path):
    sm = SessionManager(tmp_path)

    all_chunks = [_chunk("Chapter one."), _chunk("Chapter two."), _chunk("Chapter three.")]
    # Only chunk index 1 ("Chapter two.") was selected/translated — mirrors
    # what TranslationLoop.translate_chunks does when chapter_indices narrows
    # `chunks` down to `working_chunks` before calling create_session.
    working_chunks = [all_chunks[1]]

    session = sm.create_session(
        file_id="book", total_chunks=1, content_type="novel", chunk_data=working_chunks,
    )
    chunk_id = session["chunk_ids"][0]
    sm.save_chunk_translation(session["id"], chunk_id, [{"i": 0, "translation": "Chuong hai."}])

    assembled = sm.assemble_translated_content(session["id"], all_chunks)

    assert len(assembled) == 3
    assert assembled[0]["translated"] is False
    assert assembled[1]["translated"] is True
    assert assembled[1]["items"][0]["translation"] == "Chuong hai."
    assert assembled[2]["translated"] is False
