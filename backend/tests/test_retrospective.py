"""Retrospective review is selective, staged, source-backed and offline."""
import asyncio
import hashlib
import json
from unittest.mock import AsyncMock

import pytest

from director.ai_provider import AiConfig
from memory import DictionaryManager
from orchestration.translation_revision import output_path, file_hash, revisions
from translation import retrospective as retro
from translation.docx_findings import apply_report


def fixture(root):
    texts = ['Crystal spoke to the general.', 'A magic crystal glowed.', 'Nothing relevant happens.',
             'Crystal is a general of the Steel Dragon Clan.']
    chunks = [{'chunk_index': index, 'items': [{'text': text}]} for index, text in enumerate(texts)]
    draft = [{**chunk, 'translated': True, 'items': [{**chunk['items'][0], 'translation': target}]}
             for chunk, target in zip(chunks, ['Pha Lê nói với tướng quân.', 'Một khối pha lê ma pháp phát sáng.', 'Không có chuyện gì.', 'Crystal là tướng của Cương Long Tộc.'])]
    data = {'chunks': chunks, 'content_type': 'novel'}
    (root / 'source').mkdir()
    (root / 'source/book_chunks.json').write_text(json.dumps(data), encoding='utf-8')
    output_path(root, 'book').parent.mkdir()
    output_path(root, 'book').write_text(json.dumps(draft), encoding='utf-8')
    (root / 'config.json').write_text(json.dumps({'target_lang': 'vi'}), encoding='utf-8')
    provenance = 'chunk_0003_' + hashlib.md5(texts[3].encode()).hexdigest()[:12]
    DictionaryManager(root, target_lang='vi').add_entry('Crystal', 'Crystal', source_chunk=provenance, context='Person name, not mineral', origin='ai_delta')
    return data, draft


def test_selection_requires_verified_provenance_and_explicit_confirmation(tmp_path):
    data, draft = fixture(tmp_path)
    DictionaryManager(tmp_path, target_lang='vi').add_entry('Nothing', 'Không', source_chunk='chunk_0003_wronghash')
    preview = retro.preview(tmp_path, 'book', data, draft, 'vi', [], [])
    assert preview['selected'] == 0
    assert len(preview['evidence']) == 1 and preview['skipped_evidence'] == 1
    fact = preview['evidence'][0]
    assert fact['quote'] == data['chunks'][3]['items'][0]['text']
    selected = retro.preview(tmp_path, 'book', data, draft, 'vi', [], [fact['id']], preview['knowledge_snapshot'])
    assert selected['selected'] == 2  # person and mineral are candidates, not forced replacements
    assert not retro.matches('Crystal', 'crystalline material')
    with pytest.raises(ValueError, match='Unknown'):
        retro.preview(tmp_path, 'book', data, draft, 'vi', [], ['invented'])
    data['chunks'][0]['items'][0]['text'] = 'Changed source'
    with pytest.raises(ValueError, match='Source text changed'):
        retro.preview(tmp_path, 'book', data, draft, 'vi', [], [])


def test_prepare_approve_only_changed_sense_and_preserve_revision(tmp_path, monkeypatch):
    data, draft = fixture(tmp_path)
    info = retro.preview(tmp_path, 'book', data, draft, 'vi', [], [])
    fact = info['evidence'][0]
    provider = AsyncMock()
    provider.generate.side_effect = [json.dumps([{'paragraph_id': 'chunk:0:item:0', 'reason': 'Later source identifies a person name',
                                                'evidence_ids': [fact['id']], 'proposed': 'Crystal nói với tướng quân.'}]), '[]']
    monkeypatch.setattr(retro, 'create_provider_from_role', lambda *_: provider)
    workspace = tmp_path / 'sessions/action_retro/workspace'
    workspace.mkdir(parents=True)
    before = output_path(tmp_path, 'book').read_bytes()
    report = asyncio.run(retro.prepare(tmp_path, 'book', data, draft, AiConfig(), 'vi', [], lambda *a: None, workspace, [fact['id']], info['knowledge_snapshot']))
    assert report['status'] == 'awaiting_approval'
    assert report['reviewed'] == 2 and report['unchanged'] == 1
    assert output_path(tmp_path, 'book').read_bytes() == before
    payload = json.loads(provider.generate.call_args_list[0].kwargs['user_prompt'])
    assert payload['neighbors'] and payload['evidence'][0]['quote']
    assert 'NEVER add future facts' in provider.generate.call_args.kwargs['system_prompt']
    assert apply_report(tmp_path, 'book', 'action_retro', ['f0']) == {'applied': 1}
    result = json.loads(output_path(tmp_path, 'book').read_text(encoding='utf-8'))
    assert result[0]['items'][0]['translation'] == 'Crystal nói với tướng quân.'
    assert result[1:] == draft[1:]
    assert len(revisions(tmp_path, 'book')) == 1


def test_no_selection_no_network_stale_and_incomplete_guard(tmp_path, monkeypatch):
    data, draft = fixture(tmp_path)
    info = retro.preview(tmp_path, 'book', data, draft, 'vi', [], [])
    workspace = tmp_path / 'sessions/action_empty/workspace'
    workspace.mkdir(parents=True)
    monkeypatch.setattr(retro, 'create_provider_from_role', lambda *_: pytest.fail('No network'))
    with pytest.raises(ValueError, match='confirm evidence'):
        asyncio.run(retro.prepare(tmp_path, 'book', data, draft, AiConfig(), 'vi', [], lambda *a: None, workspace, [], info['knowledge_snapshot']))
    (tmp_path / 'config.json').write_text('{"target_lang":"en"}', encoding='utf-8')
    with pytest.raises(ValueError, match='changed'):
        retro.preview(tmp_path, 'book', data, draft, 'vi', [], [], info['knowledge_snapshot'])
    draft[0]['items'][0].pop('translation')
    with pytest.raises(ValueError, match='Finish translating'):
        retro.preview(tmp_path, 'book', data, draft, 'vi', [], [])


@pytest.mark.parametrize('proposed,evidence', [('Crystal spoke.', ['unknown']), ('There are 9 people.', ['ok']), ('#2.3: leaked', ['ok'])])
def test_invalid_reviewer_corrections_rejected(proposed, evidence):
    unit = {'paragraph_id': 'p0', 'kind': 'item', 'source': 'There are 4 people.', 'draft': 'Có 4 người.', 'evidence_ids': ['ok']}
    with pytest.raises(ValueError):
        retro.validate(unit, {'paragraph_id': 'p0', 'reason': 'test', 'evidence_ids': evidence, 'proposed': proposed})


def test_failed_paragraphs_isolated_and_evidence_change_blocks_apply(tmp_path, monkeypatch):
    data, draft = fixture(tmp_path)
    info = retro.preview(tmp_path, 'book', data, draft, 'vi', [], [])
    fact = info['evidence'][0]
    provider = AsyncMock()
    provider.generate.side_effect = ['invalid', 'invalid', json.dumps([{'paragraph_id': 'chunk:1:item:0', 'reason': 'test', 'evidence_ids': [fact['id']], 'proposed': 'Pha lê ma pháp phát sáng.'}])]
    monkeypatch.setattr(retro, 'create_provider_from_role', lambda *_: provider)
    workspace = tmp_path / 'sessions/action_partial/workspace'
    workspace.mkdir(parents=True)
    report = asyncio.run(retro.prepare(tmp_path, 'book', data, draft, AiConfig(), 'vi', [], lambda *a: None, workspace, [fact['id']], info['knowledge_snapshot']))
    assert len(report['failed_paragraphs']) == 1 and len(report['findings']) == 1
    path = tmp_path / 'knowledge/wiki/character/entries.json'
    path.parent.mkdir(parents=True)
    path.write_text('{}', encoding='utf-8')
    with pytest.raises(ValueError, match='changed'):
        apply_report(tmp_path, 'book', 'action_partial', ['f0'])
    assert apply_report(tmp_path, 'book', 'action_partial', []) == {'applied': 0}


def test_preview_api_and_action_route_reach_approval_without_publishing(tmp_path, monkeypatch):
    from api import translation
    from api.models import TranslationStartRequest
    from orchestration import project_manager
    from translation.file_actions import run_action
    data, draft = fixture(tmp_path)
    manager = AsyncMock()
    project = {'id': 'retro-test', 'root_path': str(tmp_path), 'target_lang': 'vi'}
    manager.get_project.return_value = project
    monkeypatch.setattr(project_manager, 'get_project_manager', AsyncMock(return_value=manager))
    request = TranslationStartRequest(project_id='retro-test', file_id='book', action='improve', review_scope='retrospective')
    before = {path.relative_to(tmp_path): path.read_bytes() for path in tmp_path.rglob('*') if path.is_file()}
    info = asyncio.run(translation.preview_review_selection('retro-test', 'book', request))
    assert info['evidence'] and info['selected'] == 0
    assert before == {path.relative_to(tmp_path): path.read_bytes() for path in tmp_path.rglob('*') if path.is_file()}
    request.evidence_ids = [info['evidence'][0]['id']]
    request.knowledge_snapshot = info['knowledge_snapshot']
    request.expected_output_hash = file_hash(output_path(tmp_path, 'book'))
    provider = AsyncMock()
    provider.generate.side_effect = [json.dumps([{'paragraph_id': 'chunk:0:item:0', 'reason': 'name', 'evidence_ids': request.evidence_ids, 'proposed': 'Crystal nói với tướng quân.'}]), '[]']
    monkeypatch.setattr(retro, 'create_provider_from_role', lambda *_: provider)
    workspace = tmp_path / 'sessions/action_route/workspace'
    workspace.mkdir(parents=True)
    original = output_path(tmp_path, 'book').read_bytes()
    result = asyncio.run(run_action(project, request, data, AiConfig(), lambda *a: None, workspace))
    assert result['status'] == 'awaiting_approval'
    assert result['published'] is False and result['findings_count'] == 1
    assert output_path(tmp_path, 'book').read_bytes() == original


def test_cancellation_and_provider_failure_never_publish(tmp_path, monkeypatch):
    data, draft = fixture(tmp_path)
    info = retro.preview(tmp_path, 'book', data, draft, 'vi', [], [])
    evidence = [info['evidence'][0]['id']]
    workspace = tmp_path / 'sessions/action_cancel/workspace'
    workspace.mkdir(parents=True)
    before = output_path(tmp_path, 'book').read_bytes()
    provider = AsyncMock()
    provider.generate.side_effect = asyncio.CancelledError()
    monkeypatch.setattr(retro, 'create_provider_from_role', lambda *_: provider)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(retro.prepare(tmp_path, 'book', data, draft, AiConfig(), 'vi', [], lambda *a: None, workspace, evidence, info['knowledge_snapshot']))
    provider.close.assert_awaited_once()
    assert output_path(tmp_path, 'book').read_bytes() == before
    assert not (workspace.parent / 'findings.json').exists()
    provider.generate.side_effect = RuntimeError('private-provider-detail')
    report = asyncio.run(retro.prepare(tmp_path, 'book', data, draft, AiConfig(), 'vi', [], lambda *a: None, workspace, evidence, info['knowledge_snapshot']))
    assert len(report['failed_paragraphs']) == 2
    assert 'private-provider-detail' not in json.dumps(report)
    assert output_path(tmp_path, 'book').read_bytes() == before


def test_character_aliases_are_hints_not_automatic_identity_replacements(tmp_path):
    from memory import WikiManager
    data, draft = fixture(tmp_path)
    provenance = 'chunk_0003_' + hashlib.md5(data['chunks'][3]['items'][0]['text'].encode()).hexdigest()[:12]
    WikiManager(tmp_path).add_entry('character', 'Crystal', name_variants=['Crystal', 'Steel Dragon King'],
                                   self_term='ta', address_default='ngài', source_chunk=provenance,
                                   relationships=[{'with': 'Dragon God', 'type': 'servant'}])
    info = retro.preview(tmp_path, 'book', data, draft, 'vi', [], [])
    fact = next(fact for fact in info['evidence'] if fact['kind'] == 'character')
    assert fact['knowledge']['relationships'][0]['with'] == 'Dragon God'
    assert 'Steel Dragon King' in fact['keywords']
    selected = retro.preview(tmp_path, 'book', data, draft, 'vi', [], [fact['id']])
    assert selected['selected'] == 2
    assert retro.preview(tmp_path, 'book', data, draft, 'en', [], [])['evidence'] == []


def test_chapters_filter_and_zero_candidates_have_no_provider(tmp_path, monkeypatch):
    data, draft = fixture(tmp_path)
    info = retro.preview(tmp_path, 'book', data, draft, 'vi', [], [])
    evidence = [info['evidence'][0]['id']]
    # Missing chapter metadata is chapter 1; selecting another chapter yields no review.
    workspace = tmp_path / 'sessions/action_noscope/workspace'
    workspace.mkdir(parents=True)
    monkeypatch.setattr(retro, 'create_provider_from_role', lambda *_: pytest.fail('No candidates'))
    report = asyncio.run(retro.prepare(tmp_path, 'book', data, draft, AiConfig(), 'vi', [99], lambda *a: None, workspace, evidence, info['knowledge_snapshot']))
    assert report['reviewed'] == 0 and report['status'] == 'completed'
    assert retro.preview(tmp_path, 'book', data, draft, 'en', [], [])['evidence'] == []


@pytest.mark.parametrize('legacy', [True, False])
def test_docx_physical_slot_review_preserves_export(tmp_path, monkeypatch, legacy):
    import io
    from docx import Document
    from parser.source_document import read_document, patch_document
    source = tmp_path / 'source'
    source.mkdir()
    path = source / 'book.docx'
    document = Document()
    document.add_paragraph('Crystal spoke.')
    document.add_paragraph('Crystal is a general.')
    document.save(path)
    manifest, items = read_document(path, legacy=legacy)
    chunks = [{'chunk_index': i, 'items': [item]} for i, item in enumerate(items)]
    data = {'content_type': 'novel', 'source_document': manifest, 'chunks': chunks}
    draft = [{**chunk, 'translated': True, 'items': [{**chunk['items'][0], 'translation': text}]} for chunk, text in zip(chunks, ['Pha Lê nói.', 'Crystal là tướng.'])]
    (source / 'book_chunks.json').write_text(json.dumps(data), encoding='utf-8')
    output_path(tmp_path, 'book').parent.mkdir()
    output_path(tmp_path, 'book').write_text(json.dumps(draft), encoding='utf-8')
    text = items[1]['text']
    DictionaryManager(tmp_path, target_lang='vi').add_entry('Crystal', 'Crystal', source_chunk='chunk_0001_' + hashlib.md5(text.encode()).hexdigest()[:12])
    info = retro.preview(tmp_path, 'book', data, draft, 'vi', [], [])
    fact = info['evidence'][0]
    units, selected, *_ = retro.select(tmp_path, 'book', data, draft, 'vi', [], [fact['id']])
    unit = selected[0]
    provider = AsyncMock()
    provider.generate.return_value = json.dumps([{'paragraph_id': unit['paragraph_id'], 'issue_type': 'terminology', 'reason': 'Name, not mineral', 'evidence_ids': [fact['id']], 'patches': [{'run_ref': unit['slots'][0]['run_ref'], 'text': 'Crystal nói.'}]}])
    monkeypatch.setattr(retro, 'create_provider_from_role', lambda *_: provider)
    workspace = tmp_path / 'sessions/action_docx/workspace'
    workspace.mkdir(parents=True)
    asyncio.run(retro.prepare(tmp_path, 'book', data, draft, AiConfig(), 'vi', [], lambda *a: None, workspace, [fact['id']], info['knowledge_snapshot']))
    apply_report(tmp_path, 'book', 'action_docx', ['f0'])
    result = json.loads(output_path(tmp_path, 'book').read_text(encoding='utf-8'))
    assert Document(io.BytesIO(patch_document(path, manifest, result))).paragraphs[0].text == 'Crystal nói.'
