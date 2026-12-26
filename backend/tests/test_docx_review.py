"""V3 review uses physical slots and immutable controls, with no cloud calls."""
import asyncio
import copy
import io
import json
import zipfile
from unittest.mock import AsyncMock

import pytest
from docx import Document

from parser.source_document import read_document, patch_document
from translation.docx_review import paragraph_views, boundary_findings, validate_finding, merge_findings
from translation.file_actions import preflight
from orchestration.translation_revision import file_hash, output_path, revisions


def fixture(tmp_path, texts, drafts, legacy=True, control=None):
    source_dir = tmp_path / 'source'
    source_dir.mkdir(exist_ok=True)
    document = Document()
    paragraph = document.add_paragraph()
    for index, text in enumerate(texts):
        paragraph.add_run(text)
        if control and index == 0:
            if control == 'tab':
                paragraph.add_run().add_tab()
            else:
                paragraph.add_run().add_break()
    path = source_dir / 'book.docx'
    document.save(path)
    manifest, items = read_document(path, legacy=legacy)
    chunks = [{'chunk_index': 0, 'items': items, 'translated': True}]
    for item, draft in zip(items, drafts):
        item['translation'] = draft
    data = {'chunks': [{**chunk, 'items': [{k: v for k, v in item.items() if k != 'translation'} for item in chunk['items']]} for chunk in chunks], 'source_document': manifest}
    (source_dir / 'book_chunks.json').write_text(json.dumps(data), encoding='utf-8')
    (tmp_path / 'translated').mkdir(exist_ok=True)
    output_path(tmp_path, 'book').write_text(json.dumps(chunks), encoding='utf-8')
    return path, manifest, chunks, data


@pytest.mark.parametrize('control,separator', [('break', '\n'), ('tab', '\t')])
def test_control_nodes_not_synthetic_spaces(tmp_path, control, separator):
    path, manifest, chunks, data = fixture(tmp_path, ['PASAL 2', 'KETENTUAN'], ['ĐIỀU 2', 'QUY ĐỊNH'], control=control)
    views = paragraph_views(path, manifest, chunks)
    assert views[0]['draft'] == 'ĐIỀU 2' + separator + 'QUY ĐỊNH'
    assert not boundary_findings(views[0])
    assert preflight(tmp_path, 'book', data)['can_improve']
    assert preflight(tmp_path, 'book', data)['warning_code'] == 'legacy_docx_mapping'


def test_missing_separator_proposed_not_silently_applied(tmp_path):
    path, manifest, chunks, _ = fixture(tmp_path, ['Full Swiss', '. All rounds completed'], ['Swiss toàn phần', 'Toàn bộ vòng đấu hoàn tất'])
    paragraph = paragraph_views(path, manifest, chunks)[0]
    finding = boundary_findings(paragraph)[0]
    validated = validate_finding(paragraph, finding)
    assert validated['proposed'] == 'Swiss toàn phần. Toàn bộ vòng đấu hoàn tất'
    assert chunks[0]['items'][1]['translation'] == 'Toàn bộ vòng đấu hoàn tất'
    patched = merge_findings(chunks, [paragraph], [validated], manifest)
    output = patch_document(path, manifest, patched)
    assert Document(io.BytesIO(output)).paragraphs[0].text == validated['proposed']


def test_duplicated_colon_review_and_negative_code(tmp_path):
    path, manifest, chunks, _ = fixture(tmp_path, ['AFK Penalty: ', 'If a player is absent'], ['Hình phạt AFK:', ': Nếu người chơi vắng mặt'])
    paragraph = paragraph_views(path, manifest, chunks)[0]
    finding = validate_finding(paragraph, boundary_findings(paragraph)[0])
    assert ': :' not in finding['proposed']
    assert 'Hình phạt AFK: Nếu' in finding['proposed']
    for source, draft in [('A::B', 'A::B'), ('Nếu A, nếu B thì...', 'Nếu A, nếu B thì...'), ('X (X)', 'X (X)')]:
        paragraph = {'paragraph_id': 'negative', 'protected': False, 'source': source, 'draft': draft,
                     'parts': [{'run_ref': 's0'}], 'slots': [{'run_ref': 's0', 'source': source, 'draft': draft, 'editable': True}]}
        assert boundary_findings(paragraph) == []


@pytest.mark.parametrize('source', [('tur', 'namen'), ('中文', '文本')])
def test_split_words_and_cjk_have_no_artificial_space(tmp_path, source):
    path, manifest, chunks, _ = fixture(tmp_path, source, source)
    paragraph = paragraph_views(path, manifest, chunks)[0]
    assert paragraph['draft'] == ''.join(source)
    assert boundary_findings(paragraph) == []


def test_reviewer_refs_must_be_exact_no_empty_slot_dump(tmp_path):
    path, manifest, chunks, _ = fixture(tmp_path, ['final ', 'Full Swiss', ' standings'], ['cuối cùng ', 'Swiss toàn phần', ' bảng xếp hạng'])
    paragraph = paragraph_views(path, manifest, chunks)[0]
    finding = {'paragraph_id': paragraph['paragraph_id'], 'issue_type': 'word_order', 'reason': 'Natural word order',
               'patches': [{'run_ref': slot['run_ref'], 'text': text} for slot, text in zip(paragraph['slots'], ['bảng xếp hạng', 'Swiss toàn phần', 'cuối cùng'])]}
    assert 'bảng xếp hạng Swiss toàn phần cuối cùng' == validate_finding(paragraph, finding)['proposed']
    for patches in (finding['patches'][:-1], list(reversed(finding['patches'])), [finding['patches'][0]] * 3):
        with pytest.raises(ValueError):
            validate_finding(paragraph, {**finding, 'patches': patches})
    invalid = copy.deepcopy(finding)
    invalid['patches'][1]['text'] = ''
    with pytest.raises(ValueError):
        validate_finding(paragraph, invalid)


def test_approval_rejects_stale_output_and_keeps_revision(tmp_path, monkeypatch):
    path, manifest, chunks, data = fixture(tmp_path, ['Full Swiss', '. All rounds completed'], ['Swiss toàn phần', 'Toàn bộ vòng đấu hoàn tất'])
    from translation import docx_findings
    from knowledge.knowledge_compiler import KnowledgeCompiler
    from director.ai_provider import AiConfig
    provider = AsyncMock()
    provider.generate.return_value = '[]'
    monkeypatch.setattr(docx_findings, 'create_provider_from_role', lambda role: provider)
    workspace = tmp_path / 'sessions/action_review/workspace'
    workspace.mkdir(parents=True)
    before = output_path(tmp_path, 'book').read_bytes()
    report = asyncio.run(docx_findings.prepare(tmp_path, 'book', data, chunks, AiConfig(), KnowledgeCompiler(tmp_path), 'vi', 'detected', [], lambda *a: None, workspace))
    assert report['status'] == 'awaiting_approval'
    assert output_path(tmp_path, 'book').read_bytes() == before
    result = docx_findings.apply_report(tmp_path, 'book', 'action_review', [report['findings'][0]['id']])
    assert result['applied'] == 1
    assert len(revisions(tmp_path, 'book')) == 1
    with pytest.raises(ValueError):
        docx_findings.apply_report(tmp_path, 'book', 'action_review', [])


def test_findings_stale_memory_requires_rereview(tmp_path, monkeypatch):
    path, manifest, chunks, data = fixture(tmp_path, ['Full Swiss', '. All rounds completed'], ['Swiss toàn phần', 'Toàn bộ vòng đấu hoàn tất'])
    from translation import docx_findings
    from knowledge.knowledge_compiler import KnowledgeCompiler
    from director.ai_provider import AiConfig
    provider = AsyncMock()
    provider.generate.return_value = '[]'
    monkeypatch.setattr(docx_findings, 'create_provider_from_role', lambda role: provider)
    workspace = tmp_path / 'sessions/action_stale/workspace'
    workspace.mkdir(parents=True)
    report = asyncio.run(docx_findings.prepare(tmp_path, 'book', data, chunks, AiConfig(), KnowledgeCompiler(tmp_path), 'vi', 'detected', [], lambda *a: None, workspace))
    (tmp_path / 'knowledge').mkdir(exist_ok=True)
    (tmp_path / 'knowledge/rules.json').write_text('{}')
    before = output_path(tmp_path, 'book').read_bytes()
    with pytest.raises(ValueError, match='changed'):
        docx_findings.apply_report(tmp_path, 'book', 'action_stale', [report['findings'][0]['id']])
    assert output_path(tmp_path, 'book').read_bytes() == before
    assert docx_findings.apply_report(tmp_path, 'book', 'action_stale', []) == {'applied': 0}


def test_v2_review_roundtrip_keeps_slot_markers(tmp_path):
    path, manifest, chunks, data = fixture(tmp_path, ['Full Swiss', '. All rounds completed'], ['⟪R0⟫Swiss toàn phần⟪/R0⟫⟪R1⟫Toàn bộ vòng đấu hoàn tất⟪/R1⟫'], legacy=False)
    paragraph = paragraph_views(path, manifest, chunks)[0]
    finding = validate_finding(paragraph, boundary_findings(paragraph)[0])
    result = merge_findings(chunks, [paragraph], [finding], manifest)
    assert '⟪R0⟫' in result[0]['items'][0]['translation']
    output = patch_document(path, manifest, result)
    assert Document(io.BytesIO(output)).paragraphs[0].text == 'Swiss toàn phần. Toàn bộ vòng đấu hoàn tất'


def test_sparse_review_keeps_omitted_slots_and_approval_contract(tmp_path, monkeypatch):
    path, manifest, chunks, data = fixture(tmp_path, ['Full Swiss', '. All rounds completed'], ['Swiss toàn phần', 'Toàn bộ vòng đấu hoàn tất'])
    from translation import docx_findings
    from knowledge.knowledge_compiler import KnowledgeCompiler
    from director.ai_provider import AiConfig
    paragraph = paragraph_views(path, manifest, chunks)[0]
    corrected_slot = paragraph['slots'][1]['run_ref']
    provider = AsyncMock()
    provider.generate.return_value = json.dumps([{'paragraph_id': paragraph['paragraph_id'], 'issue_type': 'boundary_punctuation', 'reason': 'Missing separator',
                                                 'patches': [{'run_ref': corrected_slot, 'text': '. Toàn bộ vòng đấu hoàn tất'}]}])
    monkeypatch.setattr(docx_findings, 'create_provider_from_role', lambda role: provider)
    workspace = tmp_path / 'sessions/action_sparse/workspace'
    workspace.mkdir(parents=True)
    before = output_path(tmp_path, 'book').read_bytes()
    report = asyncio.run(docx_findings.prepare(tmp_path, 'book', data, chunks, AiConfig(), KnowledgeCompiler(tmp_path), 'vi', 'full', [], lambda *a: None, workspace))
    provider.generate.assert_awaited_once()
    assert output_path(tmp_path, 'book').read_bytes() == before
    patches = report['findings'][0]['patches']
    assert len(patches) == 2
    assert patches[0]['text'] == paragraph['slots'][0]['draft']
    assert [patch['run_ref'] for patch in patches] == [slot['run_ref'] for slot in paragraph['slots']]
    docx_findings.apply_report(tmp_path, 'book', 'action_sparse', [report['findings'][0]['id']])
    result = json.loads(output_path(tmp_path, 'book').read_text(encoding='utf-8'))
    assert result[0]['items'][0] == chunks[0]['items'][0]
    assert result[0]['items'][1]['translation'] == '. Toàn bộ vòng đấu hoàn tất'


@pytest.mark.parametrize('patches', [
    [{'run_ref': 's999', 'text': 'foreign'}],
    [{'run_ref': 's0', 'text': 'first'}, {'run_ref': 's0', 'text': 'duplicate'}],
    [{'run_ref': 's0', 'text': None}],
    [],
])
def test_sparse_review_rejects_bad_refs_and_types(tmp_path, patches):
    from translation.docx_review import normalize_review_finding
    path, manifest, chunks, _ = fixture(tmp_path, ['Full Swiss', '. All rounds completed'], ['Swiss toàn phần', 'Toàn bộ vòng đấu hoàn tất'])
    paragraph = paragraph_views(path, manifest, chunks)[0]
    with pytest.raises(ValueError):
        normalize_review_finding(paragraph, {'paragraph_id': paragraph['paragraph_id'], 'issue_type': 'boundary_punctuation', 'reason': 'test', 'patches': patches})


def test_review_retry_receives_slot_feedback(tmp_path, monkeypatch):
    from translation import docx_findings
    from knowledge.knowledge_compiler import KnowledgeCompiler
    from director.ai_provider import AiConfig
    path, manifest, chunks, data = fixture(tmp_path, ['Hello', ' world'], ['Xin chào', ' thế giới'])
    paragraph = paragraph_views(path, manifest, chunks)[0]
    provider = AsyncMock()
    provider.generate.side_effect = [json.dumps([{'paragraph_id': paragraph['paragraph_id'], 'issue_type': 'word_order', 'reason': 'test', 'patches': [{'run_ref': 'foreign', 'text': 'bad'}]}]), '[]']
    monkeypatch.setattr(docx_findings, 'create_provider_from_role', lambda role: provider)
    workspace = tmp_path / 'sessions/action_retry/workspace'
    workspace.mkdir(parents=True)
    asyncio.run(docx_findings.prepare(tmp_path, 'book', data, chunks, AiConfig(), KnowledgeCompiler(tmp_path), 'vi', 'full', [], lambda *a: None, workspace))
    assert provider.generate.await_count == 2
    retry = json.loads(provider.generate.call_args.kwargs['user_prompt'])
    assert 'validation_feedback' in retry
    assert retry['allowed_run_refs'] == [slot['run_ref'] for slot in paragraph['slots']]


def test_review_accepts_four_people_written_in_vietnamese(tmp_path):
    source = ': Players are grouped by equivalent scores. If the group cannot form multiples of 4 players, players float to the nearest group below.'
    original = ': Nếu nhóm không đủ để tạo nhóm bốn người, người chơi được nâng xuống nhóm bên dưới.'
    corrected = ': Nếu nhóm không đủ để tạo nhóm bốn người, người chơi được đẩy xuống nhóm điểm thấp hơn.'
    path, manifest, chunks, _ = fixture(tmp_path, ['Score Group & Float', source], ['Nhóm điểm và nâng bàn', original])
    paragraph = paragraph_views(path, manifest, chunks)[0]
    from translation.docx_review import normalize_review_finding
    finding = {'paragraph_id': paragraph['paragraph_id'], 'issue_type': 'context_sense', 'reason': 'Correct float direction',
               'patches': [{'run_ref': paragraph['slots'][1]['run_ref'], 'text': corrected}]}
    assert normalize_review_finding(paragraph, finding)['proposed'].endswith(corrected)
    finding['patches'][0]['text'] = corrected.replace('bốn người', 'năm người')
    with pytest.raises(ValueError, match='numeric data'):
        normalize_review_finding(paragraph, finding)


@pytest.mark.parametrize('text', ['hai mươi bốn người', 'hai mươi tư người', 'âm bốn người'])
def test_numeric_words_do_not_guess_compound_counts(text):
    from translation.docx_review import paragraph_numbers
    assert paragraph_numbers(text) != paragraph_numbers('4 people')


def test_failed_numeric_review_keeps_other_findings_and_continues(tmp_path, monkeypatch):
    path, manifest, chunks, data = fixture(tmp_path, ['Players: ', '4 people in a group'], ['Người chơi:', '4 người trong nhóm'])
    document = Document(path)
    document.add_paragraph('Hello world')
    document.save(path)
    manifest, source_items = read_document(path, legacy=True)
    chunks = [{'chunk_index': 0, 'translated': True, 'items': [{**item, 'translation': translation} for item, translation in zip(source_items, ['Người chơi:', '4 người trong nhóm', 'Xin chào thế giới'])]}]
    data = {'chunks': [{'chunk_index': 0, 'items': source_items}], 'source_document': manifest}
    (tmp_path / 'source/book_chunks.json').write_text(json.dumps(data), encoding='utf-8')
    output_path(tmp_path, 'book').write_text(json.dumps(chunks), encoding='utf-8')
    paragraphs = paragraph_views(path, manifest, chunks)
    bad = {'paragraph_id': paragraphs[0]['paragraph_id'], 'issue_type': 'context_sense', 'reason': 'Wrong count',
           'patches': [{'run_ref': paragraphs[0]['slots'][1]['run_ref'], 'text': '5 người trong nhóm'}]}
    good = {'paragraph_id': paragraphs[1]['paragraph_id'], 'issue_type': 'context_sense', 'reason': 'Better greeting',
            'patches': [{'run_ref': paragraphs[1]['slots'][0]['run_ref'], 'text': 'Chào thế giới'}]}
    from translation import docx_findings
    from knowledge.knowledge_compiler import KnowledgeCompiler
    from director.ai_provider import AiConfig
    provider = AsyncMock()
    provider.generate.side_effect = [json.dumps([bad]), json.dumps([bad]), json.dumps([good])]
    monkeypatch.setattr(docx_findings, 'create_provider_from_role', lambda role: provider)
    workspace = tmp_path / 'sessions/action_partial/workspace'
    workspace.mkdir(parents=True)
    before = output_path(tmp_path, 'book').read_bytes()
    report = asyncio.run(docx_findings.prepare(tmp_path, 'book', data, chunks, AiConfig(), KnowledgeCompiler(tmp_path), 'vi', 'full', [], lambda *a: None, workspace))
    assert provider.generate.await_count == 3
    assert report['status'] == 'awaiting_approval'
    assert len(report['failed_paragraphs']) == 1
    assert report['failed_paragraphs'][0]['paragraph_id'] == paragraphs[0]['paragraph_id']
    assert len(report['findings']) == 1
    assert report['reviewed'] == 2
    assert output_path(tmp_path, 'book').read_bytes() == before
    retry = json.loads(provider.generate.call_args_list[1].kwargs['user_prompt'])
    assert 'expected' in retry['validation_feedback']
    docx_findings.apply_report(tmp_path, 'book', 'action_partial', [report['findings'][0]['id']])
    result = json.loads(output_path(tmp_path, 'book').read_text(encoding='utf-8'))
    assert result[0]['items'][:2] == chunks[0]['items'][:2]
    assert result[0]['items'][2]['translation'] == 'Chào thế giới'


def test_only_failed_reviews_require_attention_not_completed_success(tmp_path, monkeypatch):
    path, manifest, chunks, data = fixture(tmp_path, ['4 players'], ['4 người chơi'])
    paragraph = paragraph_views(path, manifest, chunks)[0]
    from translation import docx_findings
    from knowledge.knowledge_compiler import KnowledgeCompiler
    from director.ai_provider import AiConfig
    provider = AsyncMock()
    provider.generate.return_value = json.dumps([{'paragraph_id': paragraph['paragraph_id'], 'issue_type': 'context_sense', 'reason': 'Invalid count',
                                                'patches': [{'run_ref': paragraph['slots'][0]['run_ref'], 'text': '5 người chơi'}]}])
    monkeypatch.setattr(docx_findings, 'create_provider_from_role', lambda role: provider)
    workspace = tmp_path / 'sessions/action_all_failed/workspace'
    workspace.mkdir(parents=True)
    report = asyncio.run(docx_findings.prepare(tmp_path, 'book', data, chunks, AiConfig(), KnowledgeCompiler(tmp_path), 'vi', 'full', [], lambda *a: None, workspace))
    assert report['status'] == 'awaiting_approval'
    assert report['findings'] == []
    assert len(report['failed_paragraphs']) == 1
    assert docx_findings.apply_report(tmp_path, 'book', 'action_all_failed', []) == {'applied': 0}


def test_target_language_dictionary_isolation(tmp_path):
    from memory import DictionaryManager
    (tmp_path / 'config.json').write_text(json.dumps({'target_lang': 'vi'}))
    vi = DictionaryManager(tmp_path, target_lang='vi')
    vi.add_entry('tiles', 'quân', locked=True)
    vi.add_entry('batu', 'quân', locked=True)
    en = DictionaryManager(tmp_path, target_lang='en')
    assert en.find_term('tiles') is None
    en.add_entry('tiles', 'domino tiles')
    assert DictionaryManager(tmp_path, target_lang='vi').find_term('tiles')['target'] == 'quân'
    assert DictionaryManager(tmp_path, target_lang='en').find_term('tiles')['target'] == 'domino tiles'


@pytest.mark.parametrize('label,body', [
    ('Minimum total score', ': Player with the lowest score'),
    ('Special condition', ': 2 players have equal points'),
    ('Table promotion rule', ': If a player qualifies'),
])
def test_missing_colon_boundary_without_ai(tmp_path, monkeypatch, label, body):
    from translation import docx_findings
    from knowledge.knowledge_compiler import KnowledgeCompiler
    from director.ai_provider import AiConfig
    _, manifest, chunks, data = fixture(tmp_path, [label, body], ['Nhãn', body[2:]])
    workspace = tmp_path / 'sessions/action_colon/workspace'
    workspace.mkdir(parents=True)
    monkeypatch.setattr(docx_findings, 'create_provider_from_role', lambda *_: pytest.fail('No AI for boundary-only'))
    report = asyncio.run(docx_findings.prepare(tmp_path, 'book', data, chunks, AiConfig(), KnowledgeCompiler(tmp_path), 'vi', 'detected', [], lambda *a: None, workspace))
    assert report['reviewed'] == 0
    assert report['findings'][0]['proposed'] == 'Nhãn: ' + body[2:]
    assert report['selection_reasons']


@pytest.mark.parametrize('control', ['break', 'tab'])
def test_missing_colon_does_not_cross_controls(tmp_path, control):
    path, manifest, chunks, _ = fixture(tmp_path, ['Label', ': Content'], ['Nhãn', 'Nội dung'], control=control)
    assert boundary_findings(paragraph_views(path, manifest, chunks)[0]) == []


def test_colon_already_moved_to_previous_slot(tmp_path):
    path, manifest, chunks, _ = fixture(tmp_path, ['Label', ': Content'], ['Nhãn:', 'Nội dung'])
    assert boundary_findings(paragraph_views(path, manifest, chunks)[0]) == []


@pytest.mark.parametrize('source,target', [
    ('one player', 'một người'), ('satu pemain', '1 người'),
    ('remaining three players P1 P2 P3 A6 (6)', 'ba người còn lại P1 P2 P3 A6 (6)'),
    ('1 time', 'satu kali'), ('four players', '4 người'),
])
def test_mixed_numeric_equivalence_and_identifiers(source, target):
    from translation.docx_review import paragraph_numeric_data
    left, right = paragraph_numeric_data(source), paragraph_numeric_data(target)
    assert left == right


@pytest.mark.parametrize('phrase', ['twenty four players', 'negative four players', 'eleven players', 'hai mươi tư người', 'âm bốn người', 'one point five players'])
def test_unsupported_numeric_phrases_reported(phrase):
    from translation.docx_review import paragraph_numeric_data
    assert paragraph_numeric_data(phrase)['unsupported']


@pytest.mark.parametrize('source,target', [('one player P1', 'một người P2'), ('three players P1 P2', 'ba người P1'), ('4 players', 'bốn người bốn lần'), ('-4 players', 'bốn người'), ('4.5 players', 'bốn người')])
def test_numeric_changes_still_rejected(tmp_path, source, target):
    from translation.docx_review import normalize_review_finding
    path, manifest, chunks, _ = fixture(tmp_path, [source], [source])
    paragraph = paragraph_views(path, manifest, chunks)[0]
    with pytest.raises(ValueError, match='numeric data|identifiers'):
        normalize_review_finding(paragraph, {'paragraph_id': paragraph['paragraph_id'], 'issue_type': 'context_sense', 'reason': 'test', 'patches': [{'run_ref': paragraph['slots'][0]['run_ref'], 'text': target}]})


def test_v2_number_words_survive_preserving_export(tmp_path):
    from translator.text_guards import translation_error
    path, manifest, chunks, _ = fixture(tmp_path, ['4 players'], ['bốn người'], legacy=False)
    assert translation_error('4 players', 'bốn người', 'body')
    exported = patch_document(path, manifest, chunks)
    assert Document(io.BytesIO(exported)).paragraphs[0].text == 'bốn người'
    chunks[0]['items'][0]['translation'] = 'năm người'
    with pytest.raises(ValueError, match='Numeric data'):
        patch_document(path, manifest, chunks)


def test_noncount_words_not_normalized():
    from translation.docx_review import paragraph_numeric_data
    assert not paragraph_numeric_data('không đáp ứng, năm nay, hai bên, a player')['quantities']
    assert paragraph_numeric_data('P1 P2 A6 (6)')['quantities'] == {'6': 1}
    assert paragraph_numeric_data('-4 +4 4.5 4,5 4 - 6')['quantities'] == {'-4': 1, '+4': 1, '4.5': 1, '4,5': 1, '4': 1, '6': 1}


def test_glossary_longest_alias_and_word_boundaries():
    from translation.improvement import locked_mismatch
    terms = {'short': {'source': 'round', 'target': 'vòng'}, 'long': {'source': 'round table', 'target': 'bàn tròn'}}
    assert not locked_mismatch('round table', 'bàn tròn', terms)
    assert not locked_mismatch('surround', 'bao quanh', terms)
    assert locked_mismatch('round', 'vòngđấu', terms)


def test_p583_afk_colon_and_quantities(tmp_path):
    source = ['AFK Penalty: ', "If a player is proven AFK in a round, their points will automatically be set to 0 points. The remaining three players' points will be normalized according to P1, P2, P3 provisions."]
    draft = ['Hình phạt AFK:', ': Nếu người chơi AFK, điểm sẽ về 0 điểm. Điểm của ba người còn lại được chuẩn hóa theo P1, P2, P3.']
    path, manifest, chunks, _ = fixture(tmp_path, source, draft)
    paragraph = paragraph_views(path, manifest, chunks)[0]
    finding = validate_finding(paragraph, boundary_findings(paragraph)[0])
    assert ': :' not in finding['proposed']
    assert 'ba người' in finding['proposed']


def test_provider_failure_isolated_and_redacted(tmp_path, monkeypatch):
    from translation import docx_findings
    from knowledge.knowledge_compiler import KnowledgeCompiler
    from director.ai_provider import AiConfig
    _, _, chunks, data = fixture(tmp_path, ['Hello world'], ['Xin chào'])
    provider = AsyncMock()
    provider.generate.side_effect = RuntimeError('secret-provider-detail')
    monkeypatch.setattr(docx_findings, 'create_provider_from_role', lambda *_: provider)
    workspace = tmp_path / 'sessions/action_provider_failure/workspace'
    workspace.mkdir(parents=True)
    report = asyncio.run(docx_findings.prepare(tmp_path, 'book', data, chunks, AiConfig(), KnowledgeCompiler(tmp_path), 'vi', 'full', [], lambda *a: None, workspace))
    assert provider.generate.await_count == 2
    assert report['status'] == 'awaiting_approval'
    assert len(report['failed_paragraphs']) == 1
    assert 'secret-provider-detail' not in json.dumps(report)


def test_zero_candidates_never_create_provider(tmp_path, monkeypatch):
    from translation import docx_findings
    from knowledge.knowledge_compiler import KnowledgeCompiler
    from director.ai_provider import AiConfig
    _, _, chunks, data = fixture(tmp_path, ['Hello world'], ['Xin chào'])
    monkeypatch.setattr(docx_findings, 'create_provider_from_role', lambda *_: pytest.fail('No candidates, no AI'))
    workspace = tmp_path / 'sessions/action_zero/workspace'
    workspace.mkdir(parents=True)
    report = asyncio.run(docx_findings.prepare(tmp_path, 'book', data, chunks, AiConfig(), KnowledgeCompiler(tmp_path), 'vi', 'retry', [], lambda *a: None, workspace))
    assert report['status'] == 'completed'
    assert report['selected_paragraph_ids'] == []
    assert report['attempted'] == 0


def test_retry_uses_only_failed_ids_after_output_memory_change(tmp_path, monkeypatch):
    from translation import docx_findings
    from knowledge.knowledge_compiler import KnowledgeCompiler
    from director.ai_provider import AiConfig
    path, manifest, chunks, data = fixture(tmp_path, ['Hello world'], ['Xin chào'])
    document = Document(path)
    document.add_paragraph('Good morning')
    document.save(path)
    manifest, items = read_document(path, legacy=True)
    chunks = [{'chunk_index': 0, 'translated': True, 'items': [{**item, 'translation': text} for item, text in zip(items, ['Xin chào', 'Chào buổi sáng'])]}]
    data = {'chunks': [{'chunk_index': 0, 'items': items}], 'source_document': manifest}
    (tmp_path / 'source/book_chunks.json').write_text(json.dumps(data), encoding='utf-8')
    output_path(tmp_path, 'book').write_text(json.dumps(chunks), encoding='utf-8')
    views = paragraph_views(path, manifest, chunks)
    prior = {'file_id': 'book', 'target_lang': 'vi', 'status': 'applied', 'document_hash': manifest['sha256'],
             'source_hash': file_hash(tmp_path / 'source/book_chunks.json'), 'output_hash': 'old', 'memory_hash': 'old',
             'failed_paragraphs': [{'paragraph_id': views[1]['paragraph_id']}], 'findings': []}
    prior_path = tmp_path / 'sessions/action_old/findings.json'
    prior_path.parent.mkdir(parents=True)
    prior_path.write_text(json.dumps(prior), encoding='utf-8')
    workspace = tmp_path / 'sessions/action_new/workspace'
    workspace.mkdir(parents=True)
    provider = AsyncMock()
    provider.generate.return_value = '[]'
    monkeypatch.setattr(docx_findings, 'create_provider_from_role', lambda *_: provider)
    compiler = KnowledgeCompiler(tmp_path, target_lang='vi')
    report = asyncio.run(docx_findings.prepare(tmp_path, 'book', data, chunks, AiConfig(), compiler, 'vi', 'retry', [], lambda *a: None, workspace, prior_run_id='action_old'))
    provider.generate.assert_awaited_once()
    assert report['selected_paragraph_ids'] == [views[1]['paragraph_id']]
    assert report['unchanged'] == 1
    with pytest.raises(ValueError, match='source or target'):
        docx_findings.select_paragraphs(tmp_path, 'book', data, chunks, compiler, 'en', 'retry', [], prior_run_id='action_old')
