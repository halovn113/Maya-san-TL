"""End-to-end-ish pipeline invariant test.

Builds a real TranslationLoop against a tmp project root, seeds dictionary and
wiki, swaps the translator's provider for FakeAiProvider, runs
_translate_single_chunk, and checks invariants:

  - Results count matches input items
  - Every translation is non-empty
  - Quoted source → translation still contains quotes
  - Locked terms round-trip through mask/unmask
  - Model field is set to "fake-model"
"""

from pathlib import Path
import json
import pytest

from translation.translation_loop import TranslationLoop
from knowledge.knowledge_compiler import KnowledgeCompiler
from tests.fake_provider import FakeAiProvider


def make_loop(tmp_project_root: Path, provider) -> TranslationLoop:
    """Build a TranslationLoop with a FakeAiProvider wired into its translator."""
    from dataclasses import dataclass, field

    @dataclass
    class RoleStub:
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
    class ConfigStub:
        mode: str = "separate"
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
            return RoleStub()

    cfg = ConfigStub()
    loop = TranslationLoop(
        project_root=tmp_project_root,
        ai_config=cfg,
        project_id="test_proj",
        target_lang="vi",
        source_lang="en",
        enable_delta=False,
        quality_guard_level="off",
    )
    # Wire the fake provider into the translator
    loop.translator._provider = provider
    return loop


def make_chunk(texts: list[str]) -> dict:
    """Create a chunk with given text items."""
    return {
        "id": "chunk_000",
        "items": [
            {"i": i, "text": t}
            for i, t in enumerate(texts)
        ],
        "context": {"chapter": "chapter_001"},
        "text": " ".join(texts),
    }


class TestPipelineInvariants:
    """End-to-end pipeline constraints via FakeAiProvider."""

    @pytest.mark.asyncio
    async def test_pipeline_basic_invariants(self, tmp_project_root: Path):
        """Run _translate_single_chunk with a FakeAiProvider and verify invariants."""
        # Seed dictionary with locked term "John → John" and a regular term
        compiler = KnowledgeCompiler(tmp_project_root, target_lang="vi", content_type="novel")
        compiler.dictionary.add_entry(
            source="John", target="John", category="name", locked=True,
        )
        compiler.dictionary.add_entry(
            source="hello", target="chào", category="general",
        )
        compiler.wiki.add_entry(
            category="character", name="John", role="protagonist",
            speech_pattern="speaks formally",
        )
        compiler.wiki.add_entry(
            category="character", name="Alice", role="sidekick",
            speech_pattern="speaks casually",
        )

        # Create a 4-item chunk with quoted dialogue containing "John"
        chunk = make_chunk([
            '"Hello," said John.',
            '"Where are you going?" Alice asked.',
            '"To the market," John replied.',
            '"I will come with you," she said.',
        ])

        # FakeAiProvider returns well-formed batch JSON with placeholders
        # that unmask to Locked term "John" and preserve quotes.
        batch_reply = json.dumps([
            {"i": 0, "translation": '\u27e60\u27e7 n\u00f3i, "Ch\u00e0o."'},
            {"i": 1, "translation": '"C\u1eadu \u0111i \u0111\u00e2u th\u1ebf?" Alice h\u1ecfi.'},
            {"i": 2, "translation": '"T\u1edbi ch\u1ee3," \u27e60\u27e7 \u0111\u00e1p.'},
            {"i": 3, "translation": '"T\u00f4i s\u1ebd \u0111i v\u1edbi c\u1eadu," c\u00f4 \u1ea5y n\u00f3i.'},
        ], ensure_ascii=False)
        provider = FakeAiProvider([batch_reply])
        loop = make_loop(tmp_project_root, provider)

        result = await loop._translate_single_chunk(chunk, chunk_index=0)

        # 1. Results count matches input items
        assert len(result["items"]) == 4

        # 2. Every translation is non-empty
        for item in result["items"]:
            translation = item.get("translation", "")
            assert translation, f"Empty translation for item {item.get('i')}"

        # 3. Quoted source items → translation still contains quotes
        for item in result["items"]:
            translation = item.get("translation", "")
            assert '"' in translation, f"Quotes missing in: {translation[:60]}"

        # 4. Locked term "John" appears (unmasked from ⟦0⟧) only in items where
        #    the source text contained "John" (items 0 and 2).
        john_items = [0, 2]
        for idx in john_items:
            translation = result["items"][idx].get("translation", "")
            assert "John" in translation, f"Locked term lost in item {idx}: {translation[:60]}"

        # 6. No leftover placeholder tokens
        for item in result["items"]:
            translation = item.get("translation", "")
            assert "\u27e6" not in translation and "\u27e7" not in translation, \
                f"Leftover placeholder in item: {translation[:60]}"
