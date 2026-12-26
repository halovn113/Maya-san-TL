# [PLAN] Pipeline Optimization — Token, Cost, Quality, Harness (Batch 1)

**Status**: Ready for implementation
**Scope**: Batch 1 only (big wins: token cut + quality guard + regression harness)
**Target executor**: DeepSeek (or any coding agent). Reviewer: Main agent.
**Verification**: must pass before yielding. No fixtures skipped.

---

## 0. Context — read these files before touching anything

MUST read in full and understand before editing:

- `backend/translation/translation_loop.py` — main loop, `_translate_single_chunk` (lines 431-554), `_format_glossary` (645-674), `_format_characters` (676-715)
- `backend/translator/translator_ai.py` — `_build_user_block` (351-360), `_check_translation_quality` (864-906), `_translate_batch_once` (553-631), `_clean_translation` (766-796)
- `backend/knowledge/knowledge_compiler.py` — `build` (88-129), `build_for_prompt` (131-300)
- `backend/translation/translation_cache.py` — `get`/`set` (53-149)
- `backend/humanizer/humanizer.py` — `_humanize_chunk` (146-243), `_parse_humanize_response` (245-305)
- `backend/director/delta_updater.py` — `update` (72-178), `_extract_with_ai` (185-218)
- `backend/director/ai_provider.py` — `OpenAICompatibleProvider.generate` (461-528)

Do NOT edit any file you have not read the relevant section of. If a referenced line number shifted, re-read the file — line numbers in this plan are anchors, not a contract.

---

## 1. Goals (acceptance — all must pass)

1. **Token**: per-chunk user-message tokens drop ≥30% on a chunk with ≥10 glossary terms and ≥3 characters. Asserted by a unit test counting chars of the assembled user block before/after.
2. **Quality**: `_check_translation_quality` rejects outputs that drop quotes the source had, outputs with leftover `⟦n⟧` tokens after unmask, and (for subtitle content_type) outputs whose line count != source line count.
3. **Regression harness**: a `pytest`-runnable suite under `backend/tests/` that exercises `translate_batch`, `_clean_translation`, `_check_translation_quality`, `_mask_locked_terms`/`_unmask_locked_terms`, `KnowledgeCompiler.build_for_prompt` output shape, and a humanizer parse path — using a `FakeAiProvider` returning canned JSON. No network, no model API key, < 3 seconds total.
4. **Zero behavior regressions on the happy path**: existing `translate_chunks` flow still produces identical cache keys for unchanged prompts; existing `_clean_translation` output for a no-quote input is byte-identical.

---

## 2. Hard prohibitions (FORBIDDEN — will reject PR)

- **DO NOT** add any new dependency to `backend/requirements.txt` or `frontend/package.json`.
- **DO NOT** create any new directory under `backend/` other than `backend/tests/` and `backend/tests/fixtures/`.
- **DO NOT** introduce a router library, a state machine library, or any new abstraction layer.
- **DO NOT** mock, stub, or fake `KnowledgeCompiler`, `WikiManager`, `DictionaryManager`, `SummaryManager`, `StyleManager` in the harness. Only `AiProvider` is fakeable — everything else runs for real against a temporary project root on disk in `tmp_path`.
- **DO NOT** call a real LLM from any test. Tests that require a model response MUST use `FakeAiProvider`.
- **DO NOT** rename public symbols: `TranslatorAI.translate`, `TranslatorAI.translate_batch`, `KnowledgeCompiler.build`, `KnowledgeCompiler.build_for_prompt`, `TranslationCache.get`, `TranslationCache.set`, `TranslationLoop.translate_chunks`. Existing callers in `api/translation.py` must keep working unchanged.
- **DO NOT** change the translation cache on-disk schema (the `.json` shape under `knowledge/cache/translation/`). Backward-compat with existing cached files MUST be preserved — orphan `prompt_fingerprint` handling is already tolerant (see `cache.py:98`).
- **DO NOT** widen `_build_system_prompt`'s signature. It is project-stable and cache-fingerprinted; any new input invalidates all cached translations project-wide.
- **DO NOT** touch `_PROMPT_PREFIX`, `_GENRE_BLOCKS`, `_SOURCE_LANG_BLOCKS`, `_CONTENT_TYPE_BLOCKS`, `_VI_DIALOGUE_BLOCK`, `_GENRE_TO_BLOCK`, `_BATCH_FORMAT`, or `_PROMPT_TAIL`. They are prompt content, out of scope.
- **DO NOT** "improve" `_clean_translation` heuristics (NFC, prefix strip, note strip). Only the quote block — which was already removed — stays removed. Adding quote-aware logic belongs in `_check_translation_quality`, NOT in `_clean_translation`.
- **DO NOT** silence or delete the `logger.warning`/`logger.error` calls. Logging must grow, not shrink.
- **DO NOT** edit `frontend/` in this batch. Zero frontend changes.
- **DO NOT** add `# type: ignore`, `# noqa`, or `# pylint: disable` to silence new warnings. Fix the code.
- **DO NOT** introduce `await asyncio.sleep` in the happy path.
- **DO NOT** add retry loops inside `_check_translation_quality` — it is pure and returns bool.
- **DO NOT** change `delta_updater.py` extraction prompt in this batch (the relationships fix landed already). Delta work here is limited to error logging/retry wrap, see §3.6.
- **DO NOT** delete `orchestration/pipeline.py` or `translator/context_builder.py` in this batch. Cleanup is a later batch.
- **DO NOT** add `cache_control` to OpenAI-compatible payloads in this batch. Provider-level caching is a later batch.
- **DO NOT** run `npm`, `docker`, `electron`, or any frontend command. Backend-only verification.

---

## 3. Tasks (execute in order; each is independently verifiable)

### 3.1 T1+T2 — Eliminate duplicate glossary/characters in user message AND call `KnowledgeCompiler.build()` exactly once per chunk

**Problem (current)**:
- `_translate_single_chunk` (translation_loop.py:453) calls `build_for_prompt` → which internally calls `build()` and returns `context` containing `## Key Terms` and `## Active Characters/Entities`.
- Then (line 469) it calls `self.compiler.build(...)` **again** to feed `compiler_output` to `_format_glossary`/`_format_characters`.
- Then `translate_batch` (line 514-515) passes `glossary=` and `characters=` formatted from that second `build()`.
- Inside `_translate_batch_once` (translator_ai.py:581), `_build_user_block(context, glossary, characters)` prepends `## Context` (which already contains Key Terms + Active Characters) and then appends `## Glossary ...` and `## Characters` (same data, different headers).

**Net result**: glossary and characters injected twice; `build()` runs twice per chunk.

**Fix — exact spec**:

1. `KnowledgeCompiler.build_for_prompt(self, chunk_text, chunk_id="", current_chapter=0) -> tuple[str, dict, CompilerOutput]`
   - Change return type to a 3-tuple: `(context, metadata, compiler_output)`.
   - Remove the `## Key Terms` block (currently lines 147-165) and the `## Active Characters/Entities` block (currently lines 167-191) from the assembled `context` string. They are now injected exclusively via `_build_user_block`'s `glossary`/`characters` params downstream.
   - Keep `metadata` shape identical to today (dictionary_version, wiki_version, style_version, summary_version, term_count, entity_count).
   - Return the `CompilerOutput` from the single internal `build()` call so callers reuse it.

2. `TranslationLoop._translate_single_chunk`:
   - Replace:
     ```python
     context, metadata = self.compiler.build_for_prompt(...)
     ...
     compiler_output = self.compiler.build(chunk_text=chunk_text, chunk_id=cid)
     ```
     with:
     ```python
     context, metadata, compiler_output = self.compiler.build_for_prompt(
         chunk_text=chunk_text,
         chunk_id=chunk.get("id", f"chunk_{chunk_index}"),
         current_chapter=ch_no,
     )
     ```
   - Delete the second `build()` call entirely.
   - Propagate: update `_format_glossary(metadata, compiler_output)` and `_format_characters(metadata, compiler_output)` call sites (they keep their signatures).

3. `_build_user_block(context, glossary, characters)` — keep signature and the three `## Context` / `## Glossary ...` / `## Characters` headers. The change is upstream: `context` no longer carries the duplicate blocks, so the assembled user block now has exactly one Key Terms section and one Characters section.

4. Update any other caller of `build_for_prompt` to unpack 3 values. Search for callers:
   ```
   search: build_for_prompt
   paths: backend/
   ```
   Each caller must become `context, metadata, compiler_output = self.compiler.build_for_prompt(...)` or use `_` for the unused slot. Do NOT leave a 2-tuple unpack anywhere.

**Acceptance**:
- A unit test asserts: assembled user block for a chunk with 12 terms + 4 characters contains the substring `"## Key Terms"` exactly once and `"## Active Characters/Entities"` (or `## Characters`) exactly once.
- `KnowledgeCompiler.build()` is invoked exactly once per `_translate_single_chunk` call (assert via a counter mock wrapping `build` — patch the bound method in the test).
- Cache key inputs (`prompt_fingerprint`, dictionary_version, wiki_version, style_version, source_hash) are byte-identical before/after — verify by running the harness on a fixed chunk and diffing `self.cache.set(...)` arguments.

---

### 3.2 Q1 — Extend `_check_translation_quality` with three new guards

**Current** (translator_ai.py:864-906): checks empty, source-echo, JSON-leak, thinking-leak, missing placeholder `⟦n⟧`, dominant-CJK-when-target-lacks-CJK.

**Add — in this order, before the final `return True`**:

1. **Quote preservation** (language-agnostic):
   ```python
   src_q = source_text.count('"')
   tgt_q = text.count('"')
   if src_q >= 2 and tgt_q < src_q - 1:
       # The source had meaningful quoted speech; the translation dropped ≥2 quotes.
       return False
   ```
   Rationale: allow the model to merge two adjacent quoted utterances into one (−1), but not collapse a dialogue scene to zero. Threshold `src_q - 1` tolerates stylistic merge; anything stricter breaks short dialogue.

2. **Subtitles line-count** — only when a `content_type` indicates subtitles. Extend the method signature:
   ```python
   def _check_translation_quality(self, text, source_text, target_lang, *, content_type: str = "") -> bool:
   ```
   Then:
   ```python
   if content_type in ("subtitle", "srt", "ass", "vtt"):
       src_lines = source_text.count("\n") + 1
       tgt_lines = text.count("\n") + 1
       if src_lines != tgt_lines:
           return False
   ```
   Update every call site (`translate` line 449, 463, 473; `_translate_batch_once` line 603, 622) to forward `content_type`. The `TranslatorAI.translate` already receives `content_type`; pass it through. `_translate_batch_once` already receives `content_type`.

3. **Leftover locked-term tokens** — this lives on the **loop side**, not inside `_check_translation_quality`, because the quality check runs on masked text and the unmask happens after. Implement in `TranslationLoop._translate_single_chunk` after `_unmask_locked_terms`:
   ```python
   leftover = re.findall(r"⟦\s*\d+\s*⟧", translation_text)
   if leftover:
       logger.warning(f"Chunk {chunk_id}: {len(leftover)} placeholder token(s) survived unmasking: {leftover[:3]}")
   ```
   Do NOT raise — log only. Raising would drop a translation that is otherwise usable. This is observability, not a guard.

**Acceptance**:
- Unit test: `_check_translation_quality('"Hello," he said.', 'Anh ấy nói "chào".', 'vi')` → True (quotes preserved).
- Unit test: `_check_translation_quality('Hello, he said.', 'Anh ấy nói chào.', 'vi')` → True (no quotes to preserve).
- Unit test: `_check_translation_quality('"A" and "B"', 'A và B', 'vi')` → False (src_q=4, tgt_q=0, dropped ≥2).
- Unit test (subtitle): `_check_translation_quality('a\nb\nc', 'x\ny', 'vi', content_type='srt')` → False (line count mismatch 3≠2).
- Unit test (novel): `_check_translation_quality('a\nb\nc', 'x\ny\nz', 'vi', content_type='novel')` → True (line count not enforced for novels).
- Existing no-quote happy path still passes (regression).

---

### 3.3 B1 — Regression harness under `backend/tests/`

**Layout**:
```
backend/tests/
  __init__.py                      # empty
  conftest.py                      # pytest fixtures: tmp_project_root, build_compiler, fake_ai_config
  fake_provider.py                 # FakeAiProvider implementing AiProvider.generate()
  test_clean_translation.py
  test_check_quality.py
  test_mask_unmask.py
  test_parse_batch.py
  test_translate_batch_count.py
  test_knowledge_compiler_prompt.py
  test_humanizer_parse.py
  test_pipeline_invariants.py      # end-to-end-ish: KnowledgeCompiler → mask → translate_batch(Fake) → unmask → assert
  fixtures/
    batch_ok.json
    batch_unescaped_quotes.json
    batch_count_mismatch.json
    chunk_dialogue.txt
    chunk_subtitle.txt
```

**MUST** add `pytest` to `backend/requirements.txt`? — **No.** Tests run with `python -m pytest` against the already-installed pytest; if missing, document `pip install pytest` in the plan's "Verify" section, not in requirements. (Spec prohibiting dependency changes overrides.)

Wait — revise: pytest is a test-only dep. Add it under an **optional** extra in requirements.txt is forbidden by §2. So: do not add to requirements.txt at all; the reviewer (Main) will install pytest locally to run the suite. Document this in §5.

**`FakeAiProvider` spec** (`fake_provider.py`):
- Subclass `AiProvider` from `backend.director.ai_provider`.
- Constructor: `FakeAiProvider(responses: list[str] | dict[str, str], model="fake-model")`.
- `responses` semantics:
  - If `list[str]`: returned in order, one per `generate()` call; raise `IndexError` if exhausted (so tests detect under/over-call).
  - If `dict[str, str]`: keyed by a substring of `user_prompt` (first match wins). Lets a test script both batch-response and single-item retry responses from one provider.
- `async def generate(self, system_prompt, user_prompt, **kwargs) -> str`: pop the next response (or lookup by substring), record `(system_prompt, user_prompt, kwargs)` in `self.calls` for assertions, return the canned string.
- `async def close(self)`: no-op.
- No `generate_with_tools` needed for this batch; raise `NotImplementedError` if called (so we catch accidental tool-call paths).
- `model` property returns the configured `model` string.

**Test cases — minimum** (add more if needed, but these MUST exist):

`test_clean_translation.py`:
- `'"Chào"' → '"Chào"'` (the regression for the quote-stripping bug we already fixed — locking it in).
- `'TEXT\n\n(Note: foo)' → 'TEXT'` (note strip).
- `'- - -\n thinking'` with and without ` Dach..." → assert strip removes ` Dach` but keeps text after.
- `'```json\n[{"i":0,"translation":"x"}]\n```'` fed through `_parse_batch_response` returns one entry.

`test_check_quality.py`:
- All Q1 acceptance cases from §3.2.
- Existing guard still rejects empty, source-echo, `[{`-leak.

`test_mask_unmask.py`:
- Round-trip: `mask("John", [("John","Locke")]) → text contains "⟦0⟧"`; `unmask(...)` recovers `"Locke"`.
- Two distinct terms map to two distinct tokens; same term twice in one chunk → same token both times.
- Tolerant unmask: `⟦ 0 ⟧` (spaces) still substitutes.

`test_parse_batch.py`:
- `batch_ok.json` parses to N entries.
- `batch_unescaped_quotes.json` raises `ValueError` (NOT silent empty list — this is the bug class that caused masked_items regression).
- `batch_count_mismatch.json` (3 items expected, 2 returned) raises `ValueError`.

`test_translate_batch_count.py`:
- With `FakeAiProvider` returning a well-formed N-item JSON array, `translate_batch` returns exactly N `{**item, "translation":...}` dicts.
- With provider returning a broken array (so `_translate_batch_once` raises), `translate_batch` falls through to mini-batch and finally item-by-item, and the output count still equals N (using a provider that replies correctly on the single-item path — see dict-keyed provider).

`test_knowledge_compiler_prompt.py`:
- `build_for_prompt` returns a 3-tuple.
- `context` does NOT contain `"## Key Terms"` and does NOT contain `"## Active Characters"` (the duplicate was removed).
- `metadata` keeps `term_count` and `entity_count`.
- `compiler_output.relevant_dictionary` and `relevant_wiki` are populated for a chunk containing seeded terms.

`test_humanizer_parse.py`:
- `_parse_humanize_response` on `[{"i":0,"translation":"a"},{"i":1,"translation":"b"}]` → `["a","b"]`.
- Plain string array `["a","b"]` → `["a","b"]`.
- Short response (2 expected, 1 returned) → backfilled to length 2 (last entry empty string).

`test_pipeline_invariants.py` (the big one):
- Build a `TranslationLoop` against a real tmp project root (`tmp_path`), seed `DictionaryManager` with 3 terms (one LOCKED: `("John","John")`, one term `("hello","chào")`), seed `WikiManager` with 2 characters, swap `self.translator._provider` with `FakeAiProvider` returning a canned batch JSON whose translations echo the placeholder tokens verbatim and preserve quotes.
- Run `_translate_single_chunk` on a 4-item chunk containing quoted dialogue and `"John"`.
- Assert:
  - `len(results) == 4`.
  - Every result `r["translation"]` is non-empty.
  - Quoted source items → translation still contains `'"'` (quote preserved through the whole pipeline with the FakeAi canned reply).
  - `John` appears in every translation where the source had `John` (unmask round-trip).
  - The assembled `{**item, "translation":...}` items all carry `"model"` == `"fake-model"`.

**Fixtures**: plain JSON/txt files; keep them small and obviously correct. Do NOT use copyrighted text.

**Acceptance**:
- `python -m pytest backend/tests/ -q` from repo root exits 0 in < 3 seconds with no network.
- Every test function has a `docstring` stating the invariant it locks.
- No test imports `httpx`, `pytest_asyncio` beyond the event-loop fixture in conftest, or any real provider class.

---

### 3.4 Q2 — Observability for leftover placeholders

Already specified in §3.2 step 3. Implement inline with T1+T2 since it touches the same function. Single-edit task.

---

### 3.5 S4 — Provider HTTP timeout (defensive, small)

**Current**: `OpenAICompatibleProvider.client` (ai_provider.py ~448) builds an `httpx.AsyncClient` with no timeout — a stalled provider hangs the loop indefinitely.

**Fix**:
- Add `timeout=httpx.Timeout(120.0, connect=15.0)` to the `httpx.AsyncClient(...)` construction in `OpenAICompatibleProvider.client` (and the equivalent in `AnthropicProvider.client` if present and equally bare).
- Make values configurable via `RoleConfig`? — **No.** Out of scope; hard-code 120s/15s for this batch.

**Acceptance**:
- Unit test: `OpenAICompatibleProvider` instance has `client.timeout.connect == 15.0` and `client.timeout.read == 120.0`. (httpx exposes `Timeout` as attributes.)
- No behavior change on the happy path.

---

### 3.6 B3 — Delta update error observability

**Current**: `TranslationLoop.translate_chunks` (line 315) does:
```python
asyncio.create_task(self.delta_updater.update(delta_chunk, res["items"]))
```
Fire-and-forget; if the task raises, the exception is swallowed by asyncio.

**Fix**:
- Wrap with a small helper inside `TranslationLoop`:
  ```python
  async def _safe_delta(self, chunk, items):
      try:
          await self.delta_updater.update(chunk, items)
      except Exception as e:
          logger.error(f"DirectorDelta failed for chunk {chunk.get('id','?')}: {e}", exc_info=True)
  ```
- Replace `asyncio.create_task(self.delta_updater.update(...))` with `asyncio.create_task(self._safe_delta(delta_chunk, res["items"]))`.
- Do NOT add retry. Do NOT await. Keep fire-and-forget semantics.

**Acceptance**:
- Unit test: `DirectorDelta.update` raising propagates to a `logger.error` call (use `caplog`), and the loop continues to the next chunk (no exception bubbles to `translate_chunks`).

---

## 4. Out of scope for Batch 1 (do NOT implement)

- T3 (cache_control for OpenAI-compat — Batch 2)
- S1 (parallelism bump — Batch 2, needs rate-limit measurement)
- S2 (humanizer skip cache hit — Batch 2)
- T4 (summary trim — Batch 2)
- T5 (KB gate — Batch 2)
- X1 (translation memory reuse — Batch 3)
- X2/X3/X4 — later batches
- Q5 (humanizer line-count check — Batch 2)
- C1 (delete `pipeline.py`/`context_builder.py` — Batch 3)
- Lớp 2 eval harness with golden corpus — separate plan

---

## 5. Verify (reviewer will run these — you must run them first and paste output)

Run from repo root:

```
cd backend
python -c "import ast; ast.parse(open('translation/translation_loop.py').read()); ast.parse(open('translator/translator_ai.py').read()); ast.parse(open('knowledge/knowledge_compiler.py').read()); ast.parse(open('director/ai_provider.py').read()); print('syntax OK')"
python -m pytest tests/ -q
cd ..
```

Expected:
- `syntax OK`
- `N passed in <Ns` where N is the count of test functions you wrote, Ns under 3 seconds.

If pytest is not installed, run once: `pip install pytest` (this is a reviewer/env install, NOT a change to `requirements.txt`).

Also self-check:
- `git diff --stat` shows only: `translation/translation_loop.py`, `translator/translator_ai.py`, `knowledge/knowledge_compiler.py`, `director/ai_provider.py`, and the new `tests/` tree. If any other file appears, explain why or revert it.

---

## 6. Reviewer checklist (what Main will verify)

- [ ] All §1 acceptance assertions pass.
- [ ] §2 prohibitions: zero violations (grep the diff for forbidden tokens: `cache_control`, `noqa`, `type: ignore`, frontend files, new module-level classes besides `FakeAiProvider`).
- [ ] `_build_system_prompt` signature unchanged.
- [ ] `TranslationCache.get`/`set` schema unchanged.
- [ ] `build_for_prompt` now returns a 3-tuple and every caller unpacks 3.
- [ ] Assembled user block contains `## Key Terms` and `## Characters` headers exactly once each (verified by test).
- [ ] `KnowledgeCompiler.build` called ≤1 time per `_translate_single_chunk` (verified by counter test).
- [ ] `_check_translation_quality` signature change (`content_type` kwarg) propagated to all 5 call sites.
- [ ] `httpx.Timeout` applied and asserted.
- [ ] Delta failure logs, does not raise.
- [ ] No new prompts added, no existing prompts edited.
- [ ] Tests run offline in <3s.