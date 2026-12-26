"""Tests for S2 — Humanizer skips chunks that were already humanized in a prior run.

Uses FakeAiProvider that records call count to verify the LLM is NOT called
for already-humanized chunks (chunk["humanized"]==True), and IS called for
chunks that have not been humanized yet (even if model=="cache").
"""

import json
from pathlib import Path

import pytest

from humanizer.humanizer import Humanizer
from knowledge.knowledge_compiler import KnowledgeCompiler
from tests.fake_provider import FakeAiProvider


def _build_humanized_chunk(chunk_id: str, texts: list[str],
                            translations: list[str]) -> dict:
    """Build a chunk already marked as humanized (chunk['humanized']==True)."""
    return {
        "id": chunk_id,
        "translated": True,
        "humanized": True,
        "items": [
            {"i": i, "text": texts[i],
             "translation": translations[i], "model": "cache"}
            for i in range(len(texts))
        ],
    }


def _build_unhumanized_chunk(chunk_id: str, texts: list[str],
                              translations: list[str]) -> dict:
    """Build a chunk translated but NOT yet humanized.

    Deliberately uses model='cache' on all items to prove that model=="cache"
    is NOT the skip signal — only chunk["humanized"]==True is.
    """
    return {
        "id": chunk_id,
        "translated": True,
        "items": [
            {"i": i, "text": texts[i],
             "translation": translations[i], "model": "cache"}
            for i in range(len(texts))
        ],
    }


class TestHumanizerSkipCached:
    """S2 — Humanizer skips chunks that were already humanized (chunk['humanized']==True)."""

    @pytest.mark.asyncio
    async def test_skip_already_humanized_chunk(self, tmp_project_root: Path):
        """chunk['humanized']==True -> provider NOT called.
        chunk without 'humanized' key (even all model='cache') -> provider called once."""
        chunks = [
            _build_humanized_chunk(
                "chunk_humanized",
                ["Hello.", "World."],
                ["Xin chao.", "The gioi."],
            ),
            _build_unhumanized_chunk(
                "chunk_unhumanized",
                ["Alpha.", "Beta.", "Gamma."],
                ["Mot.", "Hai.", "Ba_draft"],
            ),
        ]
        translated_dir = tmp_project_root / "translated"
        translated_dir.mkdir(parents=True, exist_ok=True)
        file_id = "test_skip_cached"
        translated_path = translated_dir / f"{file_id}_translated.json"
        translated_path.write_text(json.dumps(chunks, ensure_ascii=False), encoding="utf-8")

        provider = FakeAiProvider([
            '[{"i":0,"translation":"Mot_ok"},{"i":1,"translation":"Hai_ok"},{"i":2,"translation":"Ba_ok"}]',
        ])
        compiler = KnowledgeCompiler(tmp_project_root, target_lang="vi", content_type="novel")

        # Build Humanizer with minimal ai_config, then override internals
        from dataclasses import dataclass, field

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

        humanizer = Humanizer(
            project_root=tmp_project_root,
            target_lang="vi",
            content_type="novel",
            ai_config=ConfigStub(),
        )
        humanizer._compiler = compiler
        humanizer._provider = provider

        result = await humanizer.humanize_file(file_id)

        # Provider called exactly once (for the unhumanized chunk, NOT the humanized one)
        assert len(provider.calls) == 1, \
            f"Expected 1 call, got {len(provider.calls)}"

        # Result reports ok
        assert result["ok"] is True

        # Re-read file and verify humanized chunk translations are unchanged
        saved = json.loads(translated_path.read_text(encoding="utf-8"))
        humanized_items = saved[0]["items"]
        assert humanized_items[0]["translation"] == "Xin chao.", \
            "Already-humanized chunk must not be re-processed"
        assert humanized_items[1]["translation"] == "The gioi.", \
            "Already-humanized chunk must not be re-processed"

        # Unhumanized chunk: all 3 items (model='cache') should have been revised
        unhumanized_items = saved[1]["items"]
        assert unhumanized_items[0]["translation"] == "Mot_ok", \
            "Unhumanized chunk item 0 should be revised even when model='cache'"
        assert unhumanized_items[1]["translation"] == "Hai_ok", \
            "Unhumanized chunk item 1 should be revised"
        assert unhumanized_items[2]["translation"] == "Ba_ok", \
            "Unhumanized chunk item 2 should be revised (was 'Ba_draft')"

        # The unhumanized chunk should now be flagged as humanized
        assert saved[1].get("humanized") is True, \
            "Chunk should be marked humanized=True after successful pass"
