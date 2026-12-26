"""Start/preflight/restore use the real task boundary with only providers mocked."""
import asyncio
import json
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from api.models import TranslationStartRequest
from orchestration.translation_revision import output_path, file_hash, revisions


def test_existing_file_requires_explicit_choice_and_task_lock(tmp_path, monkeypatch):
    from api import translation
    from orchestration import project_manager
    from translator.translator_ai import TranslatorAI
    root = tmp_path
    (root / 'source').mkdir()
    (root / 'translated').mkdir()
    source = {'chunks': [{'chunk_index': 0, 'items': [{'text': 'Hello', 'source_ref': '0'}]}], 'content_type': 'novel'}
    (root / 'source/book_chunks.json').write_text(json.dumps(source))
    draft = [{'chunk_index': 0, 'translated': True, 'items': [{'text': 'Hello', 'source_ref': '0', 'translation': 'Xin chào'}]}]
    output_path(root, 'book').write_text(json.dumps(draft))
    project = {'id': 'actions-test', 'root_path': str(root), 'target_lang': 'vi'}
    manager = AsyncMock()
    manager.get_project.return_value = project
    monkeypatch.setattr(project_manager, 'get_project_manager', AsyncMock(return_value=manager))
    async def fake_translate(self, items, **kwargs):
        await asyncio.sleep(0)
        return [{**item, 'translation': 'Chào bạn', 'model': 'mock'} for item in items]
    monkeypatch.setattr(TranslatorAI, 'translate_batch', fake_translate)
    async def check():
        info = await translation.translation_actions(project['id'], 'book')
        with pytest.raises(HTTPException) as error:
            await translation.start_translation(project['id'], TranslationStartRequest(project_id=project['id'], file_id='book'))
        assert error.value.status_code == 409
        request = TranslationStartRequest(project_id=project['id'], file_id='book', action='retranslate', expected_output_hash=info['output_hash'])
        task = await translation.start_translation(project['id'], request)
        with pytest.raises(HTTPException) as error:
            await translation.start_translation(project['id'], request)
        assert error.value.status_code == 409
        active = translation._action_tasks[project['id']]
        await active
        assert translation._task_status[task['task_id']]['status'] == 'completed'
        assert len(revisions(root, 'book')) == 1
        assert json.loads(output_path(root, 'book').read_text(encoding='utf-8'))[0]['items'][0]['translation'] == 'Chào bạn'
        revision = revisions(root, 'book')[0]['id']
        await translation.restore_translation_revision(project['id'], 'book', revision, {'output_hash': file_hash(output_path(root, 'book'))})
        assert json.loads(output_path(root, 'book').read_text(encoding='utf-8')) == draft
        translation._task_status.pop(task['task_id'], None)
    asyncio.run(check())


def test_review_preview_contract_is_readonly(tmp_path, monkeypatch):
    from docx import Document
    from api import translation
    from orchestration import project_manager
    from parser.source_document import read_document
    from translation import docx_findings
    (tmp_path / 'source').mkdir()
    document = Document()
    paragraph = document.add_paragraph()
    paragraph.add_run('Label')
    paragraph.add_run(': Content')
    source_path = tmp_path / 'source/book.docx'
    document.save(source_path)
    manifest, items = read_document(source_path, legacy=True)
    source = {'source_document': manifest, 'chunks': [{'chunk_index': 0, 'items': items}]}
    (tmp_path / 'source/book_chunks.json').write_text(json.dumps(source), encoding='utf-8')
    draft = [{'chunk_index': 0, 'translated': True, 'items': [{**item, 'translation': text} for item, text in zip(items, ['Nhãn', 'Nội dung'])]}]
    output_path(tmp_path, 'book').parent.mkdir()
    output_path(tmp_path, 'book').write_text(json.dumps(draft), encoding='utf-8')
    manager = AsyncMock()
    manager.get_project.return_value = {'id': 'preview-test', 'root_path': str(tmp_path), 'target_lang': 'vi'}
    monkeypatch.setattr(project_manager, 'get_project_manager', AsyncMock(return_value=manager))
    monkeypatch.setattr(docx_findings, 'create_provider_from_role', lambda *_: pytest.fail('Preview must not call AI'))
    before = {path.relative_to(tmp_path): path.read_bytes() for path in tmp_path.rglob('*') if path.is_file()}
    result = asyncio.run(translation.preview_review_selection('preview-test', 'book', TranslationStartRequest(project_id='preview-test', file_id='book', action='improve')))
    assert result == {'selected': 1, 'ai_paragraphs': 0, 'deterministic_proposals': 1, 'skipped_complex': 0, 'reasons': {'boundary': 1}}
    assert before == {path.relative_to(tmp_path): path.read_bytes() for path in tmp_path.rglob('*') if path.is_file()}


def test_empty_failed_output_is_not_translation_and_live_checkpoint_is_visible(tmp_path, monkeypatch):
    import os
    from api import translation
    from orchestration import project_manager
    from orchestration.session_manager import SessionManager
    from translation.file_actions import preflight
    chunks = [{'chunk_index': 0, 'items': [{'text': 'Hello world'}]},
              {'chunk_index': 1, 'items': [{'text': 'Good morning'}]}]
    source = {'chunks': chunks}
    (tmp_path / 'source').mkdir()
    (tmp_path / 'source/book_chunks.json').write_text(json.dumps(source), encoding='utf-8')
    output = output_path(tmp_path, 'book')
    output.parent.mkdir()
    empty = [{**chunk, 'translated': False} for chunk in chunks]
    output.write_text(json.dumps(empty), encoding='utf-8')
    original = output.read_bytes()
    assert preflight(tmp_path, 'book', source)['has_translation'] is False
    sm = SessionManager(tmp_path)
    session = sm.create_session('book', len(chunks), chunk_data=chunks)
    translated = [{'text': 'Hello world', 'translation': 'Xin chào thế giới'}]
    sm.save_chunk_translation(session['id'], session['chunk_ids'][0], translated)
    # Deterministic file ordering even on filesystems with coarse timestamps.
    os.utime(output, ns=(1, 1))
    manager = AsyncMock()
    manager.get_project.return_value = {'id': 'live-output', 'root_path': str(tmp_path)}
    monkeypatch.setattr(project_manager, 'get_project_manager', AsyncMock(return_value=manager))
    result = asyncio.run(translation.get_translated_output('live-output', 'book'))
    assert result[0]['translated'] is True
    assert result[0]['items'] == translated
    assert result[1]['translated'] is False
    assert preflight(tmp_path, 'book', source)['has_translation'] is True
    assert output.read_bytes() == original
    sm.abandon_session(session['id'])
    assert preflight(tmp_path, 'book', source)['has_translation'] is False


@pytest.mark.parametrize('wrapped', [True, False])
def test_partial_draft_still_requires_confirmation(tmp_path, wrapped):
    from translation.file_actions import preflight
    chunks = [{'chunk_index': 0, 'items': [{'text': 'Hello world'}]}]
    draft = [{'chunk_index': 0, 'translated': False, 'items': [{'text': 'Hello world', 'translation': 'Xin chào'}]}]
    output = output_path(tmp_path, 'book')
    output.parent.mkdir()
    output.write_text(json.dumps({'chunks': draft} if wrapped else draft), encoding='utf-8')
    assert preflight(tmp_path, 'book', {'chunks': chunks})['has_translation'] is True
