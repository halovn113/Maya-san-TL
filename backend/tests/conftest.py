"""
pytest fixtures for the regression harness.

Provides:
  - tmp_project_root: temporary directory with a minimal project skeleton
  - build_compiler: KnowledgeCompiler pre-seeded with terms and characters
  - fake_ai_config: AiConfig pointing at the fake provider
  - Any other shared fixtures test files depend on.
"""

import json
from pathlib import Path
from typing import Generator

import pytest

from knowledge.knowledge_compiler import KnowledgeCompiler


@pytest.fixture(autouse=True)
def isolated_processing_ledger(tmp_path, monkeypatch):
    """Tests must never append duration records to the user's live ledger."""
    from usage import runtime
    monkeypatch.setattr(runtime, "TIME_FILE", tmp_path / "processing_time.jsonl")
    monkeypatch.setattr(runtime, "_latest", {})
    monkeypatch.setattr(runtime, "_active", {})
    monkeypatch.setattr(runtime, "_loaded", False)
    token = runtime._current.set(None)
    yield
    runtime._current.reset(token)


@pytest.fixture(autouse=True)
def isolated_sqlite_db(tmp_path, monkeypatch):
    """Prevent pytest from ever writing test projects into the user's live novelflow.db."""
    from database import connection
    test_db = tmp_path / "test_novelflow.db"
    monkeypatch.setattr(connection, "DB_PATH", test_db)
    if hasattr(connection, "_db"):
        monkeypatch.setattr(connection, "_db", None)
    try:
        from orchestration import project_manager
        if hasattr(project_manager, "_project_manager"):
            monkeypatch.setattr(project_manager, "_project_manager", None)
    except Exception:
        pass
    yield


@pytest.fixture
def tmp_project_root(tmp_path: Path) -> Generator[Path, None, None]:
    """Create a minimal project skeleton on disk for compiler-based tests."""
    root = tmp_path / "test_project"
    root.mkdir(parents=True, exist_ok=True)

    # Project config
    (root / "config.json").write_text(
        json.dumps({
            "name": "Test Project",
            "source_lang": "en",
            "target_lang": "vi",
            "genre": "western_fantasy",
            "content_type": "novel",
            "ai": {"mode": "shared", "provider": "fake"},
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # Create knowledge directory structure
    (root / "knowledge" / "dictionary").mkdir(parents=True, exist_ok=True)
    (root / "knowledge" / "wiki").mkdir(parents=True, exist_ok=True)
    (root / "knowledge" / "summary").mkdir(parents=True, exist_ok=True)
    (root / "knowledge" / "style").mkdir(parents=True, exist_ok=True)
    (root / "knowledge" / "cache" / "translation").mkdir(parents=True, exist_ok=True)
    (root / "knowledge" / "lessons").mkdir(parents=True, exist_ok=True)

    # Default style
    (root / "knowledge" / "style" / "default.json").write_text(
        json.dumps({
            "genre": "western_fantasy",
            "tone": "neutral",
            "source_language": "en",
        }, ensure_ascii=False),
        encoding="utf-8",
    )

    yield root


@pytest.fixture
def build_compiler(tmp_project_root: Path) -> KnowledgeCompiler:
    """Build a KnowledgeCompiler seeded with dictionary and wiki entries."""
    compiler = KnowledgeCompiler(tmp_project_root, target_lang="vi", content_type="novel")

    # Seed dictionary with terms — one LOCKED name
    compiler.dictionary.add_entry(
        source="John", target="John", category="name", locked=True,
    )
    compiler.dictionary.add_entry(
        source="hello", target="chào", category="general",
    )
    compiler.dictionary.add_entry(
        source="world", target="thế giới", category="general",
    )

    # Seed wiki with 2 characters
    compiler.wiki.add_entry(
        category="character", name="John", role="protagonist",
        speech_pattern="speaks formally", voice_profile="calm and measured",
        self_term="I", address_default="you",
    )
    compiler.wiki.add_entry(
        category="character", name="Alice", role="sidekick",
        speech_pattern="speaks casually", voice_profile="cheerful",
        self_term="I", address_default="you",
    )

    return compiler


# Minimal AiConfig stub for tests that need it
@pytest.fixture
def fake_ai_config():
    """Return a minimal AiConfig dict that tests can use to construct objects."""
    from dataclasses import dataclass, field

    @dataclass
    class RoleConfigStub:
        provider: str = "fake"
        model: str = "fake-model"
        base_url: str = ""
        api_key: str = ""
        temperature: float = 0.3
        max_tokens: int = 2048
        gguf_path: str = ""
        api_version: str = ""
        api_format: str = "openai"
        enable_thinking: bool = False
        reasoning_effort: str = ""
        top_p: float = 1.0
        top_k: int = 0
        repeat_penalty: float = 1.0
        min_p: float = 0.0
        presence_penalty: float = 0.0
        frequency_penalty: float = 0.0
        seed: int = 0
        stop: list[str] = field(default_factory=list)
        n_ctx: int = 4096
        n_gpu_layers: int = 0
        n_threads: int = 4

    @dataclass
    class AiConfigStub:
        mode: str = "shared"
        provider: str = "fake"
        model: str = "fake-model"
        base_url: str = ""
        api_key: str = ""
        temperature: float = 0.3
        max_tokens: int = 2048
        load_strategy: str = "auto"
        gguf_path: str = ""
        api_version: str = ""
        api_format: str = "openai"

        def get_role_config(self, role: str):
            return RoleConfigStub()

    return AiConfigStub()
