"""Integration smoke test — stitches Batches 1-3 invariants in one realistic flow.
"""

import json
from pathlib import Path

import pytest

from translation.translation_loop import TranslationLoop
from humanizer.humanizer import Humanizer
from knowledge.knowledge_compiler import KnowledgeCompiler
from tests.fake_provider import FakeAiProvider


def _json(items):
    return json.dumps(items, ensure_ascii=False)


def _cfg():
    from dataclasses import dataclass, field

    @dataclass
    class RS:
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
    class CS:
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

        def get_role_config(self, role):
            return RS()

    return CS()


def _seed(root):
    for d in ("dictionary", "wiki", "summary", "style", "cache/translation", "lessons"):
        (root / "knowledge" / d).mkdir(parents=True, exist_ok=True)
    (root / "config.json").write_text(
        _json({"name":"T","source_lang":"en","target_lang":"vi",
               "genre":"western_fantasy","content_type":"novel",
               "ai":{"mode":"shared","provider":"fake"}}),
        encoding="utf-8",
    )
    (root / "knowledge" / "style" / "default.json").write_text(
        _json({"genre":"western_fantasy","tone":"neutral","source_language":"en"}),
        encoding="utf-8",
    )
    c = KnowledgeCompiler(root, target_lang="vi", content_type="novel")
    c.dictionary.add_entry(source="John", target="John", category="name", locked=True)
    c.dictionary.add_entry(source="hello", target="chao", category="general")
    c.wiki.add_entry(category="character", name="John", role="protagonist",
                     speech_pattern="speaks formally", self_term="I", address_default="you")
    c.wiki.add_entry(category="character", name="Alice", role="sidekick",
                     speech_pattern="speaks casually", self_term="I", address_default="you")
    return c


# Chunks
A_TEXTS = [
    '"Hello," said John.',
    '"Where are you going?" Alice asked.',
    '"To the market," John replied.',
    '"I will come with you," she said.',
]
B_TEXTS = [
    '"Good morning," John said.',
    '"How are you today?" Alice asked.',
    '"I am fine, thank you," John replied.',
    '"That is good to hear," she said.',
]

# Provider responses
R_A = _json([
    {"i":0,"translation":"\u27e60\u27e7 n\u00f3i, \"Ch\u00e0o.\""},
    {"i":1,"translation":"\"C\u1eadu \u0111i \u0111\u00e2u th\u1ebf?\" Alice h\u1ecfi."},
    {"i":2,"translation":"\"T\u1edbi ch\u1ee3,\" \u27e60\u27e7 \u0111\u00e1p."},
    {"i":3,"translation":"\"T\u00f4i s\u1ebd \u0111i v\u1edbi c\u1eadu,\" c\u00f4 \u1ea5y n\u00f3i."},
])
R_SHORT = _json([{"i":0,"translation":"Mot minh"}])
R_SINGLES = [
    _json([{"i":0,"translation":"\u27e60\u27e7 n\u00f3i, \"Ch\u00e0o bu\u1ed5i s\u00e1ng.\""}]),
    _json([{"i":0,"translation":"\"H\u00f4m nay b\u1ea1n th\u1ebf n\u00e0o?\" Alice h\u1ecfi."}]),
    _json([{"i":0,"translation":"\"T\u00f4i kh\u1ecfe, c\u1ea3m \u01a1n,\" \u27e60\u27e7 \u0111\u00e1p."}]),
    _json([{"i":0,"translation":"\"Th\u1eadt t\u1ed1t khi nghe v\u1eady,\" c\u00f4 \u1ea5y n\u00f3i."}]),
]


class TestIntegrationSmoke:
    """B4 — one realistic flow stitching Batches 1-3 invariants."""

    @pytest.mark.asyncio
    async def test_translation_pipeline(self, tmp_path):
        """Run full translate loop over 2 chunks; verify B1-B3 invariants."""
        root = tmp_path / "p"
        root.mkdir()
        _seed(root)

        # Invalid JSON batch falls back directly to one single request per item.
        provider = FakeAiProvider([
            R_A,
            R_SHORT,
            *(json.loads(response)[0]["translation"] for response in R_SINGLES),
        ])
        loop = TranslationLoop(
            project_root=root, ai_config=_cfg(),
            target_lang="vi", source_lang="en",
            project_id="smoke", enable_delta=False,
            quality_guard_level="off",
        )
        loop.translator._provider = provider
        loop.translator._provider.model_name = "fake-model"
        loop._genre = "western_fantasy"

        chunks = [
            {"id":"A","items":[{"i":i,"text":t} for i,t in enumerate(A_TEXTS)],"text":" ".join(A_TEXTS)},
            {"id":"B","items":[{"i":i,"text":t} for i,t in enumerate(B_TEXTS)],"text":" ".join(B_TEXTS)},
        ]

        result = await loop.translate_chunks(chunks, file_id="t")
        assert result is not None
        assert result.get("total_chunks") == 2

        saved_path = root / "translated" / "t_translated.json"
        assert saved_path.exists(), f"Saved file not found: {saved_path}"
        saved = json.loads(saved_path.read_text(encoding="utf-8"))

        ca = saved[0]
        assert len(ca["items"]) == 4
        for it in ca["items"]:
            t = it.get("translation", "")
            assert t, f"Empty item {it['i']}"
            assert '"' in t, f"Quotes lost item {it['i']}"
            assert "\u27e6" not in t and "\u27e7" not in t, f"Placeholder item {it['i']}"
            if it["i"] in (0, 2):
                assert "John" in t, f"Locked term lost item {it['i']}"

        cb = saved[1]
        assert len(cb["items"]) == 4
        for it in cb["items"]:
            t = it.get("translation", "")
            assert t, f"Empty item {it['i']}"
            assert '"' in t, f"Quotes lost item {it['i']}"
            assert "\u27e6" not in t and "\u27e7" not in t, f"Placeholder item {it['i']}"
            if it["i"] in (0, 2):
                assert "John" in t, f"Locked term lost item {it['i']}"

        # \u2500\u2500 Invariant 7: prev_lines cross-chunk injection (B1 regression guard) \u2500\u2500
        # provider.calls[0] = chunk A batch; provider.calls[1] = chunk B first batch attempt.
        # Short novel dialogue retains prose tail, without internal index tags.
        b_user = provider.calls[1]["user_prompt"]
        assert "## Previous Translation" in b_user
        assert "#0." not in b_user

    @pytest.mark.asyncio
    async def test_3_tuple(self, tmp_path):
        root = tmp_path / "t3"
        root.mkdir()
        _seed(root)
        c = KnowledgeCompiler(root, target_lang="vi", content_type="novel")
        ctx, meta, comp = c.build_for_prompt("Hello", chunk_id="v", current_chapter=1)
        assert isinstance(ctx, str)
        assert isinstance(meta, dict)
        assert comp is not None

    @pytest.mark.asyncio
    async def test_humanizer_keeps_draft(self, tmp_path):
        root = tmp_path / "h"
        root.mkdir()
        _seed(root)
        chunks = [{"id":"hc","translated":True,"items":[
            {"i":0,"text":"A.","translation":"Mot.","model":"deepseek"},
            {"i":1,"text":"B.","translation":"Hai.","model":"deepseek"},
        ]}]
        td = root / "translated"
        td.mkdir(parents=True)
        (td / "hf_translated.json").write_text(_json(chunks), encoding="utf-8")
        hp = FakeAiProvider(['[{"i":0,"translation":"Short"}]'])
        h = Humanizer(project_root=root, target_lang="vi", content_type="novel", ai_config=_cfg())
        h._compiler = KnowledgeCompiler(root, target_lang="vi", content_type="novel")
        h._provider = hp
        res = await h.humanize_file("hf")
        assert res["ok"] is True
        saved = json.loads((td / "hf_translated.json").read_text(encoding="utf-8"))
        assert saved[0]["items"][0]["translation"] == "Mot."
        assert saved[0]["items"][1]["translation"] == "Hai."
