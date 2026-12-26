"""Deterministic timing checks: no real waiting, no provider calls."""
import asyncio
import json

import pytest

from usage import runtime


@pytest.fixture(autouse=True)
def isolated_time(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime, 'TIME_FILE', tmp_path / 'processing.jsonl')
    monkeypatch.setattr(runtime, '_latest', {})
    monkeypatch.setattr(runtime, '_active', {})
    monkeypatch.setattr(runtime, '_loaded', False)
    clock = [100.0]
    monkeypatch.setattr(runtime.time, 'monotonic', lambda: clock[0])
    token = runtime._current.set(None)
    yield clock
    runtime._current.reset(token)


def test_nested_parallel_children_only_count_outer_interval(isolated_time):
    clock = isolated_time
    async def child():
        async with runtime.processing_scope('p1', 'a', 'child'):
            await asyncio.sleep(0)
    async def run():
        async with runtime.processing_scope('p1', 'a', 'translate'):
            clock[0] += 2
            await asyncio.gather(child(), child())
            clock[0] += 3
            result = runtime.summary('p1')
            assert result['elapsed_ms'] == 5000
            assert result['active_runs'] == 1 and result['run_count'] == 1
    asyncio.run(run())
    result = runtime.summary('p1')
    assert result['elapsed_ms'] == 5000 and result['active_runs'] == 0
    assert len(runtime.TIME_FILE.read_text().splitlines()) == 2


def test_resume_excludes_idle_and_failures_still_count(isolated_time):
    clock = isolated_time
    async def run():
        async with runtime.processing_scope('p1', 'a'):
            clock[0] += 4
        clock[0] += 500  # pause/approval wait, not processing
        with pytest.raises(ValueError):
            async with runtime.processing_scope('p1', 'a', 'improve'):
                clock[0] += 3
                raise ValueError('expected')
    asyncio.run(run())
    result = runtime.summary('p1')
    assert result['elapsed_ms'] == 7000 and result['run_count'] == 2
    assert result['by_file']['a']['elapsed_ms'] == 7000
    assert any(record['status'] == 'failed' for record in runtime._latest.values())


def test_cancel_cleans_heartbeat_and_context(isolated_time):
    async def run():
        with pytest.raises(asyncio.CancelledError):
            async with runtime.processing_scope('p1', 'a'):
                isolated_time[0] += 1
                raise asyncio.CancelledError()
        assert runtime._current.get() is None
        assert not runtime._active
    asyncio.run(run())
    assert runtime.summary('p1')['elapsed_ms'] == 1000
    assert next(iter(runtime._latest.values()))['status'] == 'cancelled'


def test_latest_snapshot_restart_does_not_count_downtime(isolated_time):
    records = [{'run_id': 'r1', 'project_id': 'p1', 'file_id': 'a', 'status': 'running', 'started_at': '2026-11-29T01:00:00Z', 'elapsed_ms': value} for value in (0, 10000, 20000)]
    runtime.TIME_FILE.write_text('\n'.join(json.dumps(record) for record in records) + '\nmalformed\n')
    isolated_time[0] += 90000
    result = runtime.summary('p1')
    assert result['elapsed_ms'] == 20000 and result['run_count'] == 1
    assert result['interrupted_runs'] == 1 and result['active_runs'] == 0


def test_files_projects_and_unassigned_reconcile(isolated_time):
    async def run():
        for project, file_id, seconds in [('p1', 'a', 2), ('p1', 'b', 3), ('p1', '', 1), ('p2', 'a', 10)]:
            async with runtime.processing_scope(project, file_id):
                isolated_time[0] += seconds
    asyncio.run(run())
    result = runtime.summary('p1')
    assert result['elapsed_ms'] == 6000
    assert result['elapsed_ms'] == sum(value['elapsed_ms'] for value in result['by_file'].values()) + result['unassigned']['elapsed_ms']
    assert runtime.summary('p2')['elapsed_ms'] == 10000
    assert runtime.summary('unknown')['run_count'] == 0
    assert runtime.summary('unknown')['tracking_started_at'] is None


def test_timing_api_does_not_change_token_counts_or_reset_time(isolated_time, monkeypatch, tmp_path):
    from api.usage import get_usage_summary
    from usage import meter
    monkeypatch.setattr(meter, 'USAGE_FILE', tmp_path / 'tokens.jsonl')
    monkeypatch.setattr(meter, '_events', [])
    monkeypatch.setattr(meter, '_loaded', True)
    async def run():
        async with runtime.processing_scope('p1', 'mt-file'):
            isolated_time[0] += 5
        result = await get_usage_summary('p1')
        assert result['event_count'] == 0
        assert result['total_cost'] == 0
        assert result['timing']['by_file']['mt-file']['elapsed_ms'] == 5000
        meter.UsageMeter.reset('p1')
        assert (await get_usage_summary('p1'))['timing']['elapsed_ms'] == 5000
    asyncio.run(run())


def test_decorated_file_action_stops_at_approval(isolated_time):
    class Request:
        file_id = 'book'
    @runtime.track_processing
    async def action(project, data):
        isolated_time[0] += 8
        return {'status': 'awaiting_approval'}
    asyncio.run(action({'id': 'p1'}, Request()))
    isolated_time[0] += 10000
    result = runtime.summary('p1')
    assert result['by_file']['book']['elapsed_ms'] == 8000
    assert result['active_runs'] == 0
