"""Project AI config resolution must match AI Ready and Translate All."""

import json


def test_project_without_override_uses_global_config(tmp_path, monkeypatch):
    from orchestration import global_config

    project_root = tmp_path / "project"
    project_root.mkdir()
    (project_root / "config.json").write_text(json.dumps({"name": "test"}), encoding="utf-8")
    global_path = tmp_path / "ai_config.json"
    global_path.write_text(json.dumps({
        "mode": "shared",
        "provider": "deepseek",
        "model": "deepseek-chat",
        "base_url": "https://api.deepseek.com/v1",
    }), encoding="utf-8")
    monkeypatch.setattr(global_config, "CONFIG_PATH", global_path)

    resolved = global_config.load_project_config(project_root)

    assert resolved.provider == "deepseek"
    assert resolved.model == "deepseek-chat"


def test_project_override_wins_over_global_config(tmp_path, monkeypatch):
    from orchestration import global_config

    project_root = tmp_path / "project"
    project_root.mkdir()
    (project_root / "config.json").write_text(json.dumps({
        "ai": {"mode": "shared", "provider": "openai", "model": "gpt-4o-mini"},
    }), encoding="utf-8")
    global_path = tmp_path / "ai_config.json"
    global_path.write_text(json.dumps({
        "mode": "shared", "provider": "deepseek", "model": "deepseek-chat",
    }), encoding="utf-8")
    monkeypatch.setattr(global_config, "CONFIG_PATH", global_path)

    resolved = global_config.load_project_config(project_root)

    assert resolved.provider == "openai"
    assert resolved.model == "gpt-4o-mini"


def test_cached_director_refreshes_when_global_config_changes(tmp_path, monkeypatch):
    from api import director
    from director import orchestrator
    from orchestration import global_config

    class FakeOrchestrator:
        def __init__(self, ai_config, **kwargs):
            self.config = ai_config

    monkeypatch.setattr(orchestrator, "DirectorOrchestrator", FakeOrchestrator)
    project_root = tmp_path / "project"
    project_root.mkdir()
    (project_root / "config.json").write_text(json.dumps({"name": "test"}), encoding="utf-8")
    global_path = tmp_path / "ai_config.json"
    global_path.write_text(json.dumps({
        "mode": "shared", "provider": "deepseek", "model": "deepseek-chat",
    }), encoding="utf-8")
    monkeypatch.setattr(global_config, "CONFIG_PATH", global_path)
    project = {"id": "p1", "root_path": str(project_root), "target_lang": "vi"}
    director._orchestrators.pop("p1", None)

    try:
        first = director._get_orchestrator(project)
        global_path.write_text(json.dumps({
            "mode": "shared", "provider": "openai", "model": "gpt-4o-mini",
        }), encoding="utf-8")

        second = director._get_orchestrator(project)

        assert second is not first
        assert second.config.provider == "openai"
        assert second.config.model == "gpt-4o-mini"
    finally:
        director._orchestrators.pop("p1", None)
