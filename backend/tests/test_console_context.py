"""Assistant config/file context regression; no network or real project writes."""
import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import HTTPException

from api import console
from console.console_service import ConsoleService
from director.ai_provider import AiConfig


def project(root):
    (root / 'source').mkdir()
    (root / 'config.json').write_text('{"target_lang":"vi"}', encoding='utf-8')
    (root / 'source/book_chunks.json').write_text(json.dumps({'source_document': {'filename': 'book.txt'}, 'chunks': [{'items': [{'text': 'Hello ' * 1000}]}]}), encoding='utf-8')


def test_console_resolves_global_override_and_invalid_config(tmp_path, monkeypatch):
    from orchestration import global_config
    path = tmp_path / 'global.json'
    path.write_text('{"provider":"deepseek","model":"test-model"}', encoding='utf-8')
    monkeypatch.setattr(global_config, 'CONFIG_PATH', path)
    project(tmp_path)
    assert console._load_ai_config(tmp_path).provider == 'deepseek'
    (tmp_path / 'config.json').write_text('{"ai":{"provider":"openai","model":"override"}}', encoding='utf-8')
    assert console._load_ai_config(tmp_path).model == 'override'
    (tmp_path / 'config.json').write_text('{"ai":{"temperature":"bad"}}', encoding='utf-8')
    with pytest.raises(ValueError, match='Invalid project'):
        console._load_ai_config(tmp_path)


def test_file_context_is_bounded_and_project_scoped(tmp_path):
    project(tmp_path)
    context = console._file_context(tmp_path, 'book')
    assert context['filename'] == 'book.txt' and len(context['source_excerpt'][0]) == 800
    assert console._file_context(tmp_path, None) is None
    for bad in ['../book', '/etc/passwd', 42]:
        with pytest.raises(HTTPException) as exc:
            console._file_context(tmp_path, bad)
        assert exc.value.status_code == 400
    with pytest.raises(HTTPException) as exc:
        console._file_context(tmp_path, 'other')
    assert exc.value.status_code == 404


def test_assistant_closes_provider_and_receives_file_context(tmp_path, monkeypatch):
    import director.ai_provider as provider_module
    project(tmp_path)
    provider = AsyncMock()
    provider.generate.return_value = '{"action":null,"reply":"Ready"}'
    monkeypatch.setattr(provider_module, 'create_provider_from_role', lambda *_: provider)
    svc = ConsoleService(tmp_path, AiConfig())
    result = asyncio.run(svc.chat('Explain this file', console._file_context(tmp_path, 'book')))
    assert result['reply'] == 'Ready'
    payload = json.loads(provider.generate.call_args.kwargs['user_prompt'])
    assert payload['selected_file']['file_id'] == 'book'
    assert 'read-only' in provider.generate.call_args.kwargs['system_prompt']
    provider.close.assert_awaited_once()
    provider.generate.side_effect = RuntimeError('private details')
    with pytest.raises(RuntimeError):
        asyncio.run(svc.chat('Hello'))
    assert provider.close.await_count == 2


def test_mutations_blocked_during_review(tmp_path):
    from api.translation import _file_actions
    svc = ConsoleService(tmp_path, AiConfig())
    svc.project_id = 'console-busy'
    _file_actions[svc.project_id] = 'task'
    try:
        with pytest.raises(HTTPException) as exc:
            asyncio.run(svc.execute('add_term', {'source': 'name', 'target': 'tên'}))
        assert exc.value.status_code == 409
        result = asyncio.run(svc.execute('show_stats', {}))
        assert result['result']['ok']
    finally:
        _file_actions.pop(svc.project_id, None)


def test_confirmed_action_revalidates_selected_file(tmp_path, monkeypatch):
    from orchestration import project_manager
    project(tmp_path)
    manager = AsyncMock()
    manager.get_project.return_value = {'id': 'console-confirm', 'root_path': str(tmp_path)}
    monkeypatch.setattr(project_manager, 'get_project_manager', AsyncMock(return_value=manager))
    monkeypatch.setattr(console, '_load_ai_config', lambda *_: AiConfig())
    (tmp_path / 'source/book_chunks.json').unlink()
    with pytest.raises(HTTPException) as exc:
        asyncio.run(console.console_execute('console-confirm', {'action': 'add_term', 'params': {'source': 'name', 'target': 'tên'}, 'file_id': 'book'}))
    assert exc.value.status_code == 404
    assert not (tmp_path / 'knowledge/dictionary/entries.json').exists()


def test_api_usage_attribution_and_safe_connection_error(tmp_path, monkeypatch):
    from orchestration import project_manager
    import director.ai_provider as provider_module
    from usage.meter import UsageMeter
    project(tmp_path)
    manager = AsyncMock()
    manager.get_project.return_value = {'id': 'console-test', 'root_path': str(tmp_path)}
    monkeypatch.setattr(project_manager, 'get_project_manager', AsyncMock(return_value=manager))
    monkeypatch.setattr(console, '_load_ai_config', lambda *_: AiConfig())
    provider = AsyncMock()

    async def fail(**kwargs):
        assert UsageMeter.get_context() == {'project_id': 'console-test', 'file_id': 'book', 'role': 'assistant'}
        raise httpx.ConnectError('private-url-key')

    provider.generate.side_effect = fail
    monkeypatch.setattr(provider_module, 'create_provider_from_role', lambda *_: provider)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(console.console_chat('console-test', {'message': 'Hello', 'file_id': 'book'}))
    assert exc.value.status_code == 503 and 'local engine' in exc.value.detail
    assert 'private-url-key' not in exc.value.detail
    provider.close.assert_awaited_once()
    config = asyncio.run(console.console_config('console-test'))
    assert set(config) == {'provider', 'model', 'is_local'}
