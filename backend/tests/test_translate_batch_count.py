"""Tests that translate_batch always returns the correct number of items.

Verifies the cascade: full batch → mini-batch → item-by-item, using a
FakeAiProvider to simulate both success and failure modes.
"""

import pytest
from translator.translator_ai import TranslatorAI
from tests.fake_provider import FakeAiProvider


def make_ai_config():
    """Helper to build a minimal AiConfig stub."""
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
            return RoleStub()

    return ConfigStub()


def make_items(n: int) -> list[dict]:
    """Create N test items."""
    return [{"i": i, "text": f"Item {i} text here."} for i in range(n)]


def make_batch_json(n: int) -> str:
    """Produce a well-formed N-item batch JSON string."""
    entries = [f'{{"i":{i},"translation":"translation_{i}"}}' for i in range(n)]
    return "[" + ",".join(entries) + "]"


class TestTranslateBatchCount:
    """Output count invariants for translate_batch."""

    @pytest.mark.asyncio
    async def test_batch_returns_all_n_items(self):
        """With a well-formed N-item batch response, translate_batch returns
        exactly N translated items."""
        n = 3
        cfg = make_ai_config()
        translator = TranslatorAI(cfg)
        provider = FakeAiProvider([make_batch_json(n)])
        translator._provider = provider

        items = make_items(n)
        result = await translator.translate_batch(
            items=items, target_lang="vi",
            context="", glossary="", characters="",
            honorific_rule="preserve as-is",
            name_rule="preserve original order",
        )
        assert len(result) == n
        for item in result:
            assert "translation" in item
            assert item["model"] == "fake-model"

    @pytest.mark.asyncio
    async def test_batch_fallback_to_mini_count(self):
        """When the full batch provider returns broken JSON, translate_batch
        falls through to mini-batch and eventually item-by-item, returning
        exactly N items where the single-item path succeeds."""
        n = 4
        cfg = make_ai_config()
        translator = TranslatorAI(cfg)
        # Dict-keyed provider: first call (full batch) returns broken JSON,
        # single-item path matches each item individually.
        # The cascade is: full batch (fails parse) → mini-batch of 5 (fails) →
        # item-by-item (each item's text matches "Item" → returns good JSON).
        responses: dict[str, str] = {
            "[": "BROKEN JSON HERE",  # full batch attempt → parse fail
            "Item 0": make_batch_json(1),
            "Item 1": make_batch_json(1),
            "Item 2": make_batch_json(1),
            "Item 3": make_batch_json(1),
        }
        provider = FakeAiProvider(responses)
        translator._provider = provider

        items = make_items(n)
        result = await translator.translate_batch(
            items=items, target_lang="vi",
            context="", glossary="", characters="",
            honorific_rule="preserve as-is",
            name_rule="preserve original order",
            quality_guard_level="off",
        )
        assert len(result) == n
