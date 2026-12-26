"""Tests for Q5 — _parse_humanize_response raises ValueError on count mismatch."""

import json
from pathlib import Path
import pytest

from humanizer.humanizer import Humanizer


class TestHumanizerLinecount:
    """Q5 — _parse_humanize_response raises ValueError on count mismatch."""

    def test_short_response_raises_value_error(self):
        """2 expected, 1 non-empty entry -> ValueError."""
        with pytest.raises(ValueError, match="count mismatch"):
            Humanizer._parse_humanize_response(
                '[{"i":0,"translation":"a"}]', expected=2,
            )

    def test_full_response_ok(self):
        """2 expected, 2 non-empty entries -> passes."""
        result = Humanizer._parse_humanize_response(
            '[{"i":0,"translation":"a"},{"i":1,"translation":"b"}]',
            expected=2,
        )
        assert result == ["a", "b"]

    def test_zero_filled_expected_all_empty(self):
        """0 non-empty entries when expected >0 -> ValueError."""
        with pytest.raises(ValueError, match="count mismatch"):
            Humanizer._parse_humanize_response(
                '[{"i":0,"translation":""},{"i":1,"translation":""}]',
                expected=2,
            )

    def test_backfill_not_counted(self):
        """Entries that were backfilled as empty string do NOT count as filled."""
        with pytest.raises(ValueError, match="count mismatch"):
            Humanizer._parse_humanize_response(
                '[{"i":0,"translation":"only_one"}]',
                expected=3,
            )

    @pytest.mark.asyncio
    async def test_humanize_file_keeps_draft_on_short_response(self, tmp_project_root: Path):
        """humanize_file with FakeAiProvider returning short response:
        ValueError caught, draft kept, no crash, result ok."""
        from knowledge.knowledge_compiler import KnowledgeCompiler
        from tests.fake_provider import FakeAiProvider
        # Create a translated file with 3 items
        chunks = [{
            "id": "chunk_001",
            "translated": True,
            "items": [
                {"i": 0, "text": "Hello.", "translation": "Xin ch\xe0o.", "model": "deepseek"},
                {"i": 1, "text": "World.", "translation": "Th\u1ebf gi\u1edbi.", "model": "deepseek"},
                {"i": 2, "text": "Done.", "translation": "Xong.", "model": "deepseek"},
            ],
        }]
        translated_dir = tmp_project_root / "translated"
        translated_dir.mkdir(parents=True, exist_ok=True)
        fpath = translated_dir / "test_short_translated.json"
        fpath.write_text(json.dumps(chunks, ensure_ascii=False), encoding="utf-8")

        # Fake provider returns short response: 1 item instead of 3
        provider = FakeAiProvider([
            '[{"i":0,"translation":"Only one"}]',
        ])
        compiler = KnowledgeCompiler(tmp_project_root, target_lang="vi", content_type="novel")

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

        result = await humanizer.humanize_file("test_short")

        # No crash, result ok
        assert result["ok"] is True

        # Draft translations kept (not overwritten by short garbage)
        saved = json.loads(fpath.read_text(encoding="utf-8"))
        items = saved[0]["items"]
        assert items[0]["translation"] == "Xin ch\xe0o."
        assert items[1]["translation"] == "Th\u1ebf gi\u1edbi."
        assert items[2]["translation"] == "Xong."
