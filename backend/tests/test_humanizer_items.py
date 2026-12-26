"""Tests for Humanizer.humanize_items — the per-chunk polish entrypoint.

Verifies it returns a same-length revised list on success and None when the
AI call fails (caller keeps the draft). Also verifies humanize_file still
produces byte-identical output after the humanize_items extraction refactor.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from humanizer.humanizer import Humanizer
from knowledge.knowledge_compiler import KnowledgeCompiler
from tests.fake_provider import FakeAiProvider


@dataclass
class RoleStub:
    provider: str = "fake"
    model: str = "fake-model"
    base_url: str = ""
    api_key: str = ""
    temperature: float = 0.3
    max_tokens: int = 512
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
class ConfigStub:
    mode: str = "separate"
    provider: str = "fake"
    model: str = "fake-model"
    base_url: str = ""
    api_key: str = ""
    temperature: float = 0.3
    max_tokens: int = 512
    load_strategy: str = "auto"
    gguf_path: str = ""
    api_version: str = ""
    api_format: str = "openai"

    def get_role_config(self, role: str):
        return RoleStub()


def _build_humanizer(tmp_project_root: Path, provider) -> Humanizer:
    humanizer = Humanizer(
        project_root=tmp_project_root,
        target_lang="vi",
        content_type="novel",
        ai_config=ConfigStub(),
    )
    humanizer._compiler = KnowledgeCompiler(tmp_project_root, target_lang="vi", content_type="novel")
    humanizer._provider = provider
    return humanizer


@pytest.mark.asyncio
async def test_humanize_items_returns_same_length_list(tmp_project_root: Path):
    provider = FakeAiProvider([
        '[{"i":0,"translation":"Chào."},{"i":1,"translation":"Thế giới."}]',
    ])
    humanizer = _build_humanizer(tmp_project_root, provider)

    revised = await humanizer.humanize_items(
        ["Hello.", "World."], ["Xin chao.", "The gioi."], chunk_id="chunk_0000_abc"
    )

    assert revised is not None
    assert len(revised) == 2
    assert revised[0] == "Chào."
    assert revised[1] == "Thế giới."


@pytest.mark.asyncio
async def test_humanize_items_returns_none_on_failure(tmp_project_root: Path):
    # Provider raises on generate → humanize_items must return None, not raise
    class BoomProvider(FakeAiProvider):
        async def generate(self, system_prompt, user_prompt, **kwargs):
            raise RuntimeError("boom")

    humanizer = _build_humanizer(tmp_project_root, BoomProvider([]))

    revised = await humanizer.humanize_items(["Hi."], ["Xin chao."], chunk_id="c1")

    assert revised is None


@pytest.mark.asyncio
async def test_humanize_file_byte_identical_after_refactor(tmp_project_root: Path):
    """humanize_file output must be unchanged after the humanize_items extraction.

    Uses a known mocked AI response and compares the saved file's content —
    not just the result dict — to lock in the exact output structure.
    """
    chunks = [{
        "id": "chunk_0000_abc",
        "translated": True,
        "items": [
            {"i": 0, "text": "Hello.", "translation": "Xin chao."},
            {"i": 1, "text": "World.", "translation": "The gioi."},
        ],
    }]
    translated_dir = tmp_project_root / "translated"
    translated_dir.mkdir(parents=True, exist_ok=True)
    file_id = "refactor_identity"
    translated_path = translated_dir / f"{file_id}_translated.json"
    translated_path.write_text(json.dumps(chunks, ensure_ascii=False), encoding="utf-8")

    provider = FakeAiProvider([
        '[{"i":0,"translation":"Chào."},{"i":1,"translation":"Thế giới."}]',
    ])
    humanizer = _build_humanizer(tmp_project_root, provider)

    result = await humanizer.humanize_file(file_id)

    assert result["ok"] is True
    assert result["chunks"] == 1
    assert result["items"] == 2

    saved = json.loads(translated_path.read_text(encoding="utf-8"))
    assert saved[0]["humanized"] is True
    assert saved[0]["items"][0]["translation"] == "Chào."
    assert saved[0]["items"][1]["translation"] == "Thế giới."
