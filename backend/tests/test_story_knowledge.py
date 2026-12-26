"""Story pre-pass has no paid calls in tests and never rewrites translations."""
import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from director.ai_provider import AiConfig
from knowledge import story_bible as story


def fixture(root, count=3):
    (root / 'source').mkdir()
    data = {'content_type': 'novel', 'chunks': [{'chunk_index': ci, 'items': [{'text': f'Alice and Bob travel together in scene {ci}.'}]} for ci in range(count)]}
    (root / 'source/book_chunks.json').write_text(json.dumps(data), encoding='utf-8')
    return data


def claim(row, value='Alice addresses Bob politely.', start=None, end=None):
    return {'kind': 'address', 'subject': 'Alice', 'listener': 'Bob', 'value': value,
            'keywords': ['Alice', 'Bob'], 'evidence': [{'ref': row['ref'], 'quote': row['text']}],
            'from_chunk': start, 'to_chunk': end}


def test_exact_evidence_schema_and_conflict_scope():
    row = {'ref': 'c0:i0:s0', 'chunk': 0, 'text': 'Alice and Bob travel together.'}
    result = story.validate_claims(json.dumps({'claims': [claim(row)]}), [row], 3)
    assert result[0]['status'] == 'tentative'
    for change in [dict(claim(row), evidence=[{'ref': 'foreign', 'quote': row['text']}]),
                   dict(claim(row), evidence=[{'ref': row['ref'], 'quote': 'Invented sentence.'}]),
                   dict(claim(row), from_chunk=True, to_chunk=2)]:
        with pytest.raises(ValueError):
            story.validate_claims(json.dumps({'claims': [change]}), [row], 3)
    other = story.validate_claims(json.dumps({'claims': [claim(row, 'Different address', 1, 2)]}), [row], 3)
    assert all(c['status'] == 'conflicting' for c in story.reduce_claims(result + other))
    left = story.validate_claims(json.dumps({'claims': [claim(row, 'Earlier', 0, 0)]}), [row], 3)
    assert all(c['status'] == 'tentative' for c in story.reduce_claims(left + other))


def test_preview_no_ai_and_confirmed_context_is_file_target_source_scoped(tmp_path, monkeypatch):
    data = fixture(tmp_path)
    config = AiConfig()
    monkeypatch.setattr(story, 'create_provider_from_role', lambda *_: pytest.fail('Preview does not call AI'))
    info = story.preview(tmp_path, 'book', 'vi', config)
    assert info['estimated_input_tokens'] > 0 and info['output_token_budget'] > 0
    assert info['estimated_cost_upper_usd'] is None
    row = story.passages(data)[0]
    extracted = story.validate_claims(json.dumps({'claims': [claim(row)]}), [row], 3)
    path = tmp_path / 'sessions' / info['run_id'] / 'report.json'
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({'run_id': info['run_id'], 'file_id': 'book', 'target_lang': 'vi', 'source_hash': info['source_hash'],
                                'status': 'completed', 'claims': extracted, 'failures': [], 'processed_batches': [0]}), encoding='utf-8')
    selection = {'id': extracted[0]['id'], 'value': 'self=ta; address=ngài', 'from_chunk': 1, 'to_chunk': 2}
    before_source = (tmp_path / 'source/book_chunks.json').read_bytes()
    with pytest.raises(ValueError, match='explicit valid'):
        story.confirm(tmp_path, 'book', 'vi', info['run_id'], story.memory_snapshot(tmp_path), [{'id': extracted[0]['id']}])
    story.confirm(tmp_path, 'book', 'vi', info['run_id'], story.memory_snapshot(tmp_path), [selection])
    assert 'self=ta' in story.compiled_context(tmp_path, 'book', 'vi', 1, 1, 'Alice asks Bob')
    assert story.compiled_context(tmp_path, 'book', 'vi', 0, 0, 'Alice asks Bob') == ''
    assert story.compiled_context(tmp_path, 'book', 'en', 1, 1, 'Alice asks Bob') == ''
    assert story.compiled_context(tmp_path, 'book', 'vi', 1, 1, 'Alice is alone') == ''
    assert story.compiled_context(tmp_path, 'book', 'vi', None, None, 'Alice asks Bob') == ''
    assert story.compiled_context(tmp_path, 'book', 'vi', 1, 1, 'Malice asks Bobby') == ''
    assert (tmp_path / 'source/book_chunks.json').read_bytes() == before_source
    first = (tmp_path / 'knowledge/style/default.json').read_bytes()
    story.confirm(tmp_path, 'book', 'vi', info['run_id'], story.memory_snapshot(tmp_path), [selection])
    assert (tmp_path / 'knowledge/style/default.json').read_bytes() == first
    with pytest.raises(ValueError, match='implicit replacement'):
        story.confirm(tmp_path, 'book', 'vi', info['run_id'], story.memory_snapshot(tmp_path), [{**selection, 'value': 'changed policy'}])
    assert (tmp_path / 'knowledge/style/default.json').read_bytes() == first
    data['chunks'][0]['items'][0]['text'] = 'Source changed'
    (tmp_path / 'source/book_chunks.json').write_text(json.dumps(data), encoding='utf-8')
    assert story.compiled_context(tmp_path, 'book', 'vi', 1, 1, 'Alice asks Bob') == ''


def test_prepass_resume_cache_and_close_provider(tmp_path, monkeypatch):
    data = fixture(tmp_path, count=25)
    config = AiConfig()
    info = story.preview(tmp_path, 'book', 'vi', config)
    provider = AsyncMock()
    provider.generate.side_effect = ['{"claims": []}', asyncio.CancelledError()]
    monkeypatch.setattr(story, 'create_provider_from_role', lambda *_: provider)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(story.extract(tmp_path, 'book', 'vi', config, info['run_id'], lambda *a: None))
    saved = story.load_report(tmp_path, info['run_id'], 'book')
    assert saved['status'] == 'paused' and saved['processed_batches'] == [0]
    provider.close.assert_awaited_once()
    provider.generate.reset_mock()
    provider.generate.side_effect = None
    provider.generate.return_value = '{"claims": []}'
    result = asyncio.run(story.extract(tmp_path, 'book', 'vi', config, info['run_id'], lambda *a: None))
    assert result['status'] == 'completed' and provider.generate.await_count == 2
    provider.generate.reset_mock()
    asyncio.run(story.extract(tmp_path, 'book', 'vi', config, info['run_id'], lambda *a: None))
    provider.generate.assert_not_called()
    assert story.preview(tmp_path, 'book', 'vi', AiConfig(model='different'))['run_id'] != info['run_id']


def test_confirm_batch_all_validated_before_write_and_conflicts_blocked(tmp_path):
    data = fixture(tmp_path)
    info = story.preview(tmp_path, 'book', 'vi', AiConfig())
    row = story.passages(data)[0]
    claims = story.validate_claims(json.dumps({'claims': [claim(row, 'one'), claim(row, 'two')]}), [row], 3)
    path = tmp_path / 'sessions' / info['run_id'] / 'report.json'
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({'file_id': 'book', 'target_lang': 'vi', 'source_hash': info['source_hash'], 'status': 'completed', 'claims': claims}), encoding='utf-8')
    selections = [{'id': c['id'], 'value': c['value'], 'from_chunk': 0, 'to_chunk': 2} for c in claims]
    with pytest.raises(ValueError, match='Conflicting'):
        story.confirm(tmp_path, 'book', 'vi', info['run_id'], story.memory_snapshot(tmp_path), selections)
    assert not (tmp_path / 'knowledge/style/default.json').exists()
    selections[1]['id'] = 'foreign'
    with pytest.raises(ValueError, match='Invalid or duplicate'):
        story.confirm(tmp_path, 'book', 'vi', info['run_id'], story.memory_snapshot(tmp_path), selections)
    assert not (tmp_path / 'knowledge/style/default.json').exists()


def test_compiler_receives_only_confirmed_in_scope_claim(tmp_path):
    from knowledge.knowledge_compiler import KnowledgeCompiler
    data = fixture(tmp_path)
    digest = story.source_hash(tmp_path, 'book')[0]
    from memory.style import StyleManager
    StyleManager(tmp_path).update_style({'story_claims': [{'id': 'c1', 'kind': 'address', 'subject': 'Alice', 'listener': 'Bob', 'value': 'Alice uses tôi',
                                                       'keywords': ['Alice', 'Bob'], 'status': 'confirmed', 'file_id': 'book', 'target_lang': 'vi',
                                                       'source_hash': digest, 'from_chunk': 1, 'to_chunk': 2}]})
    compiler = KnowledgeCompiler(tmp_path, include_global_learning=False)
    context, _, _ = compiler.build_for_prompt('Alice greets Bob', file_id='book', current_chunk=1)
    assert 'Alice uses tôi' in context
    context, _, _ = compiler.build_for_prompt('Alice greets Bob', file_id='book', current_chunk=0)
    assert 'Alice uses tôi' not in context


def test_failed_only_preview_estimate_and_retry_are_bound(tmp_path, monkeypatch):
    fixture(tmp_path, count=25)
    config = AiConfig()
    provider = AsyncMock()
    provider.generate.return_value = 'invalid json'
    monkeypatch.setattr(story, 'create_provider_from_role', lambda *_: provider)
    info = story.preview(tmp_path, 'book', 'vi', config)
    asyncio.run(story.extract(tmp_path, 'book', 'vi', config, info['run_id'], lambda *a: None))
    assert provider.generate.await_count == 6
    cached = story.preview(tmp_path, 'book', 'vi', config)
    retry = story.preview(tmp_path, 'book', 'vi', config, retry_failed=True)
    assert cached['estimated_input_tokens'] == cached['output_token_budget'] == 0
    assert retry['estimated_input_tokens'] > 0 and retry['estimated_requests'] == 6
    assert retry['preview_token'] != cached['preview_token']
    provider.generate.reset_mock()
    provider.generate.return_value = '{"claims": []}'
    result = asyncio.run(story.extract(tmp_path, 'book', 'vi', config, info['run_id'], lambda *a: None, retry_failed=True))
    assert not result['failures'] and provider.generate.await_count == 3


def test_context_skips_malformed_and_conflicting_disk_policy(tmp_path):
    from memory.style import StyleManager
    fixture(tmp_path)
    digest = story.source_hash(tmp_path, 'book')[0]
    base = {'id': 'a', 'kind': 'address', 'subject': 'Alice', 'listener': 'Bob', 'value': 'first',
            'keywords': ['Alice'], 'status': 'confirmed', 'file_id': 'book', 'target_lang': 'vi',
            'source_hash': digest, 'from_chunk': 0, 'to_chunk': 2}
    StyleManager(tmp_path).update_style({'story_claims': [None, {}, {**base, 'to_chunk': None}, base, {**base, 'id': 'b', 'value': 'second'}]})
    assert story.compiled_context(tmp_path, 'book', 'vi', 1, 1, 'Alice and Bob') == ''


def test_rejection_and_memory_cas_never_rewrite_source(tmp_path):
    data = fixture(tmp_path)
    info = story.preview(tmp_path, 'book', 'vi', AiConfig())
    rows = story.passages(data)
    claims = story.validate_claims(json.dumps({'claims': [claim(rows[0])]}), [rows[0]], 3)
    path = tmp_path / 'sessions' / info['run_id'] / 'report.json'
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({'file_id': 'book', 'target_lang': 'vi', 'source_hash': info['source_hash'], 'status': 'completed', 'claims': claims}), encoding='utf-8')
    with pytest.raises(ValueError, match='memory changed'):
        story.confirm(tmp_path, 'book', 'vi', info['run_id'], 'stale', [{'id': claims[0]['id'], 'action': 'reject'}])
    result = story.confirm(tmp_path, 'book', 'vi', info['run_id'], story.memory_snapshot(tmp_path), [{'id': claims[0]['id'], 'action': 'reject'}])
    assert result['rejected'] == 1 and result['confirmed'] == 0
    assert story.load_report(tmp_path, info['run_id'], 'book')['claims'][0]['status'] == 'rejected'
    assert not (tmp_path / 'knowledge/style/default.json').exists()
    assert story.source_hash(tmp_path, 'book')[0] == info['source_hash']


def test_reduce_merges_identical_claim_evidence_without_alias_guessing():
    rows = [{'ref': f'c{i}:i0:s0', 'chunk': i, 'text': 'Alice and Bob travel together.'} for i in range(2)]
    claims = [story.validate_claims(json.dumps({'claims': [claim(row)]}), [row], 3)[0] for row in rows]
    result = story.reduce_claims(claims)
    assert len(result) == 1 and len(result[0]['evidence']) == 2
    assert result[0]['id'] == claims[0]['id']


def test_api_start_lock_pause_cache_and_usage_scope(tmp_path, monkeypatch):
    from contextlib import asynccontextmanager, contextmanager
    from fastapi import HTTPException
    from api import story as api
    from api import translation
    from usage.meter import UsageMeter
    from usage import runtime
    fixture(tmp_path)
    config = AiConfig()
    monkeypatch.setattr(api, '_context', AsyncMock(return_value=(tmp_path, 'vi', config)))
    monkeypatch.setattr(api, '_tasks', {})
    monkeypatch.setattr(translation, '_task_status', {})
    calls = []

    @contextmanager
    def usage(*args):
        calls.append(('usage', args))
        yield

    @asynccontextmanager
    async def timing(*args):
        calls.append(('timing', args))
        yield

    monkeypatch.setattr(UsageMeter, 'scope', usage)
    monkeypatch.setattr(runtime, 'processing_scope', timing)

    async def check():
        started = asyncio.Event()

        async def blocked(*args):
            started.set()
            await asyncio.Event().wait()

        monkeypatch.setattr(story, 'extract', blocked)
        info = await api.story_preview('p', 'book')
        with pytest.raises(HTTPException) as error:
            await api.story_start('p', 'book', api.StoryStart(preview_token='stale', confirmed=True))
        assert error.value.status_code == 409
        result = await api.story_start('p', 'book', api.StoryStart(preview_token=info['preview_token'], confirmed=True))
        await started.wait()
        with pytest.raises(HTTPException) as error:
            await api.story_start('p', 'book', api.StoryStart(preview_token=info['preview_token'], confirmed=True))
        assert error.value.status_code == 409
        await api.story_pause('p', 'book')
        assert translation._task_status[result['task_id']]['status'] == 'paused'
        assert not api._tasks
        path = tmp_path / 'sessions' / info['run_id'] / 'report.json'
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({'file_id': 'book', 'status': 'completed', 'processed_batches': [0], 'claims': [], 'failures': []}), encoding='utf-8')
        info = await api.story_preview('p', 'book')
        cached = await api.story_start('p', 'book', api.StoryStart(preview_token=info['preview_token'], confirmed=True))
        assert cached['cached'] and not api._tasks

    asyncio.run(check())
    assert calls == [('usage', ('p', 'book', 'director')), ('timing', ('p', 'book', 'story_analysis'))]


def test_api_immediate_pause_releases_lock(tmp_path, monkeypatch):
    from api import story as api
    from api import translation
    fixture(tmp_path)
    monkeypatch.setattr(api, '_context', AsyncMock(return_value=(tmp_path, 'vi', AiConfig())))
    monkeypatch.setattr(api, '_tasks', {})
    monkeypatch.setattr(translation, '_task_status', {})
    monkeypatch.setattr(story, 'extract', AsyncMock())

    async def check():
        info = await api.story_preview('p', 'book')
        result = await api.story_start('p', 'book', api.StoryStart(preview_token=info['preview_token'], confirmed=True))
        await api.story_pause('p', 'book')
        assert not api._tasks
        assert translation._task_status[result['task_id']]['status'] == 'paused'
        story.extract.assert_not_awaited()

    asyncio.run(check())


def test_style_payload_includes_only_in_scope_confirmed_policy(tmp_path, monkeypatch):
    from memory.style import StyleManager
    from knowledge.knowledge_compiler import KnowledgeCompiler
    from translation import style_review
    data = fixture(tmp_path)
    for chunk in data['chunks']:
        chunk['items'][0]['text'] = '"Alice asks Bob to wait."'
    (tmp_path / 'source/book_chunks.json').write_text(json.dumps(data), encoding='utf-8')
    draft = [{**chunk, 'translated': True, 'items': [{**chunk['items'][0], 'translation': '"Alice bảo Bob đợi."'}]} for chunk in data['chunks']]
    (tmp_path / 'translated').mkdir()
    (tmp_path / 'translated/book_translated.json').write_text(json.dumps(draft), encoding='utf-8')
    StyleManager(tmp_path).update_style({'story_claims': [{'id': 'c1', 'kind': 'address', 'subject': 'Alice', 'listener': 'Bob', 'value': 'SCOPED POLICY',
        'keywords': ['Alice', 'Bob'], 'status': 'confirmed', 'file_id': 'book', 'target_lang': 'vi',
        'source_hash': story.source_hash(tmp_path, 'book')[0], 'from_chunk': 1, 'to_chunk': 1}]})
    info = style_review.preview(tmp_path, 'book', data, draft, 'vi', [])
    provider = AsyncMock()
    provider.generate.return_value = '{"changes": []}'
    monkeypatch.setattr(style_review, 'create_provider_from_role', lambda *_: provider)
    workspace = tmp_path / 'sessions/action_story/workspace'
    workspace.mkdir(parents=True)
    asyncio.run(style_review.prepare(tmp_path, 'book', data, draft, AiConfig(), KnowledgeCompiler(tmp_path, include_global_learning=False), 'vi', [], lambda *a: None, workspace, info['knowledge_snapshot']))
    items = json.loads(provider.generate.call_args.kwargs['user_prompt'])['items']
    assert [bool(item['confirmed_scene']) for item in items] == [False, True, False]
    assert 'SCOPED POLICY' in items[1]['confirmed_scene']
