# [PLAN] Pipeline Optimization — Batch 2 (Speed, Cost, Trim)

**Status**: Ready for implementation
**Scope**: Batch 2 — speed + cost wins that were deferred from Batch 1
**Target executor**: DeepSeek (or any coding agent). Reviewer: Main agent.
**Prerequisite**: Batch 1 (`8998fe0` + `38ae3ae` + `c4d900c`) MUST be on the working tree. The 47-test harness MUST be green before starting.

---

## 0. Context — read these before editing

MUST read and understand (re-read if line numbers shifted):

- `backend/translation/translation_loop.py` — `__init__` (47-98) where `max_parallel` is derived; `translate_chunks` (153-362) wave loop; `_translate_single_chunk` (431-555)
- `backend/humanizer/humanizer.py` — `humanize_file` (64-142) chunk loop, no cache skip
- `backend/memory/summary.py` — `get_chapter_context` (55-73), hardcoded `max_chars=1500` and `count=2`
- `backend/knowledge/knowledge_compiler.py` — `build` (88-129) calls `summary.get_chapter_context(max_chars=1000)`; `_apply_token_cap` (255-292)
- `backend/director/ai_provider.py` — `OpenAICompatibleProvider.generate` (461-528), `_build_sampling_payload` (324+), `PROVIDER_PRESETS` (66-107) — note which providers are `"type": "cloud"` vs `"local"`
- `backend/translation/translation_cache.py` — `get`/`set` (53-149), cache key includes `prompt_fingerprint`

Do NOT edit any file you have not read the relevant section of.

---

## 1. Goals (acceptance — all must pass)

1. **S1 — Parallelism**: cloud providers default to `max_parallel=4` (was 3). Local stays 1. A unit test asserts the derived value for a cloud RoleConfig and a local RoleConfig.
2. **S2 — Humanizer skips cache-only chunks**: when every item in a chunk has `"model": "cache"` (i.e. the draft IS the cached translation, already humanized in a prior run), `humanize_file` skips the LLM call for that chunk. A chunk with ≥1 non-cache item still humanizes normally. Unit-tested via FakeAiProvider call-count assertion.
3. **T4 — Summary trim is token-budget aware**: `SummaryManager.get_chapter_context(max_chars=...)` keeps current behavior, but `KnowledgeCompiler.build` now passes `max_chars=600` (was 1000). A unit test asserts the compiler calls `get_chapter_context(max_chars=600)` (patch the bound method with a recorder).
4. **T5 — KB snippets header gated**: `build_for_prompt` only emits the `## Built-in Knowledge` header when `kb_snippets` is non-empty (already true) AND only calls `_get_kb_snippets` when the chunk has content. No empty-header emissions. Unit test: empty chunk → no `## Built-in Knowledge` in context.
5. **T3 — Provider prompt-cache opt-in (gated)**: OpenAI-compatible `generate` adds `cache_control` to the system message ONLY for providers known to accept it (deepseek, openrouter). Others unaffected. Provider list is a module-level frozenset. Unit test: cloud-deepseek payload has `cache_control`; cloud-openai payload does NOT; local-ollama payload does NOT.
6. **Zero regression**: all 47 existing tests still pass; cache key inputs (`prompt_fingerprint`, versions, source_hash) unchanged.

---

## 2. Hard prohibitions (FORBIDDEN — will reject PR)

- **DO NOT** add any dependency to `requirements.txt` or `package.json`.
- **DO NOT** touch `_build_system_prompt`, `_PROMPT_PREFIX`, `_GENRE_BLOCKS`, `_SOURCE_LANG_BLOCKS`, `_CONTENT_TYPE_BLOCKS`, `_VI_DIALOGUE_BLOCK`, `_BATCH_FORMAT`, `_PROMPT_TAIL`, or `prompt_fingerprint`. Prompt content is frozen.
- **DO NOT** change the on-disk `TranslationCache` schema.
- **DO NOT** change `TranslationCache.get`/`set` signatures.
- **DO NOT** widen `_build_system_prompt`'s signature.
- **DO NOT** rename public symbols: `TranslatorAI.translate*`, `KnowledgeCompiler.build*`, `TranslationLoop.translate_chunks`, `Humanizer.humanize_file`, `SummaryManager.get_chapter_context`.
- **DO NOT** bump `max_parallel` above 6.
- **DO NOT** add `cache_control` to user-message content (only system message).
- **DO NOT** add `cache_control` to providers NOT in the explicit allow-frozenset. Sending the field to a server that ignores it is mostly harmless, but sending it to a strict server can 400. Gate strictly.
- **DO NOT** remove the `_apply_token_cap` call from `KnowledgeCompiler.build`. T4 only changes the `max_chars` argument to `get_chapter_context`.
- **DO NOT** change delta taper (`delta_dense_first`/`delta_every`).
- **DO NOT** edit frontend. Zero frontend changes.
- **DO NOT** introduce `await asyncio.sleep` in the happy path.
- **DO NOT** use `# type: ignore` / `# noqa`.
- **DO NOT** mock `KnowledgeCompiler`/`WikiManager`/`DictionaryManager`/`SummaryManager`/`StyleManager` in new tests. Only `AiProvider` is fakeable; everything else runs against `tmp_project_root`.
- **DO NOT** call a real LLM from any test.
- **DO NOT** delete `pipeline.py` / `context_builder.py` (cleanup is a later batch).
- **DO NOT** run `npm`, `docker`, `electron`.

---

## 3. Tasks

### 3.1 S1 — Cloud parallelism default 4

**File**: `backend/translation/translation_loop.py`
**Line**: 74-77

Current:
```python
if max_parallel is None:
    rc = ai_config.get_role_config("translator")
    is_local = rc.is_local if hasattr(rc, 'is_local') else False
    self.max_parallel = 1 if is_local else 3
```

Change the cloud branch from `3` to `4`. Keep local at `1`. Keep the `max(1, min(8, max_parallel))` clamp on the explicit branch.

**Acceptance**:
- New test `test_parallelism_default.py`:
  - Build a cloud RoleConfig (provider `"deepseek"`, `base_url="https://api.deepseek.com/v1"`) → `TranslationLoop(..., max_parallel=None)` → `loop.max_parallel == 4`.
  - Build a local RoleConfig (provider `"ollama"`, `base_url="http://localhost:11434/v1"`) → `loop.max_parallel == 1`.
  - Explicit `max_parallel=2` → `loop.max_parallel == 2`.
  - Explicit `max_parallel=99` → clamped to `8`.

### 3.2 S2 — Humanizer skips fully-cached chunks

**File**: `backend/humanizer/humanizer.py`
**Lines**: 85-118 (the per-chunk loop)

Add a skip guard **after** `draft_items` is built and **before** `_humanize_chunk`:

```python
# Skip LLM call when every item in this chunk came from the translation cache
# (already polished in a prior humanize run, or draft == cached translation).
all_cached = all(it.get("model") == "cache" for it in items) and len(items) > 0
if all_cached:
    logger.debug(f"Humanize: skipping chunk {chunk.get('id','?')[:12]} (all cache hits)")
    continue
```

Rationale: cached translations are keyed by `prompt_fingerprint`, so a change of humanizer prompt invalidates them. If the draft still carries `model=="cache"`, the humanizer prompt is unchanged and the prior polish already applies.

**Acceptance**:
- New test `test_humanizer_skip_cached.py` uses `FakeAiProvider` with a list-of-responses that raises `IndexError` if called. Seed a `_translated.json` where one chunk has all items `model:"cache"`, another has ≥1 `model:"unknown"`. Run `humanize_file`. Assert:
  - provider was called exactly once (for the mixed chunk), NOT for the cached chunk.
  - the cached chunk's translations are unchanged.
  - the mixed chunk's non-cache item got a revised translation.

### 3.3 T4 — Summary context trim to 600 chars

**File**: `backend/knowledge/knowledge_compiler.py`
**Line**: 100 (`get_chapter_context(max_chars=1000)`)

Change to `max_chars=600`. Rationale: `get_chapter_context` already caps at `max_chars` and uses only the recent 2 chapter summaries; 1000 chars ≈ 250 tokens, 600 ≈ 150 tokens. The saving is modest per chunk but stacks across long projects, and summarised context is the lowest-priority slot per the cap priority order (§AGENTS.md: style→dict→summary→wiki→kb).

Do NOT change `get_chapter_context`'s signature or default. Do NOT change `count=2`.

**Acceptance**:
- New test `test_summary_trim.py` patches `SummaryManager.get_chapter_context` on a real `KnowledgeCompiler` instance with a recorder, calls `compiler.build("some text", "id")`, and asserts the recorder saw `max_chars == 600`.

### 3.4 T5 — KB header gated on non-empty snippets

**File**: `backend/knowledge/knowledge_compiler.py`
**Lines**: 105-106 (`kb_snippets = self._get_kb_snippets(chunk_text)`) and 151-153 (the `if output.kb_snippets:` block in `build_for_prompt`).

Current `build_for_prompt` already gates `## Built-in Knowledge` on `if output.kb_snippets:` — so the header is NOT emitted when empty. Verify this is true; if the block is correct, this task is a no-op and the test just locks the invariant.

If `_get_kb_snippets` returns `[]` on an empty chunk, the existing gate already covers it. Add a regression test that locks it.

**Acceptance**:
- New test `test_kb_header_gate.py` (or fold into `test_knowledge_compiler_prompt.py`):
  - `build_for_prompt("", chunk_id="empty")` → `context` does not contain `"## Built-in Knowledge"`.
  - `build_for_prompt("real content here", chunk_id="x")` → either contains or not, depending on KB; assert ONLY the empty case (don't assert presence, since KB may be empty globally).

### 3.5 T3 — Provider prompt-cache opt-in (gated)

**File**: `backend/director/ai_provider.py`

**Step 1**: Add a module-level frozenset near `PROVIDER_PRESETS` (after line 107):

```python
# Providers whose OpenAI-compatible endpoint accepts Anthropic-style
# `cache_control` on the system message for prompt caching. Strict allow-list:
# sending cache_control to a server that doesn't understand it can 400.
_PROVIDERS_WITH_CACHE_CONTROL: frozenset[str] = frozenset({
    "deepseek",      # auto-caches system prompt; explicit tag is accepted
    "openrouter",    # forwards cache_control to upstream providers that support it
})
```

**Step 2**: In `OpenAICompatibleProvider.generate`, the OpenAI-compatible branch (line 503-506) currently sends:
```python
payload = {"model": self.model, "messages": [
    {"role": "system", "content": system_prompt},
    {"role": "user", "content": user_prompt},
], ...}
```

Change ONLY when `self.config.provider in _PROVIDERS_WITH_CACHE_CONTROL`:
```python
system_msg = {"role": "system", "content": system_prompt}
if self.config.provider in _PROVIDERS_WITH_CACHE_CONTROL:
    system_msg["cache_control"] = {"type": "ephemeral"}
payload = {"model": self.model, "messages": [system_msg, {"role": "user", "content": user_prompt}], ...}
```

Do NOT touch the Anthropic-style branch (line 467-496) — it already sends `cache_control`.
Do NOT touch `generate_with_tools`.
Do NOT touch `AnthropicProvider` or `LlamaCppProvider`.

**Acceptance**:
- New test `test_provider_cache_control.py`:
  - cloud deepseek: `OpenAICompatibleProvider(RoleConfig(provider="deepseek", ...))`; patch `client.post` to capture payload; call `generate` (use `asyncio.run`); assert `payload["messages"][0]["cache_control"] == {"type": "ephemeral"}`.
  - cloud openrouter: same, assert `cache_control` present.
  - cloud openai (`provider="openai"`): assert `"cache_control"` NOT in `payload["messages"][0]`.
  - cloud groq: assert NOT present.
  - local ollama: assert NOT present.
  - Use `unittest.mock.patch` on the `client` property or on `httpx.AsyncClient.post` returning a fake `httpx.Response`. Do NOT make a real network call.

### 3.6 Regression — existing suite stays green

Run `python -m pytest backend/tests/ -q` from `backend/`. All 47 existing tests MUST still pass. Add the new tests from §3.1–§3.5 to the same directory.

---

## 4. Out of scope for Batch 2

- Retry backoff tuning (S3)
- X1 translation memory reuse
- X2/X3/X4 (batch humanize, model switching, prev-context token cap)
- Q5 humanizer line-count check + retry
- C1 delete pipeline.py / context_builder.py
- Lớp 2 eval harness (corpus + golden)

---

## 5. Verify (run before yielding; reviewer will re-run)

From repo root:
```
cd backend
python -c "import ast; [ast.parse(open(f,encoding='utf-8').read()) for f in ['translation/translation_loop.py','humanizer/humanizer.py','knowledge/knowledge_compiler.py','director/ai_provider.py']]; print('syntax OK')"
python -m pytest tests/ -q
git diff --stat
```

Expected:
- `syntax OK`
- All previous tests + new tests pass in < 4 seconds, offline.
- `git diff --stat` shows ONLY: `translation/translation_loop.py`, `humanizer/humanizer.py`, `knowledge/knowledge_compiler.py`, `director/ai_provider.py`, and new files under `backend/tests/`. If any other backend source file appears, revert it.

---

## 6. Reviewer checklist (what Main will verify)

- [ ] §1 acceptance all pass (new tests green).
- [ ] §2 prohibitions: zero violations (grep diff for `cache_control` outside the frozenset gate, `noqa`, `type: ignore`, frontend files).
- [ ] `max_parallel` cloud default is 4, local stays 1, explicit clamp 1-8 intact.
- [ ] Humanizer skip guard is BEFORE `_humanize_chunk`, not after.
- [ ] Humanizer skip does NOT fire when ≥1 item has `model != "cache"`.
- [ ] `get_chapter_context` call uses `max_chars=600`; signature unchanged; `count=2` unchanged.
- [ ] `_apply_token_cap` still called in `build()`.
- [ ] `cache_control` present in deepseek + openrouter payloads; absent in openai/groq/ollama.
- [ ] `cache_control` only on system message, never on user message.
- [ ] Existing 47 tests untouched (only new files added under `backend/tests/`).
- [ ] No prompt content edited. No cache schema edited.
- [ ] Runs offline < 4s.