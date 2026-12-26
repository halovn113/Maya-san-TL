"""No network: reject reported DOCX corruption before cache/export."""
import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from director.ai_provider import AiConfig
from translator.translator_ai import TranslatorAI
from translator.text_guards import is_translatable, translation_error


@pytest.mark.parametrize('text', ['', '  ', '.', ':', '-', '32 - 60', '512 - 1.020', 'A1 (6)', 'P1', '−２２％'])
def test_nonlinguistic_text_never_calls_model(text):
    translator = TranslatorAI(AiConfig())
    translator._provider = AsyncMock()
    result = asyncio.run(translator.translate(text))
    assert result['translation'] == text
    translator._provider.generate.assert_not_called()
    assert not is_translatable(text)


@pytest.mark.parametrize('text', ['OK', 'No', 'AFK', 'Juara 1 (P1)', '32 players'])
def test_short_words_not_blindly_skipped(text):
    assert is_translatable(text)


@pytest.mark.parametrize('source,target', [
    ('A1 (6)', '#8.18: tie breaker'),
    (':', 'No source text was provided for translation.'),
    ('Hello', '#2.18: Giải đấu'),
    ('Hello', 'No source text was provided for translation.'),
    ('Top 1 (P1)', 'Top 2 (P2)'),
    ('Hello', 'hallucination ' * 30),
    ('⟪R0⟫Hello⟪/R0⟫⟪R1⟫ world⟪/R1⟫', '⟪R0⟫Chào thế giới⟪/R0⟫'),
])
def test_reported_errors_blocked(source, target):
    assert translation_error(source, target, 'table_cell')


@pytest.mark.parametrize('data', [
    [{'i': 0, 'translation': 'a'}, {'i': 0, 'translation': 'b'}],
    [{'i': 0, 'translation': 'a'}, {'i': 2, 'translation': 'b'}],
    [{'i': False, 'translation': 'a'}, {'i': 1, 'translation': 'b'}],
    [{'i': '0', 'translation': 'a'}, {'i': 1, 'translation': 'b'}],
    [{'i': 0, 'translation': None}, {'i': 1, 'translation': 'b'}],
    [{'i': 0, 'translation': {}}, {'i': 1, 'translation': 'b'}],
])
def test_batch_protocol_rejects_wrong_ids_and_values(data):
    with pytest.raises(ValueError):
        TranslatorAI(AiConfig())._parse_batch_response(json.dumps(data), 2)


def test_minimal_table_and_prose_are_separate_requests():
    translator = TranslatorAI(AiConfig())
    translator._provider = AsyncMock()
    translator._provider.generate.side_effect = [
        '[{"i":0,"translation":"Nhãn"}]',
        '[{"i":0,"translation":"' + ('Đây là nội dung dài. ' * 8) + '"}]',
    ]
    items = [{'text': 'Label', 'node_kind': 'table_cell'}, {'text': 'This is a long body paragraph. ' * 8, 'node_kind': 'body'}]
    result = asyncio.run(translator.translate_batch(items, context='SECRET_ROLLING_SUMMARY', characters='SECRET_CHARACTERS'))
    calls = translator._provider.generate.call_args_list
    assert len(calls) == 2
    assert 'SECRET_ROLLING_SUMMARY' not in calls[0].kwargs['user_prompt']
    assert 'SECRET_CHARACTERS' not in calls[0].kwargs['user_prompt']
    assert 'SECRET_ROLLING_SUMMARY' in calls[1].kwargs['user_prompt']
    assert result[0]['translation'] == 'Nhãn'


def test_invalid_output_has_one_retry_then_failed_source_not_rubbish():
    translator = TranslatorAI(AiConfig())
    translator._provider = AsyncMock()
    translator._provider.generate.side_effect = [
        '[{"i":0,"translation":"#8.18: prior context"}]',
        'No source text was provided for translation.',
    ]
    result = asyncio.run(translator.translate_batch([{'text': 'Label', 'source_ref': '0'}], context='SECRET'))
    assert translator._provider.generate.await_count == 2
    assert result[0]['translation'] == 'Label'
    assert result[0]['status'] == 'failed'
    assert 'SECRET' not in translator._provider.generate.call_args.kwargs['user_prompt']


def test_failed_translation_never_enters_cache_or_tail(tmp_path):
    from translation.translation_loop import TranslationLoop
    loop = TranslationLoop(tmp_path, AiConfig(), target_lang='vi', enable_delta=False)
    loop._prompt_fp = 'test'
    loop.translator._provider = AsyncMock()
    loop.translator._provider.generate.side_effect = ['[{"i":0,"translation":"#8.18: context"}]', 'No source text was provided']
    with pytest.raises(ValueError, match='Unsafe translation'):
        asyncio.run(loop._translate_single_chunk({'items': [{'text': 'Label', 'node_kind': 'table_cell'}]}, 0))
    assert not list((tmp_path / 'knowledge/cache/translation').glob('*.json'))


def test_poisoned_cache_not_used_for_bypass(tmp_path):
    from translation.translation_loop import TranslationLoop
    loop = TranslationLoop(tmp_path, AiConfig(), target_lang='vi', enable_delta=False)
    loop.cache.get = lambda **kwargs: '#8.18: corrupt cache'
    loop.translator._provider = AsyncMock()
    result = asyncio.run(loop._translate_single_chunk({'items': [{'text': '32 - 60'}]}, 0))
    assert result['items'][0]['translation'] == '32 - 60'
    assert result['lines'] == []
    loop.translator._provider.generate.assert_not_called()


def test_long_prose_gets_tail_without_numeric_prefixes(tmp_path):
    from translation.translation_loop import TranslationLoop
    loop = TranslationLoop(tmp_path, AiConfig(), target_lang='vi', enable_delta=False)
    loop._prompt_fp = 'test'
    loop.translator._provider = AsyncMock()
    source = 'This is a complete long paragraph with context. ' * 4
    target = 'Đây là một đoạn văn dài được dịch đầy đủ. ' * 4
    loop.translator._provider.generate.return_value = json.dumps([{'i': 0, 'translation': target}])
    result = asyncio.run(loop._translate_single_chunk({'items': [{'text': source}]}, 0, ['Previous validated prose']))
    assert '## Previous Translation' in loop.translator._provider.generate.call_args.kwargs['user_prompt']
    assert result['lines'] == [target.strip()]
    assert not result['lines'][0].startswith('#')


def test_valid_literal_id_not_destroyed():
    assert translation_error('Reference #2.18: hello', 'Tham chiếu #2.18: xin chào') is None
