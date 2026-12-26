"""Opt-in full-source story analysis; never automatically edits translations."""
import asyncio
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from knowledge import story_bible as story

router = APIRouter(tags=['story'])
_tasks = {}


class StoryStart(BaseModel):
    preview_token: str
    confirmed: bool = False
    retry_failed: bool = False


class StoryConfirm(BaseModel):
    run_id: str
    memory_snapshot: str
    selections: list[dict] = Field(default_factory=list, max_length=200)


async def _context(project_id, file_id):
    from orchestration.project_manager import get_project_manager
    from orchestration.translation_revision import safe_id
    from orchestration.global_config import load_project_config
    project = await (await get_project_manager()).get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail='Project not found')
    try:
        safe_id(file_id)
        root = Path(project['root_path'])
        config = load_project_config(root, strict=True)
        return root, project.get('target_lang') or 'vi', config
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail='Invalid file ID or AI configuration') from None


@router.get('/projects/{project_id}/story/{file_id}')
async def story_preview(project_id: str, file_id: str, retry_failed: bool = False):
    root, target, config = await _context(project_id, file_id)
    try:
        result = story.preview(root, file_id, target, config, retry_failed)
        result['active'] = (project_id, file_id) in _tasks
        # A crashed session left running on disk, not a live worker.
        if result['report'] and result['report']['status'] == 'running' and not result['active']:
            result['report'] = {**result['report'], 'status': 'paused'}
        return result
    except (ValueError, OSError):
        raise HTTPException(status_code=400, detail='Source or story report unavailable; verify the imported file') from None


@router.post('/projects/{project_id}/story/{file_id}/start')
async def story_start(project_id: str, file_id: str, data: StoryStart):
    from api.translation import _assert_project_idle, _create_task_id, _task_status
    from usage.meter import UsageMeter
    from usage.runtime import processing_scope
    root, target, config = await _context(project_id, file_id)
    _assert_project_idle(project_id)
    try:
        info = story.preview(root, file_id, target, config, data.retry_failed)
    except (ValueError, OSError):
        raise HTTPException(status_code=400, detail='Cannot analyze this source file') from None
    if not data.confirmed or data.preview_token != info['preview_token']:
        raise HTTPException(status_code=409, detail='Preview the token estimate and confirm before starting')
    if info['report'] and info['report']['status'] == 'completed' and not (data.retry_failed and info['report']['failures']):
        return {'cached': True, 'run_id': info['run_id']}
    task_id = _create_task_id()
    _task_status[task_id] = {'project_id': project_id, 'status': 'running', 'phase': 'story_analysis',
                             'progress': info['completed_batches'], 'total': info['total_batches']}

    async def run():
        try:
            with UsageMeter.scope(project_id, file_id, 'director'):
                async with processing_scope(project_id, file_id, 'story_analysis'):
                    def progress(done, total):
                        _task_status[task_id].update(progress=done, total=total)
                    await story.extract(root, file_id, target, config, info['run_id'], progress, data.retry_failed)
            _task_status[task_id]['status'] = 'completed'
        except asyncio.CancelledError:
            _task_status[task_id]['status'] = 'paused'
        except Exception:
            _task_status[task_id].update(status='failed', error='Story analysis paused; check AI Providers and resume')
        finally:
            _tasks.pop((project_id, file_id), None)

    task = asyncio.create_task(run())
    _tasks[(project_id, file_id)] = task

    def finished(done):
        # Cancellation before the coroutine starts must release the project lock too.
        if done.cancelled() and _task_status[task_id]['status'] == 'running':
            _task_status[task_id]['status'] = 'paused'
        if _tasks.get((project_id, file_id)) is done:
            _tasks.pop((project_id, file_id), None)

    task.add_done_callback(finished)
    return {'cached': False, 'run_id': info['run_id'], 'task_id': task_id}


@router.post('/projects/{project_id}/story/{file_id}/pause')
async def story_pause(project_id: str, file_id: str):
    await _context(project_id, file_id)
    task = _tasks.get((project_id, file_id))
    if task:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    return {'paused': True}


@router.post('/projects/{project_id}/story/{file_id}/confirm')
async def story_confirm(project_id: str, file_id: str, data: StoryConfirm):
    from api.translation import _assert_project_idle
    root, target, _ = await _context(project_id, file_id)
    _assert_project_idle(project_id)
    try:
        return story.confirm(root, file_id, target, data.run_id, data.memory_snapshot, data.selections)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except OSError:
        raise HTTPException(status_code=409, detail='Cannot save story knowledge; verify project access and reload') from None
