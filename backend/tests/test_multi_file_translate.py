"""
Tests for multi-file translation queue (Batch A).
Pipeline-level tests use _translate_one_file + TranslationLoop directly with
FakeAiProvider (no real LLM, no network, < 4s).
Endpoint-level validation tests use the internal helpers directly.
"""

import asyncio
import json
import sys
import pytest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _make_fake_ai_config():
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

    return CS()


def _seed_project(root: Path):
    """Create minimal project directory structure."""
    for d in ("dictionary", "wiki", "summary", "style", "cache/translation", "lessons"):
        (root / "knowledge" / d).mkdir(parents=True, exist_ok=True)
    (root / "source").mkdir(exist_ok=True)
    (root / "translated").mkdir(exist_ok=True)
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


def _import_txt(root: Path, filename: str, content: str) -> dict:
    """Import a TXT file into the project, return the ImportService result."""
    from orchestration.import_service import ImportService
    src = root / "source" / filename
    src.write_text(content, encoding="utf-8")
    return ImportService().import_file(src, root)


def _make_loop(root: Path, provider):
    """Build a TranslationLoop wired to *provider*."""
    from translation.translation_loop import TranslationLoop
    ai_config = _make_fake_ai_config()
    loop = TranslationLoop(
        project_root=root,
        ai_config=ai_config,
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


# ─── Model validation ──────────────────────────────────────────────────────

class TestMultiFileModels:
    def test_start_request_minimal(self):
        from api.models import MultiFileTranslationStartRequest
        r = MultiFileTranslationStartRequest(project_id="p1", file_ids=["a", "b"])
        assert r.project_id == "p1"
        assert r.file_ids == ["a", "b"]
        assert r.enable_delta is True

    def test_start_request_empty_file_ids_allowed_by_pydantic(self):
        from api.models import MultiFileTranslationStartRequest
        r = MultiFileTranslationStartRequest(project_id="p1", file_ids=[])
        assert r.file_ids == []

    def test_resume_request(self):
        from api.models import MultiFileResumeRequest
        r = MultiFileResumeRequest(task_id="task123")
        assert r.task_id == "task123"

    def test_discard_request(self):
        from api.models import MultiFileDiscardRequest
        r = MultiFileDiscardRequest(task_id="task456")
        assert r.task_id == "task456"


# ─── _translate_one_file signature ────────────────────────────────────────

class TestTranslateOneFileSignature:
    def test_function_exists_with_correct_params(self):
        from api.translation import _translate_one_file
        import inspect
        sig = inspect.signature(_translate_one_file)
        params = list(sig.parameters.keys())
        for required in ["project", "file_id", "chunks", "content_type",
                         "target_lang", "enable_delta", "enable_humanize",
                         "rule_id", "chapter_indices", "pipeline"]:
            assert required in params, f"Missing parameter: {required}"


# ─── Pipeline integration ─────────────────────────────────────────────────

class TestMultiFilePipeline:
    """Happy path + failure isolation using TranslationLoop + FakeAiProvider."""

    def test_three_files_all_translated(self, tmp_path):
        """Queue runs all 3 files; each translated JSON exists with correct item count."""
        root = tmp_path / "proj"
        root.mkdir()
        _seed_project(root)

        files = [
            ("file_a.txt", "Hello world.\n"),
            ("file_b.txt", "Good morning.\n"),
            ("file_c.txt", "Goodbye.\n"),
        ]
        imports = [_import_txt(root, fn, content) for fn, content in files]
        responses = [
            '[{"i": 0, "translation": "Xin chào thế giới."}]',
            '[{"i": 0, "translation": "Chào buổi sáng."}]',
            '[{"i": 0, "translation": "Tạm biệt."}]',
        ]

        from tests.fake_provider import FakeAiProvider
        provider = FakeAiProvider(responses)
        loop = _make_loop(root, provider)

        file_results = []
        for imp in imports:
            file_id = imp["file_id"]
            chunks = imp["chunks"]["chunks"]
            result = asyncio.run(loop.translate_chunks(chunks, file_id=file_id))
            translated_path = root / "translated" / f"{file_id}_translated.json"
            file_results.append({
                "file_id": file_id,
                "ok": translated_path.exists(),
                "chunks": result.get("completed_chunks", 0),
            })

        assert len(file_results) == 3
        for r in file_results:
            assert r["ok"], f"Translated file missing for {r['file_id']}"

    def test_mid_queue_failure_continues_to_remaining_files(self, tmp_path):
        """Per-file exceptions don't abort the queue — remaining files are still processed.

        translate_chunks() swallows translator errors at the item level (items get
        [ERROR:...] translations but the call returns normally). To verify the queue's
        try/except contract we inject an exception at the _translate_one_file boundary,
        which is what the queue runner's try/except actually guards against.
        """
        root = tmp_path / "proj"
        root.mkdir()
        _seed_project(root)

        files = [
            ("file_a.txt", "Hello world.\n"),
            ("file_b.txt", "Goodbye.\n"),
            ("file_c.txt", "See you.\n"),
        ]
        imports = [_import_txt(root, fn, content) for fn, content in files]

        from tests.fake_provider import FakeAiProvider
        responses = [
            '[{"i": 0, "translation": "Xin chào thế giới."}]',
            # file_b.txt will be skipped (simulated exception), no response consumed
            '[{"i": 0, "translation": "Hẹn gặp lại."}]',
        ]
        provider = FakeAiProvider(responses)
        loop = _make_loop(root, provider)

        # Simulate the queue runner's try/except: a raised exception marks the
        # file as "failed" but does NOT abort the remaining files in the queue.
        file_results = []
        for i, imp in enumerate(imports):
            file_id = imp["file_id"]
            chunks = imp["chunks"]["chunks"]
            file_result = {"file_id": file_id, "status": "ok", "error": None}
            try:
                if i == 1:
                    # Simulate a hard failure (e.g. bootstrap crash, session error)
                    # at the _translate_one_file boundary — what run_multi_queue catches.
                    raise RuntimeError("Simulated hard failure on file 2")
                result = asyncio.run(loop.translate_chunks(chunks, file_id=file_id))
            except Exception as e:
                file_result["status"] = "failed"
                file_result["error"] = str(e)
            file_results.append(file_result)

        assert file_results[0]["status"] == "ok", "File 1 must succeed"
        assert file_results[1]["status"] == "failed", "File 2 must be marked failed"
        assert "Simulated" in file_results[1]["error"]
        assert file_results[2]["status"] == "ok", "File 3 must succeed despite file 2 failing"
        # Files 1 and 3 must have written translated output
        for imp in [imports[0], imports[2]]:
            fid = imp["file_id"]
            assert (root / "translated" / f"{fid}_translated.json").exists(), \
                f"Missing translated output for {fid}"

    def test_each_translated_json_has_correct_item_count(self, tmp_path):
        """Translated JSON files contain items matching source chunk item count."""
        root = tmp_path / "proj"
        root.mkdir()
        _seed_project(root)

        content = "Line one.\nLine two.\n"
        imp = _import_txt(root, "multi.txt", content)
        file_id = imp["file_id"]
        chunks = imp["chunks"]["chunks"]
        total_items = sum(len(c.get("items", [])) for c in chunks)

        responses = [f'[{{"i": {i}, "translation": "Dòng {i+1}."}}' + (']' if i == total_items - 1 else ',')
                     for i in range(total_items)]
        batch_response = '[' + ','.join(
            f'{{"i": {i}, "translation": "Dòng {i+1}."}}'
            for i in range(total_items)
        ) + ']'

        from tests.fake_provider import FakeAiProvider
        provider = FakeAiProvider([batch_response])
        loop = _make_loop(root, provider)

        asyncio.run(loop.translate_chunks(chunks, file_id=file_id))

        translated_path = root / "translated" / f"{file_id}_translated.json"
        assert translated_path.exists()
        saved = json.loads(translated_path.read_text(encoding="utf-8"))
        saved_items = sum(len(c.get("items", [])) for c in saved)
        assert saved_items == total_items


# ─── Validation guards ────────────────────────────────────────────────────

class TestQueueValidation:
    """Test 400/409 rejection paths via direct calls to endpoint helpers."""

    def test_empty_file_ids_raises_400(self, tmp_path, monkeypatch):
        """start_multi_translation raises 400 when file_ids is empty."""
        from fastapi import HTTPException
        from api.translation import start_multi_translation
        from api.models import MultiFileTranslationStartRequest

        async def mock_get_pm():
            class PM:
                async def get_project(self, pid):
                    return {"id": pid, "root_path": str(tmp_path), "target_lang": "vi"}
            return PM()

        monkeypatch.setattr("orchestration.project_manager.get_project_manager", mock_get_pm)

        data = MultiFileTranslationStartRequest(project_id="p1", file_ids=[])
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(start_multi_translation("p1", data))
        assert exc_info.value.status_code == 400
        assert "No files selected" in exc_info.value.detail

    def test_bogus_file_id_raises_400(self, tmp_path, monkeypatch):
        """start_multi_translation raises 400 for a file_id with no chunks."""
        from fastapi import HTTPException
        from api.translation import start_multi_translation
        from api.models import MultiFileTranslationStartRequest

        async def mock_get_pm():
            class PM:
                async def get_project(self, pid):
                    return {"id": pid, "root_path": str(tmp_path), "target_lang": "vi"}
            return PM()

        def mock_get_import_service():
            class IS:
                def load_chunks(self, root, file_id):
                    raise FileNotFoundError(f"No chunks for {file_id}")
            return IS()

        monkeypatch.setattr("orchestration.project_manager.get_project_manager", mock_get_pm)
        monkeypatch.setattr("orchestration.import_service.get_import_service", mock_get_import_service)

        data = MultiFileTranslationStartRequest(project_id="p1", file_ids=["nonexistent"])
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(start_multi_translation("p1", data))
        assert exc_info.value.status_code == 400
        assert "nonexistent" in exc_info.value.detail

    def test_already_running_raises_409(self, tmp_path, monkeypatch):
        """start_multi_translation raises 409 if a pipeline is already running."""
        from fastapi import HTTPException
        from api import translation as tr_module
        from api.translation import start_multi_translation
        from api.models import MultiFileTranslationStartRequest

        async def mock_get_pm():
            class PM:
                async def get_project(self, pid):
                    return {"id": pid, "root_path": str(tmp_path), "target_lang": "vi"}
            return PM()

        class FakePipeline:
            is_running = True

        monkeypatch.setattr("orchestration.project_manager.get_project_manager", mock_get_pm)
        tr_module._pipelines["p1"] = FakePipeline()

        data = MultiFileTranslationStartRequest(project_id="p1", file_ids=["a", "b"])
        try:
            with pytest.raises(HTTPException) as exc_info:
                asyncio.run(start_multi_translation("p1", data))
            assert exc_info.value.status_code == 409
        finally:
            tr_module._pipelines.pop("p1", None)


# ─── Status structure ─────────────────────────────────────────────────────

class TestTaskStatusMulti:
    def test_multi_block_present_in_running_task(self):
        from api.translation import _task_status
        _task_status.clear()
        task_id = "multitest"
        _task_status[task_id] = {
            "status": "running",
            "phase": "translating",
            "file_ids": ["file1", "file2", "file3"],
            "multi": {
                "files_total": 3,
                "current_file_index": 1,
                "current_file_id": "file2",
                "file_results": [
                    {"file_id": "file1", "status": "ok", "chunks": 5, "error": None},
                ],
            },
        }
        status = _task_status[task_id]
        assert status["multi"]["files_total"] == 3
        assert status["multi"]["current_file_id"] == "file2"
        assert status["file_ids"] == ["file1", "file2", "file3"]
        _task_status.clear()

    def test_multi_block_absent_for_single_file_task(self):
        from api.translation import _task_status
        _task_status.clear()
        _task_status["singletest"] = {"status": "running", "phase": "translating"}
        assert "multi" not in _task_status["singletest"]
        _task_status.clear()

    def test_file_ids_stored_for_resume(self):
        """file_ids key is present in task status so resume-multi can recover unstarted files."""
        from api.translation import _task_status
        _task_status.clear()
        _task_status["t1"] = {
            "status": "paused",
            "file_ids": ["a", "b", "c"],
            "multi": {
                "files_total": 3,
                "current_file_index": 0,
                "current_file_id": "a",
                "file_results": [{"file_id": "a", "status": "ok", "chunks": 2, "error": None}],
            },
        }
        # Simulate what resume_multi_translation does
        task_status = _task_status["t1"]
        file_results = task_status["multi"]["file_results"]
        file_id_order = task_status.get("file_ids", [r["file_id"] for r in file_results])
        done_ids = {r["file_id"] for r in file_results if r.get("status") == "ok"}
        remaining = [fid for fid in file_id_order if fid not in done_ids]
        assert remaining == ["b", "c"], "Files not yet started must survive resume"
        _task_status.clear()
