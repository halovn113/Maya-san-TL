"""Offline selective style tests: candidates are not automatic edits."""
import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from director.ai_provider import AiConfig
from knowledge.knowledge_compiler import KnowledgeCompiler
from orchestration.translation_revision import output_path, revisions
from translation import style_review as style
from translation.docx_findings import apply_report
from translator.translator_ai import TranslatorAI, _build_system_prompt, _lang_name
from translator.text_guards import minimal_route, translation_error


def fixture(root):
    texts = ['"Wait," she said.', 'He looked at the door.', 'Rain fell all evening.', 'The door was opened by him.']
    translations = ['"Chờ đã," cô nói.', 'Anh ấy nhìn cửa.', 'Mưa rơi suốt buổi tối.', 'Cánh cửa đã được mở bởi anh ấy.']
    chunks = [{'chunk_index': i, 'context': {'chapter': f'chapter_{i+1:03d}'}, 'items': [{'text': text}]} for i, text in enumerate(texts)]
    draft = [{**chunk, 'translated': True, 'items': [{**chunk['items'][0], 'translation': target}]} for chunk, target in zip(chunks, translations)]
    data = {'chunks': chunks, 'content_type': 'novel'}
    (root / 'source').mkdir()
    (root / 'source/book_chunks.json').write_text(json.dumps(data), encoding='utf-8')
    output_path(root, 'book').parent.mkdir()
    output_path(root, 'book').write_text(json.dumps(draft), encoding='utf-8')
    return data, draft


@pytest.mark.parametrize('source,draft,reason', [
    ('Hello, Master-sama.', 'Xin chào, Master -sama.', 'honorific_spacing'),
    ('The injuries were fatal.', 'Những vết trí mạng.', 'spelling_suspect'),
    ('Dragon Aura was needed.', 'Cần nhiều Long Aura.', 'mixed_terminology'),
    ('They bore gills and fins.', 'Họ mang mang và vây.', 'repeated_phrase'),
    ('I remembered.', 'Ta nhớ, nhưng tôi đã quên.', 'narrator_suspect'),
])
def test_lint_candidates_are_suspicions_only(source, draft, reason):
    unit = {'source': source, 'draft': draft, 'target_lang': 'vi'}
    assert reason in style.candidate_reasons(unit)
    assert unit['draft'] == draft


@pytest.mark.parametrize('draft', ['Chúng ta đợi, tôi về.', 'Anh ta và tôi tới.', 'Người ta bảo tôi đợi.', '“Ta đợi”, tôi kể.', 'Master\n-sama', 'Master\t-sama'])
def test_lint_does_not_confuse_third_person_quotes_or_controls(draft):
    reasons = style.candidate_reasons({'source': 'They spoke.', 'draft': draft, 'target_lang': 'vi'})
    assert 'narrator_suspect' not in reasons
    assert 'honorific_spacing' not in reasons


def test_style_frozen_numeric_words_do_not_relax_other_review():
    from translation.retrospective import validate_revision
    unit = {'paragraph_id': 'p', 'kind': 'item', 'source': 'It was the first time he spoke.', 'draft': 'Đây là lần đầu tiên anh ấy nói.', 'target_lang': 'vi'}
    assert style.validate(unit, {'revision': 'Đó là lần đầu tiên anh ấy lên tiếng.', 'reason': 'Natural wording'}, {})
    with pytest.raises(ValueError):
        style.validate(unit, {'revision': 'Đó là lần thứ hai anh ấy lên tiếng.', 'reason': 'bad'}, {})
    unit.update(source='I belong to a long-lived race. Sleeping once every few years is enough.', draft='Ta sống rất lâu. Vài năm ngủ một lần là đủ.')
    revision = 'Ta sống rất lâu. Vài năm chỉ cần ngủ một lần.'
    assert style.validate(unit, {'revision': revision, 'reason': 'Natural wording'}, {})
    with pytest.raises(ValueError):
        validate_revision(unit, {'paragraph_id': 'p', 'proposed': revision, 'reason': 'strict review'})
    with pytest.raises(ValueError):
        style.validate(unit, {'revision': revision.replace('một', 'hai'), 'reason': 'bad'}, {})
    assert not style.numeric_wording_unchanged('4 players P1', '4 người P1', '5 người P1')
    assert not style.numeric_wording_unchanged('-4 players', '-4 người', '4 người')


def test_applied_report_retry_uses_current_draft_only_failed_ids(tmp_path, monkeypatch):
    data, draft = fixture(tmp_path)
    info = style.preview(tmp_path, 'book', data, draft, 'vi', [])
    provider = AsyncMock()
    provider.generate.return_value = json.dumps({'changes': [{'i': 0, 'revision': '\"Đợi đã,\" cô nói.', 'reason': 'natural'}, {'i': 2, 'revision': '9', 'reason': 'bad'}]})
    monkeypatch.setattr(style, 'create_provider_from_role', lambda *_: provider)
    workspace = tmp_path / 'sessions/action_old_failed/workspace'
    workspace.mkdir(parents=True)
    report = asyncio.run(style.prepare(tmp_path, 'book', data, draft, AiConfig(), KnowledgeCompiler(tmp_path), 'vi', [], lambda *a: None, workspace, info['knowledge_snapshot']))
    assert report['failed_paragraphs'][0]['failure_code'] == 'numeric'
    assert report['failed_paragraphs'][0]['rejected_candidate']['revision'] == '9'
    apply_report(tmp_path, 'book', workspace.parent.name, ['f0'])
    old_report = (workspace.parent / 'findings.json').read_bytes()
    current = json.loads(output_path(tmp_path, 'book').read_text(encoding='utf-8'))
    preview = style.preview(tmp_path, 'book', data, current, 'vi', [], prior_run=workspace.parent.name)
    assert preview['selected'] == 1
    provider.generate.reset_mock()
    provider.generate.return_value = '{"changes": []}'
    new_workspace = tmp_path / 'sessions/action_new_failed/workspace'
    new_workspace.mkdir(parents=True)
    result = asyncio.run(style.prepare(tmp_path, 'book', data, current, AiConfig(), KnowledgeCompiler(tmp_path), 'vi', [], lambda *a: None, new_workspace, preview['knowledge_snapshot'], prior_run=workspace.parent.name))
    assert result['reviewed'] == 1 and result['unchanged'] == 1
    provider.generate.assert_awaited_once()
    assert (workspace.parent / 'findings.json').read_bytes() == old_report
    assert 'door was opened' in provider.generate.call_args.kwargs['user_prompt']


def test_failed_retry_accepts_metadata_change_but_verifies_passage_and_document(tmp_path):
    from orchestration.translation_revision import file_hash
    data, draft = fixture(tmp_path)
    report = {'file_id': 'book', 'kind': 'style_polish', 'target_lang': 'vi',
              'source_hash': file_hash(tmp_path / 'source/book_chunks.json'), 'document_hash': '',
              'failed_paragraphs': [{'paragraph_id': 'chunk:3:item:0', 'source': data['chunks'][3]['items'][0]['text']}]}
    path = tmp_path / 'sessions/action_metadata/findings.json'
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(report), encoding='utf-8')
    data['chunks'][0]['context']['note'] = 'Updated metadata'
    (tmp_path / 'source/book_chunks.json').write_text(json.dumps(data, indent=2), encoding='utf-8')
    assert file_hash(tmp_path / 'source/book_chunks.json') != report['source_hash']
    info = style.preview(tmp_path, 'book', data, draft, 'vi', [], prior_run='action_metadata')
    assert info['selected'] == 1
    data['source_document'] = {'sha256': 'different-original'}
    with pytest.raises(ValueError, match='Original document differs'):
        style.preview(tmp_path, 'book', data, draft, 'vi', [], prior_run='action_metadata')
    data.pop('source_document')
    report['failed_paragraphs'][0]['source'] = 'Old incompatible passage'
    path.write_text(json.dumps(report), encoding='utf-8')
    with pytest.raises(ValueError, match='passage changed or moved'):
        style.preview(tmp_path, 'book', data, draft, 'vi', [], prior_run='action_metadata')
    report['failed_paragraphs'][0].pop('source')
    path.write_text(json.dumps(report), encoding='utf-8')
    with pytest.raises(ValueError, match='passage changed or moved'):
        style.preview(tmp_path, 'book', data, draft, 'vi', [], prior_run='action_metadata')


def test_novel_prompt_and_routes_are_scoped():
    prompt = _build_system_prompt(_lang_name('vi'), source_lang='en', content_type='novel', genre='western')
    assert 'Faithful syntax examples' in prompt
    assert 'Compensate by adding imagery' not in prompt
    assert 'Vietnamese intensify' not in prompt
    assert 'Faithful syntax examples' not in _build_system_prompt('vi', content_type='subtitle')
    assert 'Faithful syntax examples' not in _build_system_prompt('Japanese', content_type='novel')
    assert not minimal_route('Wait!', 'body', 'novel')
    assert minimal_route('Label', 'table_cell', 'novel')
    assert minimal_route('Title', 'heading', 'novel')
    assert minimal_route('Metadata', 'metadata', 'novel')
    assert translation_error('4 players', '5 người', 'body')


def test_short_novel_stays_with_adjacent_prose_and_context():
    translator = TranslatorAI(AiConfig())
    translator._provider = AsyncMock()
    translator._provider.generate.return_value = json.dumps([{'i': 0, 'translation': '"Chờ đã!"'}, {'i': 1, 'translation': 'Cô nhìn cánh cửa. ' * 8}])
    items = [{'text': '"Wait!"'}, {'text': 'She looked at the doorway. ' * 8}]
    result = asyncio.run(translator.translate_batch(items, content_type='novel', context='SCENE', characters='CHARACTER'))
    translator._provider.generate.assert_awaited_once()
    payload = translator._provider.generate.call_args.kwargs['user_prompt']
    assert 'SCENE' in payload and 'CHARACTER' in payload
    assert len(result) == 2


@pytest.mark.parametrize('changes', [[{'i': True}], [{'i': 0}, {'i': 0}], [{'i': 6}], [{'i': '0'}]])
def test_protocol_rejects_unknown_duplicate_and_bool_ids(changes):
    with pytest.raises(ValueError):
        style.parse_changes(json.dumps({'changes': changes}), 2)


def test_selection_is_not_transitive_and_includes_narration(tmp_path):
    data, draft = fixture(tmp_path)
    info = style.preview(tmp_path, 'book', data, draft, 'vi', [])
    assert info['selected'] == 3
    assert info['reasons'] == {'dialogue': 1, 'dialogue_neighbor': 1, 'translationese': 1}
    assert style.preview(tmp_path, 'book', data, draft, 'vi', [3])['selected'] == 0


def test_changed_only_and_bad_item_isolation_apply_subset(tmp_path, monkeypatch):
    data, draft = fixture(tmp_path)
    info = style.preview(tmp_path, 'book', data, draft, 'vi', [])
    provider = AsyncMock()
    provider.generate.return_value = json.dumps({'changes': [
        {'i': 0, 'revision': '"Đợi đã," cô nói.', 'reason': 'Natural dialogue'},
        {'i': 2, 'revision': 'Có 9 cánh cửa.', 'reason': 'Bad quantity'},
    ]})
    monkeypatch.setattr(style, 'create_provider_from_role', lambda *_: provider)
    workspace = tmp_path / 'sessions/action_style/workspace'
    workspace.mkdir(parents=True)
    before = output_path(tmp_path, 'book').read_bytes()
    report = asyncio.run(style.prepare(tmp_path, 'book', data, draft, AiConfig(), KnowledgeCompiler(tmp_path), 'vi', [], lambda *a: None, workspace, info['knowledge_snapshot']))
    assert report['reviewed'] == 3 and report['unchanged'] == 1
    assert len(report['findings']) == 1 and len(report['failed_paragraphs']) == 1
    provider.generate.assert_awaited_once()
    payload = json.loads(provider.generate.call_args.kwargs['user_prompt'])
    assert payload['items'][0]['context_after']
    assert output_path(tmp_path, 'book').read_bytes() == before
    apply_report(tmp_path, 'book', 'action_style', ['f0'])
    result = json.loads(output_path(tmp_path, 'book').read_text(encoding='utf-8'))
    assert result[0]['items'][0]['translation'] == '"Đợi đã," cô nói.'
    assert result[1:] == draft[1:]
    assert len(revisions(tmp_path, 'book')) == 1


def test_no_changes_and_zero_candidates_make_no_unnecessary_calls(tmp_path, monkeypatch):
    data, draft = fixture(tmp_path)
    info = style.preview(tmp_path, 'book', data, draft, 'vi', [])
    provider = AsyncMock()
    provider.generate.return_value = '{"changes": []}'
    monkeypatch.setattr(style, 'create_provider_from_role', lambda *_: provider)
    workspace = tmp_path / 'sessions/action_unchanged/workspace'
    workspace.mkdir(parents=True)
    report = asyncio.run(style.prepare(tmp_path, 'book', data, draft, AiConfig(), KnowledgeCompiler(tmp_path), 'vi', [], lambda *a: None, workspace, info['knowledge_snapshot']))
    assert report['unchanged'] == 3 and report['status'] == 'completed'
    provider.generate.reset_mock()
    report = asyncio.run(style.prepare(tmp_path, 'book', data, draft, AiConfig(), KnowledgeCompiler(tmp_path), 'vi', [3], lambda *a: None, workspace, info['knowledge_snapshot']))
    assert report['reviewed'] == 0
    provider.generate.assert_not_called()


def test_bad_envelope_retries_once_and_reports_failure(tmp_path, monkeypatch):
    data, draft = fixture(tmp_path)
    info = style.preview(tmp_path, 'book', data, draft, 'vi', [])
    provider = AsyncMock()
    provider.generate.return_value = '{"changes":[{"i":0},{"i":0}]}'
    monkeypatch.setattr(style, 'create_provider_from_role', lambda *_: provider)
    workspace = tmp_path / 'sessions/action_protocol/workspace'
    workspace.mkdir(parents=True)
    report = asyncio.run(style.prepare(tmp_path, 'book', data, draft, AiConfig(), KnowledgeCompiler(tmp_path), 'vi', [], lambda *a: None, workspace, info['knowledge_snapshot']))
    assert provider.generate.await_count == 2
    assert report['unchanged'] == 0 and len(report['failed_paragraphs']) == 3
    assert report['status'] == 'awaiting_approval'


def test_stale_scope_and_cancel_never_publish(tmp_path, monkeypatch):
    data, draft = fixture(tmp_path)
    info = style.preview(tmp_path, 'book', data, draft, 'vi', [])
    provider = AsyncMock()
    provider.generate.side_effect = asyncio.CancelledError()
    monkeypatch.setattr(style, 'create_provider_from_role', lambda *_: provider)
    workspace = tmp_path / 'sessions/action_cancel_style/workspace'
    workspace.mkdir(parents=True)
    before = output_path(tmp_path, 'book').read_bytes()
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(style.prepare(tmp_path, 'book', data, draft, AiConfig(), KnowledgeCompiler(tmp_path), 'vi', [], lambda *a: None, workspace, info['knowledge_snapshot']))
    assert output_path(tmp_path, 'book').read_bytes() == before
    checkpoint = json.loads((workspace.parent / 'findings.json').read_text(encoding='utf-8'))
    assert checkpoint['status'] == 'paused' and checkpoint['processed_ids'] == []
    provider.close.assert_awaited_once()
    path = tmp_path / 'knowledge/wiki/character/entries.json'
    path.parent.mkdir(parents=True)
    path.write_text('{}', encoding='utf-8')
    with pytest.raises(ValueError, match='changed'):
        style.preview(tmp_path, 'book', data, draft, 'vi', [], info['knowledge_snapshot'])


def test_existing_bad_term_does_not_hide_new_locked_violation():
    unit = {'paragraph_id': 'p', 'kind': 'item', 'source': 'Alice and Bob said hello.', 'draft': 'Alice và Bốp chào.', 'target_lang': 'vi'}
    terms = {'alice': {'source': 'Alice', 'target': 'Alice'}, 'bob': {'source': 'Bob', 'target': 'Bob'}}
    with pytest.raises(ValueError, match='locked terminology'):
        style.validate(unit, {'revision': 'A-li-xơ và Bốp chào.', 'reason': 'test'}, terms)


def test_preview_and_staged_action_use_style_branch(tmp_path, monkeypatch):
    from api import translation
    from api.models import TranslationStartRequest
    from orchestration import project_manager
    from orchestration.translation_revision import file_hash
    from translation.file_actions import run_action
    data, draft = fixture(tmp_path)
    project = {'id': 'style-test', 'root_path': str(tmp_path), 'target_lang': 'vi'}
    manager = AsyncMock()
    manager.get_project.return_value = project
    monkeypatch.setattr(project_manager, 'get_project_manager', AsyncMock(return_value=manager))
    request = TranslationStartRequest(project_id='style-test', file_id='book', action='improve', review_scope='style')
    info = asyncio.run(translation.preview_review_selection('style-test', 'book', request))
    assert info['selected'] == 3 and info['knowledge_snapshot']
    provider = AsyncMock()
    provider.generate.return_value = '{"changes":[{"i":0,"revision":"\\\"Đợi đã,\\\" cô nói.","reason":"Natural dialogue"}]}'
    monkeypatch.setattr(style, 'create_provider_from_role', lambda *_: provider)
    request.knowledge_snapshot = info['knowledge_snapshot']
    request.expected_output_hash = file_hash(output_path(tmp_path, 'book'))
    workspace = tmp_path / 'sessions/action_style_api/workspace'
    workspace.mkdir(parents=True)
    before = output_path(tmp_path, 'book').read_bytes()
    result = asyncio.run(run_action(project, request, data, AiConfig(), lambda *a: None, workspace))
    assert result['status'] == 'awaiting_approval' and result['published'] is False
    assert output_path(tmp_path, 'book').read_bytes() == before
    path = output_path(tmp_path, 'book')
    path.write_bytes(before + b' ')
    with pytest.raises(ValueError, match='changed'):
        apply_report(tmp_path, 'book', 'action_style_api', ['f0'])


def test_whole_novel_over_500_batches_and_resumes_saved_work(tmp_path, monkeypatch):
    from translation.file_actions import preflight
    data, draft = fixture(tmp_path)
    # 510 candidates all dialogue; one chunk avoids artificial chapter requirements.
    source_items = [{'text': '\"Wait,\" she said.'} for _ in range(510)]
    data['chunks'] = [{'chunk_index': 0, 'items': source_items}]
    draft = [{'chunk_index': 0, 'translated': True, 'items': [{**item, 'translation': '\"Chờ đã,\" cô nói.'} for item in source_items]}]
    (tmp_path / 'source/book_chunks.json').write_text(json.dumps(data), encoding='utf-8')
    output_path(tmp_path, 'book').write_text(json.dumps(draft), encoding='utf-8')
    info = style.preview(tmp_path, 'book', data, draft, 'vi', [])
    assert info['selected'] == 510 and info['batch_count'] >= 85
    provider = AsyncMock()
    provider.generate.side_effect = ['{\"changes\": []}', asyncio.CancelledError()]
    monkeypatch.setattr(style, 'create_provider_from_role', lambda *_: provider)
    workspace = tmp_path / 'sessions/action_big/workspace'
    workspace.mkdir(parents=True)
    before = output_path(tmp_path, 'book').read_bytes()
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(style.prepare(tmp_path, 'book', data, draft, AiConfig(), KnowledgeCompiler(tmp_path), 'vi', [], lambda *a: None, workspace, info['knowledge_snapshot']))
    checkpoint = json.loads((workspace.parent / 'findings.json').read_text(encoding='utf-8'))
    done = checkpoint['reviewed']
    assert 0 < done <= 6 and checkpoint['unchanged'] == done
    assert preflight(tmp_path, 'book', data)['resumable_style']['run_id'] == 'action_big'
    provider.generate.reset_mock()
    provider.generate.side_effect = None
    provider.generate.return_value = '{\"changes\": []}'
    result = asyncio.run(style.prepare(tmp_path, 'book', data, draft, AiConfig(), KnowledgeCompiler(tmp_path), 'vi', [], lambda *a: None, workspace, info['knowledge_snapshot'], resume=True))
    assert result['reviewed'] == 510 and result['unchanged'] == 510
    first = json.loads(provider.generate.call_args_list[0].kwargs['user_prompt'])
    assert len(first['items']) <= 6
    assert provider.generate.await_count == sum(1 for _ in style.batches(style.select(tmp_path, 'book', data, draft, 'vi', [])[1][done:]))
    assert output_path(tmp_path, 'book').read_bytes() == before


def test_retry_only_failed_preserves_proposals_and_rejects_changed_model(tmp_path, monkeypatch):
    data, draft = fixture(tmp_path)
    info = style.preview(tmp_path, 'book', data, draft, 'vi', [])
    provider = AsyncMock()
    provider.generate.return_value = json.dumps({'changes': [{'i': 0, 'revision': '\"Đợi đã,\" cô nói.', 'reason': 'natural'}, {'i': 2, 'revision': '9', 'reason': 'bad'}]})
    monkeypatch.setattr(style, 'create_provider_from_role', lambda *_: provider)
    workspace = tmp_path / 'sessions/action_retry_style/workspace'
    workspace.mkdir(parents=True)
    asyncio.run(style.prepare(tmp_path, 'book', data, draft, AiConfig(), KnowledgeCompiler(tmp_path), 'vi', [], lambda *a: None, workspace, info['knowledge_snapshot']))
    with pytest.raises(ValueError, match='settings'):
        style.resume_report(tmp_path, 'book', 'action_retry_style', AiConfig(model='changed'), 'vi')
    provider.generate.reset_mock()
    provider.generate.return_value = '{\"changes\": []}'
    result = asyncio.run(style.prepare(tmp_path, 'book', data, draft, AiConfig(), KnowledgeCompiler(tmp_path), 'vi', [], lambda *a: None, workspace, info['knowledge_snapshot'], resume=True, retry_failed=True))
    assert len(result['findings']) == 1 and result['findings'][0]['id'] == 'f0'
    assert result['failed_paragraphs'] == [] and result['unchanged'] == 2
    payload = json.loads(provider.generate.call_args.kwargs['user_prompt'])
    assert len(payload['items']) == 1 and 'door was opened' in payload['items'][0]['source']


def test_fixed_provider_rejection_pauses_before_next_batch(tmp_path, monkeypatch):
    import httpx
    data, draft = fixture(tmp_path)
    info = style.preview(tmp_path, 'book', data, draft, 'vi', [])
    request = httpx.Request('POST', 'https://example.invalid')
    provider = AsyncMock()
    provider.generate.side_effect = httpx.HTTPStatusError('private-detail', request=request, response=httpx.Response(422, request=request))
    monkeypatch.setattr(style, 'create_provider_from_role', lambda *_: provider)
    workspace = tmp_path / 'sessions/action_http_style/workspace'
    workspace.mkdir(parents=True)
    with pytest.raises(RuntimeError, match='HTTP 422'):
        asyncio.run(style.prepare(tmp_path, 'book', data, draft, AiConfig(), KnowledgeCompiler(tmp_path), 'vi', [], lambda *a: None, workspace, info['knowledge_snapshot']))
    provider.generate.assert_awaited_once()
    report = json.loads((workspace.parent / 'findings.json').read_text(encoding='utf-8'))
    assert report['status'] == 'paused' and report['reviewed'] == 0
    assert 'private-detail' not in json.dumps(report)


def test_resume_action_reuses_workspace_and_checkpoint(tmp_path, monkeypatch):
    from api import translation
    from api.models import TranslationStartRequest
    from orchestration import project_manager
    from orchestration.translation_revision import file_hash
    from translation.file_actions import run_action, preflight
    data, draft = fixture(tmp_path)
    project = {'id': 'resume-style-test', 'root_path': str(tmp_path), 'target_lang': 'vi'}
    request = TranslationStartRequest(project_id=project['id'], file_id='book', action='improve', review_scope='style',
                                      expected_output_hash=file_hash(output_path(tmp_path, 'book')))
    info = style.preview(tmp_path, 'book', data, draft, 'vi', [])
    request.knowledge_snapshot = info['knowledge_snapshot']
    provider = AsyncMock()
    provider.generate.side_effect = asyncio.CancelledError()
    monkeypatch.setattr(style, 'create_provider_from_role', lambda *_: provider)
    workspace = tmp_path / 'sessions/action_resume_api/workspace'
    workspace.mkdir(parents=True)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(run_action(project, request, data, AiConfig(), lambda *a: None, workspace))
    saved = preflight(tmp_path, 'book', data)['resumable_style']
    assert saved['run_id'] == 'action_resume_api'
    metadata = json.loads((workspace.parent / 'action.json').read_text(encoding='utf-8'))
    assert metadata['status'] == 'paused'
    manager = AsyncMock()
    manager.get_project.return_value = project
    monkeypatch.setattr(project_manager, 'get_project_manager', AsyncMock(return_value=manager))
    monkeypatch.setattr(translation, '_load_ai_config', lambda *_: AiConfig())
    monkeypatch.setattr(translation, '_apply_tier_to_ai_config', lambda *a: None)
    provider.generate.side_effect = None
    provider.generate.return_value = '{"changes": []}'
    request.prior_review_run_id = saved['run_id']

    async def check():
        task = await translation.start_translation(project['id'], request)
        await translation._action_tasks[project['id']]
        assert translation._task_status[task['task_id']]['status'] == 'completed'
        assert translation._task_status[task['task_id']]['result']['review_run_id'] == saved['run_id']
        translation._task_status.pop(task['task_id'])

    asyncio.run(check())
    assert preflight(tmp_path, 'book', data)['resumable_style'] is None
    assert len(list((tmp_path / 'sessions').glob('action_*'))) == 1


@pytest.mark.parametrize('legacy', [True, False])
def test_docx_style_roundtrip(tmp_path, monkeypatch, legacy):
    import io
    from docx import Document
    from parser.source_document import read_document, patch_document
    source = tmp_path / 'source'
    source.mkdir()
    path = source / 'book.docx'
    document = Document()
    paragraph = document.add_paragraph()
    paragraph.add_run('"Wait," ').bold = True
    paragraph.add_run('she said.')
    document.save(path)
    manifest, items = read_document(path, legacy=legacy)
    draft_texts = ['"Chờ đã,"', 'cô nói.'] if legacy else ['⟪R0⟫"Chờ đã," ⟪/R0⟫⟪R1⟫cô nói.⟪/R1⟫']
    chunks = [{'chunk_index': 0, 'items': items}]
    data = {'content_type': 'novel', 'chunks': chunks, 'source_document': manifest}
    draft = [{'chunk_index': 0, 'translated': True, 'items': [{**item, 'translation': text} for item, text in zip(items, draft_texts)]}]
    (source / 'book_chunks.json').write_text(json.dumps(data), encoding='utf-8')
    output_path(tmp_path, 'book').parent.mkdir()
    output_path(tmp_path, 'book').write_text(json.dumps(draft), encoding='utf-8')
    _, selected, _ = style.select(tmp_path, 'book', data, draft, 'vi', [])
    unit = selected[0]
    new_text = '"Đợi đã,"' + ('' if legacy else ' ')
    provider = AsyncMock()
    provider.generate.return_value = json.dumps({'changes': [{'i': 0, 'reason': 'Natural wording', 'patches': [{'run_ref': unit['slots'][0]['run_ref'], 'text': new_text}]}]})
    monkeypatch.setattr(style, 'create_provider_from_role', lambda *_: provider)
    workspace = tmp_path / 'sessions/action_docx_style/workspace'
    workspace.mkdir(parents=True)
    info = style.preview(tmp_path, 'book', data, draft, 'vi', [])
    report = asyncio.run(style.prepare(tmp_path, 'book', data, draft, AiConfig(), KnowledgeCompiler(tmp_path), 'vi', [], lambda *a: None, workspace, info['knowledge_snapshot']))
    assert len(report['findings']) == 1
    apply_report(tmp_path, 'book', 'action_docx_style', ['f0'])
    result = json.loads(output_path(tmp_path, 'book').read_text(encoding='utf-8'))
    exported = Document(io.BytesIO(patch_document(path, manifest, result)))
    assert exported.paragraphs[0].runs[0].bold
    assert exported.paragraphs[0].text == '"Đợi đã," cô nói.'
