"""
Console endpoints — the front-desk control chatbot.

POST /projects/{id}/console/chat     {message}            -> {reply, action, result, needs_confirm, proposed}
POST /projects/{id}/console/execute  {action, params}     -> {reply, action, result}   (run a confirmed action)
POST /projects/{id}/console/undo     {action_id}          -> {ok, message}
GET  /projects/{id}/console/log      ?limit=50            -> {entries}
"""

import json
import logging
import httpx
from pathlib import Path
from fastapi import APIRouter, HTTPException

logger = logging.getLogger("novelflow.api.console")
router = APIRouter(prefix="", tags=["console"])


def _load_ai_config(root: Path):
    from orchestration.global_config import load_project_config
    return load_project_config(root, strict=True)


async def _service(project_id: str):
    from orchestration.project_manager import get_project_manager
    from console import ConsoleService
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    root = Path(project["root_path"])
    try:
        service = ConsoleService(root, _load_ai_config(root))
    except ValueError as error:
        raise HTTPException(status_code=400, detail='Invalid assistant AI configuration; check provider settings') from error
    service.project_id = project_id
    return service


def _file_context(root: Path, file_id):
    if file_id is None:
        return None
    from orchestration.translation_revision import safe_id, output_path
    from orchestration.import_service import get_import_service
    try:
        safe_id(file_id)
        source = get_import_service().load_chunks(root, file_id)
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail='Invalid selected file') from None
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail='Selected file is not in this project') from None
    chunks = source.get('chunks', [])
    draft = []
    path = output_path(root, file_id)
    if path.exists():
        from translation.improvement import normalize
        draft = normalize(json.loads(path.read_text(encoding='utf-8')))
    return {'file_id': file_id, 'filename': source.get('source_document', {}).get('filename', file_id),
            'total_chunks': len(chunks), 'scope': 'Read-only file context; knowledge edits remain project-wide. Direct translation/file rewriting is not supported by this console.',
            'source_excerpt': [item.get('text', '')[:800] for chunk in chunks[:1] for item in chunk.get('items', [])[:3]],
            'draft_excerpt': [item.get('translation', '')[:800] for chunk in draft[:1] for item in chunk.get('items', [])[:3]]}


def _provider_error(error, config):
    if isinstance(error, httpx.HTTPStatusError):
        return HTTPException(status_code=502, detail=f'Assistant provider rejected request (HTTP {error.response.status_code}); check AI Providers')
    if isinstance(error, httpx.TransportError):
        local = config.get_role_config('assistant').is_local
        return HTTPException(status_code=503, detail='Assistant local engine is unavailable; start the engine or choose a cloud provider' if local else 'Cannot connect to assistant provider; check network and AI Providers')
    return HTTPException(status_code=500, detail='Assistant request failed; check AI Providers and try again')


@router.get('/projects/{project_id}/console/config')
async def console_config(project_id: str):
    service = await _service(project_id)
    role = service.ai_config.get_role_config('assistant')
    return {'provider': role.provider, 'model': role.model, 'is_local': role.is_local}


@router.post("/projects/{project_id}/console/chat")
async def console_chat(project_id: str, data: dict):
    message = (data or {}).get('message', '')
    if not isinstance(message, str) or not message.strip() or len(message) > 20000:
        raise HTTPException(status_code=400, detail="message required")
    svc = await _service(project_id)
    context = _file_context(svc.root, data.get('file_id'))
    from usage.meter import UsageMeter
    try:
        with UsageMeter.scope(project_id, data.get('file_id') or '', 'assistant'):
            return await svc.chat(message.strip(), file_context=context)
    except HTTPException:
        raise
    except Exception as error:
        logger.warning('Console chat failed: %s', type(error).__name__)
        raise _provider_error(error, svc.ai_config) from None


@router.post("/projects/{project_id}/console/execute")
async def console_execute(project_id: str, data: dict):
    action = (data or {}).get("action")
    if not action:
        raise HTTPException(status_code=400, detail="action required")
    svc = await _service(project_id)
    svc.registry.file_context = _file_context(svc.root, data.get('file_id'))
    from usage.meter import UsageMeter
    try:
        with UsageMeter.scope(project_id, data.get('file_id') or '', 'assistant'):
            return await svc.execute(action, (data or {}).get('params') or {})
    except HTTPException:
        raise
    except Exception as error:
        logger.warning('Console execute failed: %s', type(error).__name__)
        raise _provider_error(error, svc.ai_config) from None


@router.post("/projects/{project_id}/console/undo")
async def console_undo(project_id: str, data: dict):
    action_id = (data or {}).get("action_id")
    if not action_id:
        raise HTTPException(status_code=400, detail="action_id required")
    svc = await _service(project_id)
    from api.translation import _assert_project_idle
    _assert_project_idle(project_id)
    return svc.undo(action_id)


@router.get("/projects/{project_id}/console/log")
async def console_log(project_id: str, limit: int = 50):
    svc = await _service(project_id)
    return {"entries": svc.history(limit)}
