"""Offline staged repair, rerun, isolated memory, and revision checks."""
import asyncio
import copy
import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from api.models import TranslationStartRequest
from director.ai_provider import AiConfig
from knowledge.knowledge_compiler import KnowledgeCompiler
from orchestration.translation_revision import file_hash, output_path, publish, restore, revisions
from translation.file_actions import run_action
from translation.improvement import improve


def seed(root):
    (root / 'source').mkdir()
    (root / 'translated').mkdir()
    chunks = [{'chunk_index': 0, 'items': [{'text': 'Hello', 'source_ref': '0'}, {'text': 'World', 'source_ref': '1'}]}]
    data = {'chunks': chunks, 'content_type': 'novel'}
    (root / 'source/book_chunks.json').write_text(json.dumps(data), encoding='utf-8')
    draft = copy.deepcopy(chunks)
    draft[0]['translated'] = True
    draft[0]['items'][0]['translation'] = 'Xin chào'
    draft[0]['items'][1]['translation'] = '#8.18: corrupt context'
    output_path(root, 'book').write_text(json.dumps(draft), encoding='utf-8')
    return data, draft


def test_detected_improve_only_repairs_invalid_item(tmp_path, monkeypatch):
    data, draft = seed(tmp_path)
    from translator.translator_ai import TranslatorAI
    calls = []
    async def translate(self, items, **kwargs):
        calls.extend(items)
        return [{**item, 'translation': 'Thế giới', 'model': 'mock'} for item in items]
    monkeypatch.setattr(TranslatorAI, 'translate_batch', translate)
    result, stats = asyncio.run(improve(data['chunks'], draft, AiConfig(), KnowledgeCompiler(tmp_path), 'vi', 'detected', [], lambda *a: None))
    assert [item['text'] for item in calls] == ['World']
    assert result[0]['items'][0] == draft[0]['items'][0]
    assert result[0]['items'][1]['translation'] == 'Thế giới'
    assert stats['repaired'] == 1
    assert output_path(tmp_path, 'book').read_text(encoding='utf-8') == json.dumps(draft)


def test_revisions_restore_and_conflict_do_not_lose_output(tmp_path):
    seed(tmp_path)
    path = output_path(tmp_path, 'book')
    before = path.read_bytes()
    source_hash = file_hash(tmp_path / 'source/book_chunks.json')
    assert publish(tmp_path, 'book', b'[]', file_hash(path), source_hash, 'improve', 'vi')
    history = revisions(tmp_path, 'book')
    assert len(history) == 1
    with pytest.raises(ValueError, match='changed'):
        publish(tmp_path, 'book', before, 'wrong-hash', source_hash, 'retranslate', 'vi')
    assert path.read_bytes() == b'[]'
    restore(tmp_path, 'book', history[0]['id'], file_hash(path))
    assert path.read_bytes() == before
    assert len(revisions(tmp_path, 'book')) == 2
    with pytest.raises(ValueError):
        restore(tmp_path, '../other', history[0]['id'], file_hash(path))


def test_noop_improve_has_no_revision_and_failed_repair_retains_output(tmp_path, monkeypatch):
    data, draft = seed(tmp_path)
    draft[0]['items'][1]['translation'] = 'Thế giới'
    output_path(tmp_path, 'book').write_text(json.dumps(draft), encoding='utf-8')
    before = output_path(tmp_path, 'book').read_bytes()
    request = TranslationStartRequest(project_id='p1', file_id='book', action='improve', expected_output_hash=file_hash(output_path(tmp_path, 'book')))
    result = asyncio.run(run_action({'id': 'p1', 'root_path': str(tmp_path)}, request, data, AiConfig(), lambda *a: None, tmp_path / 'sessions/run/workspace'))
    assert not result['published']
    assert output_path(tmp_path, 'book').read_bytes() == before
    assert not revisions(tmp_path, 'book')


def test_fresh_retranslate_never_injects_shared_or_global_memory(tmp_path, monkeypatch):
    data, draft = seed(tmp_path)
    from memory import DictionaryManager
    DictionaryManager(tmp_path).add_entry('Hello', 'SECRET_SHARED_MEMORY', locked=True)
    from knowledge import get_global_learning_manager
    global_manager = get_global_learning_manager()
    monkeypatch.setattr(global_manager, 'get_relevant', lambda *a: {'terms': [{'source': 'World', 'target': 'SECRET_GLOBAL_MEMORY'}]})
    from director.bootstrap import BootstrapAnalyzer
    monkeypatch.setattr(BootstrapAnalyzer, 'run', AsyncMock())
    from translator.translator_ai import TranslatorAI
    prompts = []
    async def translate(self, items, **kwargs):
        prompts.append(kwargs)
        return [{**item, 'translation': 'Bản dịch mới', 'model': 'mock'} for item in items]
    monkeypatch.setattr(TranslatorAI, 'translate_batch', translate)
    request = TranslationStartRequest(project_id='p1', file_id='book', action='retranslate', memory_policy='fresh', expected_output_hash=file_hash(output_path(tmp_path, 'book')))
    asyncio.run(run_action({'id': 'p1', 'root_path': str(tmp_path)}, request, data, AiConfig(), lambda *a: None, tmp_path / 'sessions/fresh/workspace'))
    assert 'SECRET_SHARED_MEMORY' not in json.dumps(prompts)
    assert 'SECRET_GLOBAL_MEMORY' not in json.dumps(prompts)
    assert DictionaryManager(tmp_path).get_all()
    assert len(revisions(tmp_path, 'book')) == 1


def test_failed_repair_keeps_canonical_and_stages_candidate(tmp_path, monkeypatch):
    data, draft = seed(tmp_path)
    from translator.translator_ai import TranslatorAI
    async def bad(self, items, **kwargs):
        return [{**item, 'translation': '#8.18: still corrupt', 'error': 'invalid'} for item in items]
    monkeypatch.setattr(TranslatorAI, 'translate_batch', bad)
    before = output_path(tmp_path, 'book').read_bytes()
    request = TranslationStartRequest(project_id='p1', file_id='book', action='improve', expected_output_hash=file_hash(output_path(tmp_path, 'book')))
    workspace = tmp_path / 'sessions/failed/workspace'
    with pytest.raises(ValueError, match='could not be repaired'):
        asyncio.run(run_action({'id': 'p1', 'root_path': str(tmp_path)}, request, data, AiConfig(), lambda *a: None, workspace))
    assert output_path(tmp_path, 'book').read_bytes() == before
    assert output_path(workspace, 'book').exists()
    assert not revisions(tmp_path, 'book')


def test_shared_memory_is_read_only_and_cache_is_not_copied(tmp_path, monkeypatch):
    data, draft = seed(tmp_path)
    from memory import DictionaryManager
    DictionaryManager(tmp_path, target_lang='vi').add_entry('World', 'Thế giới', locked=True)
    cache = tmp_path / 'knowledge/cache/translation'
    cache.mkdir(parents=True)
    (cache / 'old.json').write_text('old cached translation')
    from translator.translator_ai import TranslatorAI
    calls = []
    async def translate(self, items, **kwargs):
        calls.append(kwargs)
        return [{**item, 'translation': item['text'] if '⟦' in item['text'] else 'Xin chào', 'model': 'mock'} for item in items]
    monkeypatch.setattr(TranslatorAI, 'translate_batch', translate)
    before = {str(p): p.read_bytes() for p in (tmp_path / 'knowledge').rglob('*') if p.is_file()}
    request = TranslationStartRequest(project_id='p1', file_id='book', action='retranslate', expected_output_hash=file_hash(output_path(tmp_path, 'book')))
    workspace = tmp_path / 'sessions/keep/workspace'
    asyncio.run(run_action({'id': 'p1', 'root_path': str(tmp_path)}, request, data, AiConfig(), lambda *a: None, workspace))
    assert calls and 'Thế giới' in calls[0]['glossary']
    assert not (workspace / 'knowledge/cache').exists()
    assert all(Path(path).read_bytes() == content for path, content in before.items())


def test_chapter_only_rerun_preserves_other_chapter_metadata(tmp_path, monkeypatch):
    data, draft = seed(tmp_path)
    data['chunks'].append({'chunk_index': 1, 'items': [{'text': 'Another chapter', 'source_ref': '2'}]})
    draft.append({'chunk_index': 1, 'translated': True, 'humanized': True, 'custom': 'kept', 'items': [{'text': 'Another chapter', 'source_ref': '2', 'translation': 'Chương khác'}]})
    (tmp_path / 'source/book_chunks.json').write_text(json.dumps(data), encoding='utf-8')
    output_path(tmp_path, 'book').write_text(json.dumps(draft), encoding='utf-8')
    from translator.translator_ai import TranslatorAI
    async def translate(self, items, **kwargs):
        return [{**item, 'translation': 'Mới', 'model': 'mock'} for item in items]
    monkeypatch.setattr(TranslatorAI, 'translate_batch', translate)
    request = TranslationStartRequest(project_id='p1', file_id='book', action='retranslate', chapter_indices=[1], expected_output_hash=file_hash(output_path(tmp_path, 'book')))
    asyncio.run(run_action({'id': 'p1', 'root_path': str(tmp_path)}, request, data, AiConfig(), lambda *a: None, tmp_path / 'sessions/chapter/workspace'))
    assert json.loads(output_path(tmp_path, 'book').read_text(encoding='utf-8'))[1] == draft[1]


def test_full_review_only_retranslates_flagged_segment(tmp_path, monkeypatch):
    data, draft = seed(tmp_path)
    draft[0]['items'][1]['translation'] = 'Thế giới'
    from translation import improvement
    reviewer = AsyncMock()
    reviewer.generate.return_value = '[{"i":1,"reason":"Terminology issue"}]'
    monkeypatch.setattr(improvement, 'create_provider_from_role', lambda role: reviewer)
    from translator.translator_ai import TranslatorAI
    seen = []
    async def translate(self, items, **kwargs):
        seen.extend(item['text'] for item in items)
        return [{**item, 'translation': 'Thế giới tốt hơn'} for item in items]
    monkeypatch.setattr(TranslatorAI, 'translate_batch', translate)
    output, stats = asyncio.run(improve(data['chunks'], draft, AiConfig(), KnowledgeCompiler(tmp_path), 'vi', 'full', [], lambda *a: None))
    assert seen == ['World']
    assert stats['reviewed'] == 2 and stats['repaired'] == 1
    assert output[0]['items'][0] == draft[0]['items'][0]
    payload = json.loads(reviewer.generate.call_args.kwargs['user_prompt'])
    assert payload['items'][0]['draft'] == 'Xin chào'


def test_invalid_full_review_does_not_publish(tmp_path, monkeypatch):
    data, draft = seed(tmp_path)
    from translation import improvement
    reviewer = AsyncMock()
    reviewer.generate.return_value = '[{"i":99,"reason":"bad ID"}]'
    monkeypatch.setattr(improvement, 'create_provider_from_role', lambda role: reviewer)
    before = output_path(tmp_path, 'book').read_bytes()
    with pytest.raises(ValueError, match='review IDs'):
        asyncio.run(improve(data['chunks'], draft, AiConfig(), KnowledgeCompiler(tmp_path), 'vi', 'full', [], lambda *a: None))
    assert output_path(tmp_path, 'book').read_bytes() == before
    reviewer.close.assert_awaited_once()
