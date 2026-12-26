"""Regression tests for bounded Translate All auto-bootstrap."""

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock

from director.ai_provider import AiConfig


def _seed_empty_project(root: Path, ai: dict | None = None) -> None:
    for directory in (
        "dictionary", "wiki", "summary", "style", "cache/translation", "lessons",
    ):
        (root / "knowledge" / directory).mkdir(parents=True, exist_ok=True)
    (root / "translated").mkdir(exist_ok=True)
    (root / "sessions").mkdir(exist_ok=True)
    (root / "config.json").write_text(
        json.dumps({
            "name": "test",
            "source_lang": "en",
            "target_lang": "vi",
            "ai": ai or {"mode": "shared", "provider": "deepseek", "model": "deepseek-chat"},
        }),
        encoding="utf-8",
    )


class _Pipeline:
    def __init__(self, ai_config: AiConfig):
        self.ai_config = ai_config
        self.was_paused = False
        self.translate_chunks = AsyncMock(return_value={
            "session_id": "",
            "completed_chunks": 1,
            "failed_chunks": 0,
        })


async def _never_returns(*args, **kwargs):
    await asyncio.Event().wait()


def test_auto_bootstrap_timeout_continues_to_translation(tmp_path, monkeypatch):
    from api import translation
    from director.bootstrap import BootstrapAnalyzer

    root = tmp_path / "project"
    root.mkdir()
    _seed_empty_project(root)
    pipeline = _Pipeline(AiConfig.from_dict({
        "mode": "shared",
        "provider": "deepseek",
        "model": "deepseek-chat",
        "enable_thinking": False,
    }))
    progress = []

    monkeypatch.setattr(translation, "AUTO_BOOTSTRAP_TIMEOUT_SECONDS", 0.01)
    monkeypatch.setattr(BootstrapAnalyzer, "run", _never_returns)

    result = asyncio.run(translation._translate_one_file(
        project={"id": "p1", "root_path": str(root), "source_lang": "en"},
        file_id="book",
        chunks=[{"id": "c1", "items": [{"text": "Hello"}]}],
        content_type="novel",
        target_lang="vi",
        enable_delta=False,
        enable_humanize=False,
        rule_id="",
        chapter_indices=[],
        pipeline=pipeline,
        update_progress=lambda *args: progress.append(args),
    ))

    pipeline.translate_chunks.assert_awaited_once()
    assert result["completed_chunks"] == 1


def test_bootstrap_reports_each_ai_phase(tmp_path, monkeypatch):
    from director.bootstrap import BootstrapAnalyzer

    root = tmp_path / "project"
    root.mkdir()
    _seed_empty_project(root)
    analyzer = BootstrapAnalyzer(root, AiConfig(), target_lang="vi")
    analyzer._identify_style = AsyncMock(return_value={})
    analyzer._extract_terms = AsyncMock(return_value=[])
    analyzer._extract_wiki_entities = AsyncMock(return_value={})
    steps = []

    asyncio.run(analyzer.run("Hello", on_progress=steps.append))

    assert steps == [
        "Analyzing style (1/3)",
        "Extracting terms (2/3)",
        "Extracting entities (3/3)",
    ]


def test_auto_bootstrap_uses_tiered_config_and_restores_usage_role(tmp_path, monkeypatch):
    from api import translation
    from director.bootstrap import BootstrapAnalyzer
    from usage.meter import UsageMeter

    root = tmp_path / "project"
    root.mkdir()
    _seed_empty_project(root)
    ai_config = AiConfig.from_dict({
        "mode": "shared",
        "provider": "deepseek",
        "model": "deepseek-chat",
        "enable_thinking": False,
    })
    pipeline = _Pipeline(ai_config)
    seen = {}

    async def fake_run(self, source_text, on_progress=None):
        seen["config"] = self.ai_config
        seen["context"] = UsageMeter.get_context()
        return None

    async def fake_translate(**kwargs):
        seen["translation_context"] = UsageMeter.get_context()
        return {"session_id": "", "completed_chunks": 1, "failed_chunks": 0}

    pipeline.translate_chunks.side_effect = fake_translate
    monkeypatch.setattr(BootstrapAnalyzer, "run", fake_run)

    asyncio.run(translation._translate_one_file(
        project={"id": "p1", "root_path": str(root), "source_lang": "en"},
        file_id="book",
        chunks=[{"id": "c1", "items": [{"text": "Hello"}]}],
        content_type="novel",
        target_lang="vi",
        enable_delta=False,
        enable_humanize=False,
        rule_id="",
        chapter_indices=[],
        pipeline=pipeline,
    ))

    assert seen["config"] is ai_config
    assert seen["config"].get_role_config("director").enable_thinking is False
    assert seen["context"] == {"project_id": "p1", "file_id": "book", "role": "director"}
    assert seen["translation_context"] == {"project_id": "p1", "file_id": "book", "role": "translator"}


def test_cached_pipeline_refreshes_for_ai_config_change_only_when_idle(tmp_path):
    from api import translation

    root = tmp_path / "project"
    root.mkdir()
    _seed_empty_project(root)
    project = {
        "id": "p1",
        "root_path": str(root),
        "source_lang": "en",
        "target_lang": "vi",
    }
    translation._pipelines.pop("p1", None)
    try:
        first = translation._get_or_create_pipeline(project, tier="balanced")
        assert first.ai_config.get_role_config("director").enable_thinking is False

        config = json.loads((root / "config.json").read_text(encoding="utf-8"))
        config["ai"]["model"] = "deepseek-reasoner"
        (root / "config.json").write_text(json.dumps(config), encoding="utf-8")

        second = translation._get_or_create_pipeline(project, tier="balanced")
        assert second is not first

        second._running = True
        config["ai"]["model"] = "deepseek-next"
        (root / "config.json").write_text(json.dumps(config), encoding="utf-8")

        assert translation._get_or_create_pipeline(project, tier="balanced") is second
    finally:
        translation._pipelines.pop("p1", None)
