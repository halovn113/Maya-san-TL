"""Offline usage ledger, attribution, and historical price regression checks."""

import asyncio
import json

import pytest

from usage import meter, pricing
from usage.meter import UsageMeter, track_usage


@pytest.fixture(autouse=True)
def isolated_usage(tmp_path, monkeypatch):
    monkeypatch.setattr(meter, "USAGE_FILE", tmp_path / "usage.jsonl")
    monkeypatch.setattr(meter, "_events", [])
    monkeypatch.setattr(meter, "_loaded", False)
    monkeypatch.setattr(pricing, "_fetched_loaded", True)
    monkeypatch.setattr(pricing, "_fetched_prices", {})
    monkeypatch.setattr(pricing, "_lookup_cache", {})
    monkeypatch.setattr(pricing, "_user_overrides", {})
    token = meter._ctx_var.set({})
    yield
    meter._ctx_var.reset(token)


def record(**kwargs):
    kwargs.setdefault("project_id", "p1")
    return UsageMeter.record(model="deepseek-chat", input_tokens=1000, output_tokens=100, **kwargs)


def test_mixed_providers_measured_estimated_and_file_totals():
    record(file_id="a", provider="deepseek", is_local=False, cache_tokens=200)
    record(file_id="a", provider="ollama", is_local=True)
    record(file_id="b", provider="deepseek", is_local=False, estimated=True)
    record()  # historical provider/file unavailable
    summary = UsageMeter.summary("p1")
    assert not summary["is_local"]
    assert summary["breakdown"]["cloud"]["input_tokens"] == 1000
    assert summary["breakdown"]["cloud"]["estimated_input_tokens"] == 1000
    assert summary["breakdown"]["local"]["input_tokens"] == 1000
    assert summary["breakdown"]["local"]["cost"] == 0
    assert summary["unassigned"]["unknown"]["event_count"] == 1
    for kind in ("local", "cloud", "unknown"):
        for field in ("input_tokens", "output_tokens", "event_count", "estimated_input_tokens"):
            assert summary["breakdown"][kind][field] == summary["unassigned"][kind][field] + sum(group[kind][field] for group in summary["by_file"].values())
    assert summary["total_input_tokens"] == 4000
    assert summary["total_cache_tokens"] == 200


def test_prices_are_snapshots_and_cache_input_is_not_double_billed():
    event = record(provider="deepseek", is_local=False, cache_tokens=200)
    expected = pricing.cost("deepseek-chat", 800, 100, 200)
    assert event["cost"] == expected
    pricing.set_user_overrides({"deepseek-chat": {"in": 999, "out": 999, "cache": 999}})
    assert UsageMeter.summary("p1")["total_cost"] == expected
    assert UsageMeter.history()[0]["cost"] == expected


def test_record_before_first_read_does_not_duplicate_and_old_log_is_unassigned():
    old = {"model": "old", "project_id": "p1", "input_tokens": 10, "output_tokens": 3, "cost": 0.5}
    meter.USAGE_FILE.write_text(json.dumps(old) + "\n", encoding="utf-8")
    record(provider="ollama", is_local=True)
    summary = UsageMeter.summary("p1")
    assert summary["event_count"] == 2
    assert summary["unassigned"]["unknown"]["input_tokens"] == 10
    assert summary["total_cost"] == 0.5
    assert len(meter.USAGE_FILE.read_text().splitlines()) == 2


def test_unknown_cloud_price_is_not_free_local_is_not_priced_by_model():
    UsageMeter.record(model="unlisted-xyz-987", input_tokens=10, output_tokens=3, is_local=False)
    record(provider="ollama", is_local=True)
    summary = UsageMeter.summary()
    assert summary["breakdown"]["cloud"]["unpriced_count"] == 1
    assert summary["breakdown"]["local"]["cost"] == 0
    assert not summary["is_local"]


def test_context_concurrency_nested_role_error_and_cancellation():
    @track_usage
    async def translate(project, file_id):
        UsageMeter.set_context(role="director")
        await asyncio.sleep(0)
        record(project_id=project["id"])
        UsageMeter.set_context(role="translator")
        await asyncio.sleep(0)
        record(project_id=project["id"])

    @track_usage
    async def fails(project, file_id):
        raise ValueError("expected")

    @track_usage
    async def cancels(project, file_id):
        raise asyncio.CancelledError()

    async def check():
        UsageMeter.set_context(project_id="outer", file_id="outer-file", role="assistant")
        await asyncio.gather(translate({"id": "p1"}, "a"), translate({"id": "p2"}, "b"))
        with pytest.raises(ValueError):
            await fails({"id": "p1"}, "c")
        with pytest.raises(asyncio.CancelledError):
            await cancels({"id": "p1"}, "c")
        assert UsageMeter.get_context() == {"project_id": "outer", "file_id": "outer-file", "role": "assistant"}
    asyncio.run(check())
    assert set(UsageMeter.summary("p1")["by_file"]) == {"a"}
    assert set(UsageMeter.summary("p2")["by_file"]) == {"b"}
    assert {event["role"] for event in UsageMeter.history()} == {"director", "translator"}


def test_provider_counter_normalization_and_zero_usage():
    from director.ai_provider import RoleConfig, _record_usage
    cloud = RoleConfig(provider="deepseek", model="deepseek-chat")
    _record_usage(cloud.model, {"usage": {"prompt_tokens": 1000, "completion_tokens": 50,
                                         "prompt_tokens_details": {"cached_tokens": 200}}}, "", "", "", cloud)
    _record_usage(cloud.model, {"usage": {"input_tokens": 100, "output_tokens": 10,
                                         "cache_read_input_tokens": 200, "cache_creation_input_tokens": 50}}, "", "", "", cloud)
    _record_usage(cloud.model, {"usage": {"prompt_tokens": 0, "completion_tokens": 0}}, "long prompt", "long input", "output", cloud)
    _record_usage(cloud.model, {}, "prompt", "input", "output", cloud)
    events = UsageMeter.history()
    assert events[0]["estimated"]
    assert events[1]["input_tokens"] == 0 and not events[1]["estimated"]
    assert events[2]["input_tokens"] == 350 and events[2]["pricing_status"] == "fallback"
    assert events[3]["input_tokens"] == 1000 and events[3]["cache_tokens"] == 200


def test_custom_endpoint_is_unknown_not_automatically_local():
    from director.ai_provider import RoleConfig, _record_usage
    config = RoleConfig(provider="custom", model="deepseek-chat", base_url="https://gateway.example/v1")
    _record_usage(config.model, {"usage": {"prompt_tokens": 10, "completion_tokens": 2}}, "", "", "", config)
    assert UsageMeter.history()[0]["is_local"] is None
    assert UsageMeter.summary()["breakdown"]["unknown"]["event_count"] == 1


def test_summary_endpoint_uses_history_not_current_provider():
    from api.usage import get_usage_summary
    record(is_local=False, provider="deepseek")
    record(is_local=True, provider="ollama")
    result = asyncio.run(get_usage_summary("p1"))
    assert result["event_count"] == 2
    assert not result["is_local"]
