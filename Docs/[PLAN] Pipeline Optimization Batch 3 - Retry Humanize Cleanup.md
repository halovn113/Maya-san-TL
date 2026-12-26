# [PLAN] Pipeline Optimization — Batch 3 (Retry, Humanize Guard, Dead-Path Cleanup)

**Status**: Ready for implementation
**Scope**: Batch 3 — retry tuning, humanizer line-count guard, remove dead code paths
**Target executor**: DeepSeek (or any coding agent). Reviewer: Main agent.
**Prerequisite**: Batch 1 + Batch 2 committed. 60-test harness green.

---

## 0. Context — read these before editing

MUST read and understand:

- `backend/translation/translation_loop.py` — `__init__` (88-92 `retry_backoff_seconds`), `_translate_with_backoff` (397-429)
- `backend/humanizer/humanizer.py` — `_parse_humanize_response` (252-312), `humanize_file` (85-137), `_humanize_chunk` (146-250)
- `backend/orchestration/pipeline.py` — full file (dead path v0.1)
- `backend/orchestration/__init__.py` — `__getattr__` shim for `TranslationPipeline`
- `backend/translator/context_builder.py` — full file (dead path, only used by pipeline.py)
- `backend/translator/__init__.py` — exports `ContextBuilder`
- `backend/api/translation.py` — line 17 `_pipelines: dict[str, "TranslationPipeline"] = {}` (stale type hint)
- `backend/translation/translation_cache.py` — cache `get`/`set` for X1 understanding (NOT modified this batch)

Do NOT edit any file you have not read.

---

## 1. Goals (acceptance — all must pass)

1. **S3 — Retry backoff tuned**: default `retry_backoff_seconds` changes from `[2, 5, 10]` to `[1, 3, 7]`. Unit test asserts the new default and that explicit override still works.
2. **Q5 — Humanizer line-count guard**: `_parse_humanize_response` raises `ValueError` when the parsed result length != `expected`. `humanize_file` catches this per-chunk, logs a warning, keeps the draft (existing fallback behavior). Unit test: short response (2 expected, 1 returned) → ValueError at parse level; humanize_file catches → keeps draft, no crash.
3. **C1 — Dead-path cleanup**: `TranslationPipeline`, `ContextBuilder`, `pipeline.py`, `context_builder.py` removed. `orchestration/__init__.py` shim removed. `translator/__init__.py` no longer exports `ContextBuilder`. `api/translation.py` type hint fixed. No import errors anywhere. All 60 tests still green.
4. **Zero regression**: cache key inputs, prompt content, parallelism, all Batch 1/2 features intact.

---

## 2. Hard prohibitions (FORBIDDEN — will reject PR)

- **DO NOT** add any dependency.
- **DO NOT** touch `_build_system_prompt`, prompt blocks, `prompt_fingerprint`, cache schema.
- **DO NOT** change `TranslationCache.get`/`set` signatures.
- **DO NOT** rename `TranslatorAI.translate*`, `KnowledgeCompiler.build*`, `TranslationLoop.translate_chunks`, `Humanizer.humanize_file`.
- **DO NOT** change the humanizer retry to anything more than "log + keep draft" (no multi-retry loop for humanizer).
- **DO NOT** change the backoff for non-transient errors (keep immediate `raise`).
- **DO NOT** add `await asyncio.sleep` anywhere new except the existing backoff slot.
- **DO NOT** delete `backend/consistency/`, `backend/learning/`, or any other module — ONLY `orchestration/pipeline.py` and `translator/context_builder.py`.
- **DO NOT** remove `TranslationState` enum if other code references it — check first; if orphaned, remove with pipeline.py.
- **DO NOT** edit frontend.
- **DO NOT** use `# type: ignore` / `# noqa`.
- **DO NOT** call a real LLM from any test. Use `FakeAiProvider` for humanizer tests; pure unit tests for backoff.
- **DO NOT** mock `KnowledgeCompiler`/`WikiManager`/`DictionaryManager`/`SummaryManager`/`StyleManager`.
- **DO NOT** touch X1 (translation memory reuse) — deferred to a future batch.

---

## 3. Tasks

### 3.1 S3 — Retry backoff default `[1, 3, 7]`

**File**: `backend/translation/translation_loop.py`
**Line**: 88-92

Current:
```python
self.retry_backoff_seconds = (
    retry_backoff_seconds
    if retry_backoff_seconds is not None
    else [2, 5, 10]
)
```

Change the default list from `[2, 5, 10]` to `[1, 3, 7]`. Keep the override logic identical.

**Acceptance**:
- New test `test_retry_backoff.py`:
  - `TranslationLoop(..., retry_backoff_seconds=None)` → `loop.retry_backoff_seconds == [1, 3, 7]`.
  - `TranslationLoop(..., retry_backoff_seconds=[5, 10, 20])` → `loop.retry_backoff_seconds == [5, 10, 20]`.
- Existing `_translate_with_backoff` still retries `len(backoffs)` times then raises.

### 3.2 Q5 — Humanizer line-count guard

**File**: `backend/humanizer/humanizer.py`

**Step 1**: In `_parse_humanize_response` (252-312), AFTER building `result` (line 296-309) and BEFORE the final `return result`, add:

```python
filled = sum(1 for r in result if r)
if filled != expected:
    raise ValueError(
        f"Humanize response count mismatch: expected {expected}, got {filled} non-empty entries"
    )
```

Rationale: the existing backfill fills with `""`, so `len(result) == expected` always (it's pre-allocated). The real invariant is "every slot filled" — partial responses are garbage. Raise so the caller can keep the draft.

**Step 2**: Verify `humanize_file` (line 114-122) already catches exceptions from `_humanize_chunk` (which calls `_parse_humanize_response`). The existing `except Exception as e: ... revised = None` path handles it. Confirm it logs a warning and `continue`s (keeps draft). No change needed if already correct — just verify.

If the existing catch is too broad (catches everything silently), tighten the log message to mention "line count mismatch" — but do NOT add a separate retry.

**Acceptance**:
- New test `test_humanizer_linecount.py`:
  - `_parse_humanize_response('[{"i":0,"translation":"a"}]', expected=2)` raises `ValueError` (2 expected, 1 non-empty).
  - `_parse_humanize_response('[{"i":0,"translation":"a"},{"i":1,"translation":"b"}]', expected=2)` returns `["a", "b"]` (pass).
  - `humanize_file` with a FakeAiProvider that returns a short response: result `{"ok": True}`, saved file keeps the draft translation (not the short garbage), no crash.

### 3.3 C1 — Dead-path cleanup

**Order matters. Follow exactly.**

**Step 1 — Fix `api/translation.py` type hint** (line 17):
```python
_pipelines: dict[str, "TranslationPipeline"] = {}
```
Change to:
```python
_pipelines: dict[str, "TranslationLoop"] = {}
```
Add `# type: ignore` is FORBIDDEN — use the real class. Since `TranslationLoop` is imported lazily inside `_get_or_create_pipeline`, use a forward-reference string `"TranslationLoop"` (same style as the current `"TranslationPipeline"` string). No new import needed at module level.

**Step 2 — Remove `orchestration/__init__.py` shim** (lines 11-23):
Delete the `__getattr__` function and remove `"TranslationPipeline"` from `__all__`. Keep the other exports (`ProjectManager`, `SessionManager`, etc.). Do NOT delete the warning import or break other entries.

**Step 3 — Remove `orchestration/pipeline.py`** entirely.

**Step 4 — Remove `translator/context_builder.py`** entirely.

**Step 5 — Fix `translator/__init__.py`**: remove `ContextBuilder` from import and `__all__`.

**Step 6 — `TranslationState` is orphaned (verified)**: it is only referenced inside `pipeline.py` (Main pre-checked via grep — no other file imports or uses it). It dies with the file. Do NOT create a replacement module or extract it.

**Step 7 — Verify no import errors**: run a grep/import smoke test.

**Acceptance**:
- `python -c "import orchestration; import translator; import api.translation; print('imports OK')"` succeeds.
- `python -c "from orchestration import TranslationPipeline"` raises `AttributeError` (no longer exported).
- `python -c "from translator import ContextBuilder"` raises `ImportError`/`AttributeError`.
- New test `test_dead_path_removed.py`:
  - `import orchestration.translation_loop` (or the correct module) succeeds.
  - `pytest.raises(ImportError, match='ContextBuilder'): from translator import ContextBuilder` — or assert `"ContextBuilder" not in translator.__all__`.
  - `"TranslationPipeline" not in orchestration.__all__`.
- All 60 existing tests pass.

---

## 4. Out of scope for Batch 3

- X1 (translation memory reuse — needs auto-populate; future batch)
- X2/X3/X4 (batch humanize, model switching, prev-context token cap)
- Lớp 2 eval harness (corpus + golden)
- Any new prompt content

---

## 5. Verify (run before yielding)

From repo root:
```
cd backend
python -c "import ast; [ast.parse(open(f,encoding='utf-8').read()) for f in ['translation/translation_loop.py','humanizer/humanizer.py','orchestration/__init__.py','translator/__init__.py','api/translation.py']]; print('syntax OK')"
python -c "import orchestration, translator, api.translation; print('imports OK')"
python -m pytest tests/ -q
git diff --stat
git status --porcelain backend/
```

Expected:
- `syntax OK`
- `imports OK`
- All previous tests + new tests pass, < 4s, offline.
- `git diff --stat` shows: `translation/translation_loop.py`, `humanizer/humanizer.py`, `orchestration/__init__.py`, `translator/__init__.py`, `api/translation.py`, new `tests/`. Deleted files: `orchestration/pipeline.py`, `translator/context_builder.py`.

---

## 6. Reviewer checklist (what Main will verify)

- [ ] S3: default backoff is `[1, 3, 7]`; explicit override works; non-transient errors still raise immediately.
- [ ] Q5: `_parse_humanize_response` raises `ValueError` on count mismatch; `humanize_file` catches + keeps draft + logs.
- [ ] Q5: no humanizer retry loop added (only one attempt, then keep draft).
- [ ] C1: `pipeline.py` and `context_builder.py` deleted.
- [ ] C1: `orchestration/__init__.py` no longer has `__getattr__` shim or `"TranslationPipeline"` in `__all__`.
- [ ] C1: `translator/__init__.py` no longer exports `ContextBuilder`.
- [ ] C1: `api/translation.py` type hint is `"TranslationLoop"`.
- [ ] C1: `TranslationState` handled (removed if orphaned, extracted if referenced).
- [ ] C1: `import orchestration, translator, api.translation` succeeds.
- [ ] Existing 60 tests green; new tests green.
- [ ] No prompt/cache/pipeline-loop behavioral changes.
- [ ] No frontend changes, no new deps.
- [ ] No `type: ignore` / `noqa`.