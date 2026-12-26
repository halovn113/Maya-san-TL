"""Offline regression for string settings and provider errors; no real credentials."""
import asyncio
from unittest.mock import AsyncMock

import httpx
import pytest

from director.ai_provider import AiConfig, RoleConfig
from translator.translator_ai import TranslatorAI


def test_legacy_numeric_strings_normalized_shared_and_separate():
    config = AiConfig.from_dict({'temperature': '0.3', 'max_tokens': '4096'})
    role = config.get_role_config('translator')
    assert role.temperature == 0.3 and isinstance(role.temperature, float)
    assert role.max_tokens == 4096 and isinstance(role.max_tokens, int)
    config = AiConfig.from_dict({'mode': 'separate', 'translator': {'temperature': '0.6', 'max_tokens': '4096', 'seed': '-1', 'top_p': '0.9', 'n_ctx': '8192'}})
    role = config.get_role_config('translator')
    assert role.temperature == 0.6 and role.top_p == 0.9
    assert role.max_tokens == 4096 and role.n_ctx == 8192


@pytest.mark.parametrize('field,value', [('temperature', True), ('temperature', 'nan'), ('temperature', 'private-value'), ('max_tokens', '2.5'), ('max_tokens', 0), ('seed', float('inf'))])
def test_invalid_config_errors_do_not_echo_values(field, value):
    with pytest.raises(ValueError, match=f'^Invalid numeric AI setting: {field}$'):
        RoleConfig.from_dict({field: value})


@pytest.mark.parametrize('thinking', [None, True, False])
def test_output_budget_includes_thinking_reserve(thinking):
    translator = TranslatorAI(AiConfig.from_dict({'max_tokens': '4096', 'enable_thinking': thinking}))
    assert 0 < translator._max_tokens_for(20000) <= 4096
    assert 0 < translator._max_tokens_for(256) <= 4096


def test_provider_payload_uses_json_numbers(monkeypatch):
    import director.ai_provider as module
    role = RoleConfig.from_dict({'provider': 'deepseek', 'model': 'test-model', 'base_url': 'https://example.invalid', 'temperature': '0.3', 'max_tokens': '4096'})
    captured = []

    def respond(request):
        import json
        captured.append(json.loads(request.content))
        return httpx.Response(200, json={'choices': [{'message': {'content': 'Xin chào'}}]})

    async def run():
        provider = module.OpenAICompatibleProvider(role)
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            provider._client = client
            await provider.generate('Translate', 'Hello')

    monkeypatch.setattr(module, '_record_usage', lambda *a: None)
    asyncio.run(run())
    assert type(captured[0]['temperature']) is float
    assert type(captured[0]['max_tokens']) is int


def test_http_rejection_not_split_into_single_calls():
    translator = TranslatorAI(AiConfig())
    translator._provider = AsyncMock()
    request = httpx.Request('POST', 'https://example.invalid/chat/completions')
    translator._provider.generate.side_effect = httpx.HTTPStatusError('rejected', request=request, response=httpx.Response(422, request=request))
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(translator.translate_batch([{'text': 'Hello world'}] * 12))
    translator._provider.generate.assert_awaited_once()


def test_rejected_wave_stops_novel_without_overwriting_output(tmp_path):
    from translation.translation_loop import TranslationLoop
    loop = TranslationLoop(tmp_path, AiConfig(), target_lang='vi', enable_delta=False)
    loop.max_parallel = 3
    loop.translator._provider = AsyncMock()
    request = httpx.Request('POST', 'https://example.invalid/chat/completions')
    loop.translator._provider.generate.side_effect = httpx.HTTPStatusError('rejected', request=request, response=httpx.Response(422, request=request))
    output = tmp_path / 'translated/book_translated.json'
    output.parent.mkdir()
    output.write_text('[]', encoding='utf-8')
    chunks = [{'chunk_index': index, 'items': [{'text': 'Hello world'}]} for index in range(365)]
    with pytest.raises(RuntimeError, match='HTTP 422'):
        asyncio.run(loop.translate_chunks(chunks, file_id='book'))
    assert loop.translator._provider.generate.await_count == 3
    assert output.read_bytes() == b'[]'
    session = loop.session_manager.get_session(loop._session_id)
    assert session['status'] == 'paused'
    assert session['completed_chunks'] == 0
