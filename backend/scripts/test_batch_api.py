"""
Self-test for Batch API (D2).

Tests:
1. Provider batch capability detection
2. BatchTranslator prepare/build requests (no actual API call)
3. Job persistence round-trip
4. Endpoint wiring (import check)

Run: python scripts/test_batch_api.py
"""

import json
import sys
import tempfile
from pathlib import Path

# Make backend/ importable when run as `python scripts/test_batch_api.py`
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def test_provider_batch_support():
    from director.ai_provider import RoleConfig, AnthropicProvider, OpenAICompatibleProvider, LlamaCppProvider

    # Anthropic supports batch
    anth = AnthropicProvider(RoleConfig(provider="anthropic", model="claude-3-haiku-20240307", api_key="test"))
    assert anth.supports_batch(), "AnthropicProvider should support batch"

    # OpenAI supports batch
    openai = OpenAICompatibleProvider(RoleConfig(provider="openai", model="gpt-4", api_key="test"))
    assert openai.supports_batch(), "OpenAI-compatible (openai) should support batch"

    # Azure supports batch
    azure = OpenAICompatibleProvider(RoleConfig(provider="azure", model="gpt-4", api_key="test"))
    assert azure.supports_batch(), "OpenAI-compatible (azure) should support batch"

    # Ollama does not support batch
    ollama = OpenAICompatibleProvider(RoleConfig(provider="ollama", model="qwen2.5:3b"))
    assert not ollama.supports_batch(), "Ollama should not support batch"

    # llama.cpp does not support batch
    llama = LlamaCppProvider(RoleConfig(provider="llamacpp", model="test"))
    assert not llama.supports_batch(), "LlamaCpp should not support batch"

    print("✓ Provider batch support detection")


def test_batch_translator_prepare():
    from translation.batch_translate import BatchTranslator
    from director.ai_provider import AiConfig

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        # Create minimal project structure
        (root / "source").mkdir(parents=True, exist_ok=True)
        (root / "memory").mkdir(parents=True, exist_ok=True)
        (root / "knowledge" / "cache" / "translation").mkdir(parents=True, exist_ok=True)
        (root / "config.json").write_text(json.dumps({
            "name": "test",
            "source_lang": "ja",
            "target_lang": "vi",
            "ai": {"mode": "shared", "provider": "anthropic", "model": "claude-3-haiku-20240307", "api_key": "test"},
        }), encoding="utf-8")
        for f in ["glossary.md", "characters.md", "relationship.md", "summaries.md", "translation-memory.json"]:
            (root / "memory" / f).write_text("" if f.endswith(".json") else f"# {f}\n", encoding="utf-8")

        ai_config = AiConfig.from_dict({
            "mode": "shared",
            "provider": "anthropic",
            "model": "claude-3-haiku-20240307",
            "api_key": "test",
        })
        bt = BatchTranslator(root, ai_config, target_lang="vi")

        chunks = [
            {
                "id": "chunk_0001",
                "chunk_index": 0,
                "items": [
                    {"text": "Hello world", "index": 0},
                    {"text": "Second sentence", "index": 1},
                ],
            },
            {
                "id": "chunk_0002",
                "chunk_index": 1,
                "items": [
                    {"text": "Third sentence", "index": 0},
                ],
            },
        ]

        requests, mapping = bt.prepare("file_1", chunks)
        assert len(requests) == 3, f"Expected 3 requests, got {len(requests)}"
        assert len(mapping) == 3
        for req in requests:
            assert "custom_id" in req
            assert "params" in req
            assert req["params"]["model"] == "claude-3-haiku-20240307"
        assert "chunk_0001_item_0" in mapping
        assert mapping["chunk_0001_item_0"]["text"] == "Hello world"
        print("✓ BatchTranslator prepare/build requests")


def test_job_persistence():
    from translation.batch_translate import BatchTranslator, BatchJob
    from director.ai_provider import AiConfig

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "knowledge" / "cache" / "translation").mkdir(parents=True, exist_ok=True)
        (root / "memory").mkdir(parents=True, exist_ok=True)
        for f in ["glossary.md", "characters.md", "relationship.md", "summaries.md", "translation-memory.json"]:
            (root / "memory" / f).write_text("" if f.endswith(".json") else f"# {f}\n", encoding="utf-8")
        (root / "config.json").write_text(json.dumps({
            "name": "test",
            "ai": {"mode": "shared", "provider": "anthropic", "model": "claude-3-haiku-20240307", "api_key": "test"},
        }), encoding="utf-8")

        ai_config = AiConfig.from_dict({
            "mode": "shared", "provider": "anthropic", "model": "claude-3-haiku-20240307", "api_key": "test",
        })
        bt = BatchTranslator(root, ai_config)
        job = BatchJob(
            batch_id="batch_123",
            provider="anthropic",
            project_id="proj_1",
            file_id="file_1",
            status="submitted",
            created_at="2024-01-01T00:00:00",
            updated_at="2024-01-01T00:00:00",
            total_items=5,
            mapping={"a": {"chunk_id": "c1", "item_idx": 0, "text": "x", "versions": {"dictionary": 1, "wiki": 1, "style": 1}}},
        )
        jobs = bt._load_jobs()
        jobs["batch_123"] = job
        bt._save_jobs(jobs)

        loaded = bt._load_jobs()
        assert "batch_123" in loaded
        assert loaded["batch_123"].total_items == 5
        assert loaded["batch_123"].mapping["a"]["chunk_id"] == "c1"
        print("✓ Job persistence round-trip")


def test_endpoint_import():
    from api.translation import router
    routes = [r.path for r in router.routes]
    assert any("start-batch" in p for p in routes), "start-batch endpoint missing"
    assert any("batch-status" in p for p in routes), "batch-status endpoint missing"
    assert any("batch-jobs" in p for p in routes), "batch-jobs endpoint missing"
    assert any("batch-support" in p for p in routes), "batch-support endpoint missing"
    print("✓ Endpoint wiring (all 4 batch routes present)")


if __name__ == "__main__":
    test_provider_batch_support()
    test_batch_translator_prepare()
    test_job_persistence()
    test_endpoint_import()
    print("\nAll batch API self-tests passed.")
