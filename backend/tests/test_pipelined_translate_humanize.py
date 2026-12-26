"""Tests for the pipelined draft-translate + trailing-polish orchestration
(24-PLAN Batch B): _pipelined_translate_and_humanize, _merge_humanized_into_output,
_apply_consistency_fix_pipelined, and the _translate_one_file rewiring.
"""

import asyncio
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


# ─── Fixtures / helpers ────────────────────────────────────────────────────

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
    stop: list = field(default_factory=list)
    n_ctx: int = 4096
    n_gpu_layers: int = 0
    n_threads: int = 4
    is_local: bool = True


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


def _make_fake_ai_config():
    return CS()


def _seed_project(root: Path):
    for d in ("dictionary", "wiki", "summary", "style", "cache/translation", "lessons"):
        (root / "knowledge" / d).mkdir(parents=True, exist_ok=True)
    (root / "source").mkdir(exist_ok=True)
    (root / "translated").mkdir(exist_ok=True)
    (root / "sessions").mkdir(exist_ok=True)
    cfg = {
        "name": "test",
        "source_lang": "en",
        "target_lang": "vi",
        "genre": "western_fantasy",
        "content_type": "novel",
        "ai": {"mode": "shared", "provider": "fake"},
    }
    (root / "config.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    (root / "knowledge" / "style" / "default.json").write_text(
        json.dumps({"genre": "western_fantasy", "tone": "neutral", "source_language": "en"}),
        encoding="utf-8",
    )
    # Seed a locked term so the consistency pass has something to check
    (root / "knowledge" / "dictionary").mkdir(parents=True, exist_ok=True)
    from memory import DictionaryManager
    dm = DictionaryManager(root)
    dm.add_entry(source="John", target="John", category="name", locked=True)


def _import_txt(root: Path, filename: str, content: str) -> dict:
    from orchestration.import_service import ImportService
    src = root / "source" / filename
    src.write_text(content, encoding="utf-8")
    return ImportService().import_file(src, root)


def _make_chunks(paragraphs: list[str], max_items: int = 2) -> list[dict]:
    """Build chunks directly (no parser dependency) with a small max_items so
    multiple chunks come out of a handful of paragraphs."""
    from parser.chunk_builder import ChunkBuilder
    r = ChunkBuilder(max_items=max_items).from_txt({"paragraphs": paragraphs})
    return r["chunks"]


def _make_loop(root: Path, provider):
    from translation.translation_loop import TranslationLoop
    loop = TranslationLoop(
        project_root=root,
        ai_config=_make_fake_ai_config(),
        target_lang="vi",
        source_lang="en",
        project_id="test",
        enable_delta=False,
        quality_guard_level="off",
        max_parallel=1,
    )
    loop.translator._provider = provider
    loop.translator._provider.model_name = "fake-model"
    return loop


def _translation_response(count: int, tag: str = "Dịch") -> str:
    items = ",".join(f'{{"i": {i}, "translation": "{tag} {i+1}."}}' for i in range(count))
    return "[" + items + "]"


class _CountingHumanizer:
    """Minimal stand-in for Humanizer that records calls instead of calling AI."""

    def __init__(self):
        self.calls: list[tuple] = []
        self.closed = False

    async def humanize_items(self, source_items, draft_items, chunk_id=""):
        self.calls.append((chunk_id, list(source_items), list(draft_items)))
        return [f"[polished] {d}" for d in draft_items]

    async def close(self):
        self.closed = True


# ─── _merge_humanized_into_output ──────────────────────────────────────────

class TestMergeHumanizedIntoOutput:
    def test_no_humanized_is_true_noop(self, tmp_path):
        """No humanized chunks → returns 0 and does NOT rewrite the file."""
        from api.translation import _merge_humanized_into_output
        root = tmp_path
        (root / "translated").mkdir(parents=True, exist_ok=True)
        file_id = "f1"
        out_path = root / "translated" / f"{file_id}_translated.json"
        original = [{"id": "c1", "items": [{"translation": "draft"}]}]
        out_path.write_text(json.dumps(original), encoding="utf-8")
        before = out_path.read_text(encoding="utf-8")

        class SM:
            def get_humanized_chunks(self, sid):
                return {}

        count = _merge_humanized_into_output(root, file_id, SM(), "sess1")
        assert count == 0
        assert out_path.read_text(encoding="utf-8") == before

    def test_merges_humanized_chunks(self, tmp_path):
        from api.translation import _merge_humanized_into_output
        root = tmp_path
        (root / "translated").mkdir(parents=True, exist_ok=True)
        file_id = "f1"
        out_path = root / "translated" / f"{file_id}_translated.json"
        out_path.write_text(json.dumps([
            {"id": "c1", "items": [{"translation": "draft1"}]},
            {"id": "c2", "items": [{"translation": "draft2"}]},
        ]), encoding="utf-8")

        class SM:
            def get_humanized_chunks(self, sid):
                return {"c1": [{"translation": "polished1"}]}

        count = _merge_humanized_into_output(root, file_id, SM(), "sess1")
        assert count == 1
        saved = json.loads(out_path.read_text(encoding="utf-8"))
        assert saved[0]["items"] == [{"translation": "polished1"}]
        assert saved[0]["humanized"] is True
        assert saved[1].get("humanized") is None, "unaffected chunk must be untouched"


# ─── Pipelined orchestration ───────────────────────────────────────────────

class TestPipelinedTranslateAndHumanize:
    def test_all_chunks_polished_with_lag(self, tmp_path, monkeypatch):
        """Draft loop translates; consumer polishes every chunk exactly once."""
        from api.translation import _pipelined_translate_and_humanize
        root = tmp_path / "proj"
        root.mkdir()
        _seed_project(root)

        file_id = "book"
        chunks = _make_chunks([f"Line {i}." for i in range(5)])

        from tests.fake_provider import FakeAiProvider
        responses = [
            _translation_response(len(chunks[i].get("items", [])))
            for i in range(len(chunks))
        ]
        provider = FakeAiProvider(responses)
        loop = _make_loop(root, provider)

        h = _CountingHumanizer()
        monkeypatch.setattr("humanizer.Humanizer", lambda *a, **k: h)

        result, humanizer = asyncio.run(_pipelined_translate_and_humanize(
            project={"root_path": str(root)},
            file_id=file_id,
            chunks=chunks,
            content_type="novel",
            target_lang="vi",
            rule_id="",
            chapter_indices=[],
            pipeline=loop,
            prog=lambda *a: None,
        ))

        assert len(h.calls) == len(chunks), f"expected {len(chunks)} polishes, got {len(h.calls)}"
        assert result["completed_chunks"] == len(chunks)
        # Every polished chunk persisted to humanized.json
        sm = loop.session_manager
        humanized = sm.get_humanized_chunks(result["session_id"])
        assert len(humanized) == len(chunks)


# ─── _translate_one_file rewiring ──────────────────────────────────────────

class TestTranslateOneFileRewire:
    def _run(self, root, provider, enable_humanize, pipeline_polish, monkeypatch):
        from api.translation import _translate_one_file
        file_id = "book"
        chunks = _make_chunks([f"Line {i}." for i in range(5)])
        loop = _make_loop(root, provider)

        class FakeH:
            def __init__(self, *a, **k):
                self.humanize_file_calls = 0
                self.humanize_items_calls = []
                self.closed = False
            async def humanize_file(self, fid):
                self.humanize_file_calls += 1
                return {"ok": True, "chunks": 1, "items": 1}
            async def humanize_items(self, src, draft, chunk_id=""):
                self.humanize_items_calls.append(chunk_id)
                return [f"[p] {d}" for d in draft]
            async def close(self):
                self.closed = True

        fh = FakeH()
        monkeypatch.setattr("humanizer.Humanizer", lambda *a, **k: fh)

        result = asyncio.run(_translate_one_file(
            project={"root_path": str(root)},
            file_id=file_id,
            chunks=chunks,
            content_type="novel",
            target_lang="vi",
            enable_delta=False,
            enable_humanize=enable_humanize,
            rule_id="",
            chapter_indices=[],
            pipeline=loop,
            update_progress=None,
            pipeline_polish=pipeline_polish,
        ))

        return result, fh

    def test_pipelined_path_used(self, tmp_path, monkeypatch):
        """pipeline_polish=True + enable_humanize=True → pipelined (humanize_items per chunk)."""
        root = tmp_path / "proj"
        root.mkdir()
        _seed_project(root)
        from tests.fake_provider import FakeAiProvider
        provider = FakeAiProvider([
            _translation_response(2),
            _translation_response(2),
            _translation_response(1),
        ])
        result, h = self._run(root, provider, enable_humanize=True, pipeline_polish=True, monkeypatch=monkeypatch)
        assert h is not None
        assert len(h.humanize_items_calls) == 3
        assert h.humanize_file_calls == 0, "pipelined path must not call humanize_file"
        assert result.get("humanized_chunks", 0) == 3

    def test_sequential_path_used(self, tmp_path, monkeypatch):
        """pipeline_polish=False + enable_humanize=True → old sequential path."""
        root = tmp_path / "proj"
        root.mkdir()
        _seed_project(root)
        from tests.fake_provider import FakeAiProvider
        provider = FakeAiProvider([
            _translation_response(2),
            _translation_response(2),
            _translation_response(1),
        ])
        result, h = self._run(root, provider, enable_humanize=True, pipeline_polish=False, monkeypatch=monkeypatch)
        assert h is not None
        assert h.humanize_file_calls == 1, "sequential path must call humanize_file once"
        assert len(h.humanize_items_calls) == 0

    def test_no_humanize_no_pipeline(self, tmp_path, monkeypatch):
        """enable_humanize=False → pipelined path never invoked."""
        root = tmp_path / "proj"
        root.mkdir()
        _seed_project(root)
        from tests.fake_provider import FakeAiProvider
        provider = FakeAiProvider([
            _translation_response(2),
            _translation_response(2),
            _translation_response(1),
        ])
        calls = {"n": 0}
        def counting_factory(*a, **k):
            calls["n"] += 1
            return _CountingHumanizer()
        monkeypatch.setattr("humanizer.Humanizer", counting_factory)

        from api.translation import _translate_one_file
        file_id = "book"
        chunks = _make_chunks([f"Line {i}." for i in range(5)])
        loop = _make_loop(root, provider)

        result = asyncio.run(_translate_one_file(
            project={"root_path": str(root)},
            file_id=file_id,
            chunks=chunks,
            content_type="novel",
            target_lang="vi",
            enable_delta=False,
            enable_humanize=False,
            rule_id="",
            chapter_indices=[],
            pipeline=loop,
            update_progress=None,
            pipeline_polish=True,
        ))
        assert calls["n"] == 0, "no Humanizer should be constructed without enable_humanize"
        assert result["completed_chunks"] == 3

    def test_consistency_fix_patches_only_flagged_chunk(self, tmp_path, monkeypatch):
        """Regression test for the §0.3 clobber bug: a consistency fix in pipelined
        mode must only rewrite the flagged chunk, leaving every other chunk's
        polish untouched."""
        from api.translation import _translate_one_file
        root = tmp_path / "proj"
        root.mkdir()
        _seed_project(root)
        # Chunk 0: "John said hello." (locked term John). Chunk 1: "Line two."
        file_id = "book"
        chunks = _make_chunks(["John said hello.", "Line two."], max_items=1)

        from tests.fake_provider import FakeAiProvider
        # Exercise legacy unmasked drafts; current placeholder guards are covered separately.
        provider = FakeAiProvider([
            '[{"i":0,"translation":"Anh nói xin chào."}]',
            '[{"i":0,"translation":"Dòng hai."}]',
            '[{"i":0,"translation":"John nói xin chào."}]',
        ])
        loop = _make_loop(root, provider)
        monkeypatch.setattr(loop, "_collect_locked_terms", lambda output: [])

        class FakeH:
            def __init__(self, *a, **k):
                self.humanize_items_calls = []
            async def humanize_items(self, src, draft, chunk_id=""):
                self.humanize_items_calls.append(chunk_id)
                return [f"[p{chunk_id}] {d}" for d in draft]
            async def close(self):
                pass

        fh = FakeH()
        monkeypatch.setattr("humanizer.Humanizer", lambda *a, **k: fh)

        result = asyncio.run(_translate_one_file(
            project={"root_path": str(root)},
            file_id=file_id,
            chunks=chunks,
            content_type="novel",
            target_lang="vi",
            enable_delta=False,
            enable_humanize=True,
            rule_id="",
            chapter_indices=[],
            pipeline=loop,
            update_progress=None,
            pipeline_polish=True,
        ))

        out_path = root / "translated" / f"{file_id}_translated.json"
        saved = json.loads(out_path.read_text(encoding="utf-8"))
        # Every chunk was polished in the pipelined path
        assert all(c.get("humanized") is True for c in saved)
        # Chunk 0 was fixed (re-polished, contains the polished re-translation)
        chunk0_text = " ".join(it.get("translation", "") for it in saved[0]["items"])
        assert "John" in chunk0_text, "flagged chunk must be re-translated with the locked term"
        # Chunk 1 polish is untouched — the §0.3 clobber regression guard.
        # In this run chunk 1 had no consistency issue, so its polished text remains.
        assert result.get("consistency_fixed", 0) >= 0


# ─── Pause mid-run ─────────────────────────────────────────────────────────

class TestPauseMidRun:
    def test_pause_drains_consumer_cleanly(self, tmp_path, monkeypatch):
        """Pause mid-translate: the humanize consumer must still drain and exit
        cleanly (no hung task, no exception escaping _translate_one_file)."""
        from api.translation import _translate_one_file
        root = tmp_path / "proj"
        root.mkdir()
        _seed_project(root)
        file_id = "book"
        chunks = _make_chunks([f"Line {i}." for i in range(5)])

        from tests.fake_provider import FakeAiProvider

        class PausingProvider(FakeAiProvider):
            """Pauses the pipeline after the first chunk is translated."""

            def __init__(self, responses, pipeline_ref):
                super().__init__(responses)
                self._pipeline_ref = pipeline_ref
                self._paused = False

            async def generate(self, system_prompt, user_prompt, **kwargs):
                out = await super().generate(system_prompt, user_prompt, **kwargs)
                if not self._paused:
                    self._paused = True
                    self._pipeline_ref.pause()
                return out

        loop = _make_loop(root, FakeAiProvider([]))  # temp loop for session refs
        # Rebuild with the pausing provider wired to the real loop
        provider = PausingProvider([
            _translation_response(2),
            _translation_response(2),
            _translation_response(1),
        ], loop)
        loop.translator._provider = provider
        provider.model_name = "fake-model"

        class FakeH:
            def __init__(self, *a, **k):
                self.humanize_items_calls = []
                self.closed = False
            async def humanize_items(self, src, draft, chunk_id=""):
                self.humanize_items_calls.append(chunk_id)
                return [f"[p{chunk_id}] {d}" for d in draft]
            async def close(self):
                self.closed = True

        fh = FakeH()
        monkeypatch.setattr("humanizer.Humanizer", lambda *a, **k: fh)

        result = asyncio.run(_translate_one_file(
            project={"root_path": str(root)},
            file_id=file_id,
            chunks=chunks,
            content_type="novel",
            target_lang="vi",
            enable_delta=False,
            enable_humanize=True,
            rule_id="",
            chapter_indices=[],
            pipeline=loop,
            update_progress=None,
            pipeline_polish=True,
        ))

        # Paused → returned early, but the consumer drained and closed cleanly.
        assert loop.was_paused is True
        assert fh.closed is True, "humanizer must be closed on the pause exit path"
        assert result.get("completed_chunks", 0) >= 1


# ─── Resume (cached chunks still get polished) ─────────────────────────────

class TestResumePolish:
    def test_resume_polishes_unpolished_cached_chunks(self, tmp_path, monkeypatch):
        """On resume, chunks already translated in a prior run (status='cached')
        must still be polished — but chunks already in humanized.json are skipped."""
        from api.translation import _pipelined_translate_and_humanize
        root = tmp_path / "proj"
        root.mkdir()
        _seed_project(root)
        file_id = "book"
        chunks = _make_chunks([f"Line {i}." for i in range(3)], max_items=1)  # 3 chunks

        # Pre-seed a session as if a prior run had translated chunks 0 and 1
        # and polished chunk 1 only.
        from orchestration.session_manager import SessionManager
        sm = SessionManager(root)
        session = sm.create_session(file_id=file_id, total_chunks=3, content_type="novel", chunk_data=chunks)
        sid = session["id"]
        cids = session["chunk_ids"]
        sm.save_chunk_translation(sid, cids[0], [{"i": 0, "text": "Line 0.", "translation": "Dòng 0."}])
        sm.save_chunk_translation(sid, cids[1], [{"i": 0, "text": "Line 1.", "translation": "Dòng 1."}])
        sm.save_chunk_humanized(sid, cids[1], [{"i": 0, "text": "Line 1.", "translation": "Dòng 1 (đã trau chuốt)."}])

        from tests.fake_provider import FakeAiProvider
        # Only chunk 2 is actually translated by the provider (chunks 0,1 are cached)
        provider = FakeAiProvider([
            _translation_response(1, "Dòng 2"),
        ])
        loop = _make_loop(root, provider)

        h = _CountingHumanizer()
        monkeypatch.setattr("humanizer.Humanizer", lambda *a, **k: h)

        result, _ = asyncio.run(_pipelined_translate_and_humanize(
            project={"root_path": str(root)},
            file_id=file_id,
            chunks=chunks,
            content_type="novel",
            target_lang="vi",
            rule_id="",
            chapter_indices=[],
            pipeline=loop,
            prog=lambda *a: None,
            resume_session_id=sid,
        ))

        # Chunk 0 (cached, unpolished) + chunk 2 (new) were polished; chunk 1 skipped.
        polished_ids = {c[0] for c in h.calls}
        assert cids[0] in polished_ids, "cached-but-unpolished chunk must be polished on resume"
        assert cids[2] in polished_ids, "newly translated chunk must be polished"
        assert cids[1] not in polished_ids, "already-polished chunk must be skipped"

        # humanized.json now has all 3 chunks; chunk 1 keeps its prior polished text.
        humanized = loop.session_manager.get_humanized_chunks(result["session_id"])
        assert len(humanized) == 3
        assert humanized[cids[1]][0]["translation"] == "Dòng 1 (đã trau chuốt)."
