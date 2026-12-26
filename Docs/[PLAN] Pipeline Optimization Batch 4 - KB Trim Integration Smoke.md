# [PLAN] Pipeline Optimization — Batch 4 (KB Trim + Integration Smoke)

**Status**: Ready for implementation
**Scope**: Batch 4 — final cleanup + a single end-to-end integration test stitching Batches 1-3
**Target executor**: DeepSeek. Reviewer: Main.
**Prerequisite**: Batches 1-3 committed. 70-test harness green.

---

## 0. Why this batch is small (and what we deliberately dropped)

The earlier batches extracted the real wins. The remaining candidates were re-evaluated and most are NOT worth a code change:

- **X1 (translation-memory reuse)** — **DROPPED**. `global_learning_manager` already covers cross-project TM (terms/patterns scoped by lang+genre, injected via `KnowledgeCompiler.build_for_prompt` lines 217-287), and `prev_lines` (Batch 1) covers same-project continuity. Auto-populating `translation-memory.json` would duplicate storage for no new signal.
- **X3 (delta on a cheap model)** — **DROPPED**. Delta already reads `ai_config.get_role_config("director")` (delta_updater.py:68). If a user wants cheap delta, they configure the `director` role to a small model — no code change benefits anyone, and we should not silently override their config.
- **X4 (prev-context token-cap)** — **DROPPED**. Prev-lines is line-count-capped (3 subtitle / 2 novel). Gains only materialize on very long single paragraphs, which the chunker already splits. Net benefit too small for the added complexity.
- **X2 (KB trim)** — **KEPT, minimal**. KB `max_chars` currently 1500; bring to 800. ~175 tokens/chunk saved, stacks across long projects. Single-line change.
- **Integration smoke** — **ADDED**. One end-to-end test that stitches the Batches 1-3 invariants through one realistic chunk. Catches regressions where individual tests pass but the pipeline composition breaks (the masked-items bug class, the prev_lines deletion class).

---

## 1. Goals (acceptance — all must pass)

1. **X2 — KB snippets cap to 800 chars**: `KnowledgeCompiler._get_kb_snippets` calls `kb.get_snippets(max_chars=800)` (was 1500). `get_snippets`'s own default stays 1500 (do not change the function default — only the override site). Unit test asserts the recorded `max_chars`.
2. **Integration smoke**: a new `test_integration_smoke.py` runs a real `TranslationLoop` against a tmp project, with a `FakeAiProvider` that serves a well-formed batch and a broken batch (forcing fallback), plus a `Humanizer` over the result. Asserts the union of B1-B3 invariants in one flow:
   - result count == input count (B1 masked-items regression class)
   - quotes preserved end-to-end (B1 Q1 regression class)
   - locked term `John` round-trips through mask/unmask
   - no leftover `⟦n⟧` tokens
   - `## Previous Translation` header appears in the context of chunk N+1 (B1 prev_lines regression class)
   - humanizer count-mismatch keeps draft (B3 Q5 regression class)
   - `build_for_prompt` returns 3-tuple (B1 T1/T2)
3. **Zero regression**: all 70 existing tests still green; cache key inputs unchanged; no prompt edits.

---

## 2. Hard prohibitions (FORBIDDEN — will reject PR)

- **DO NOT** add any dependency.
- **DO NOT** touch `_build_system_prompt`, prompt blocks, `prompt_fingerprint`, cache schema.
- **DO NOT** change `TranslationCache.get`/`set` signatures.
- **DO NOT** rename public symbols.
- **DO NOT** change `get_snippets`'s signature or its default `max_chars=1500`. Only the override call in `_get_kb_snippets`.
- **DO NOT** auto-populate `translation-memory.json`. X1 is dropped — duplicating storage is a violation.
- **DO NOT** add token-cap logic to `prev_lines`. X4 is dropped.
- **DO NOT** add model-switch logic to delta. X3 is dropped.
- **DO NOT** edit frontend, add `noqa`/`type: ignore`, mock `KnowledgeCompiler`/`WikiManager`/etc. (only `AiProvider` is fakeable).
- **DO NOT** call a real LLM from any test. Use `FakeAiProvider`.
- **DO NOT** add retry loops or `asyncio.sleep` to the happy path.
- **DO NOT** edit any test added in B1-B3 except where the new smoke test genuinely overlaps and you consolidate (then delete the redundant half-test, do not leave both).

---

## 3. Tasks

### 3.1 X2 — KB snippets cap to 800 chars

**File**: `backend/knowledge/knowledge_compiler.py`
**Line**: ~314 (the `_get_kb_snippets` body calling `kb.get_snippets(..., max_chars=1500)`)

Change the `max_chars=1500` argument to `max_chars=800`. Leave `max_snippets=3` and everything else.

**Acceptance**:
- New test `test_kb_trim.py` (or fold into `test_knowledge_compiler_prompt.py`):
  - Patch `kb_manager.get_kb_manager` (or `KnowledgeBaseManager.get_snippets`) to a recorder; `compiler.build("matched text", "id")`; assert recorder saw `max_chars == 800`. Keep `max_snippets == 3`.

### 3.2 Integration smoke

**File**: `backend/tests/test_integration_smoke.py`

Builds a full tmp project with:
- seeded `DictionaryManager`: locked `("John","John")` + `("hello","chào")`; 2 wiki characters
- `TranslationLoop` with `FakeAiProvider` wired into `translator._provider`
- 2 chunks: chunk A with 4 quoted-dialogue items containing "John"; chunk B similar
- Provider responses: a well-formed batch for chunk A; a broken JSON for chunk B first call (forces `_translate_batch_once` to raise and `translate_batch` to fall through to mini-batch), then well-formed single-item replies.

**Assertions (one chunk_N flow)**:
1. `len(result["items"]) == 4` for every chunk
2. every `item["translation"]` non-empty
3. `'"'` present in every quoted source item's translation
4. `"John"` in translations where source had `"John"` (unmask round-trip)
5. no `⟦` or `⟧` in any translation
6. `build_for_prompt` called once per chunk (counter); returns 3-tuple

**Assertions (cross-chunk)**:
7. chunk B's context (captured via provider.calls) contains `## Previous Translation` and at least one of chunk A's translated lines (prev_lines injection)

**Assertions (humanizer composition)**:
8. Run `Humanizer.humanize_file` over the `_translated.json` produced by the loop, with a provider that returns a 1-item response for a 2-item chunk (count mismatch). Assert `result["ok"] is True`, and the saved file still carries the original draft (no crash, draft kept per B3 Q5).

**Acceptance**: test passes offline in < 3s with FakeAiProvider; uses real `KnowledgeCompiler`/`WikiManager`/`DictionaryManager` against `tmp_project_root`.

---

## 4. Out of scope (will NOT implement)

- X1 (TM auto-populate / reuse) — covered by global learning + prev_lines
- X3 (delta model switch) — config-only, no code win
- X4 (prev-context token-cap) — diminishing returns
- Lớp 2 eval harness (corpus + golden) — separate plan if ever needed
- Any prompt edit

---

## 5. Verify (run before yielding)

```
cd backend
python -c "import ast; ast.parse(open('knowledge/knowledge_compiler.py',encoding='utf-8').read()); print('syntax OK')"
python -m pytest tests/ -q
git diff --stat
```

Expected:
- `syntax OK`
- All previous 70 + new tests pass, < 4s, offline.
- `git diff --stat` shows: `knowledge/knowledge_compiler.py`, new `tests/test_kb_trim.py` (or edit to existing compiler test file), new `tests/test_integration_smoke.py`. No other source files.

---

## 6. Reviewer checklist (what Main will verify)

- [ ] X2: `max_chars=800` at the call site; `get_snippets` own default untouched.
- [ ] Integration smoke asserts all 8 invariants; uses real managers + `tmp_project_root`.
- [ ] No TM auto-populate, no token-cap prev-lines, no delta model switch.
- [ ] All 70 prior tests green; new tests green.
- [ ] No prompt/cache changes; no frontend; no deps; no `noqa`/`type:ignore`.