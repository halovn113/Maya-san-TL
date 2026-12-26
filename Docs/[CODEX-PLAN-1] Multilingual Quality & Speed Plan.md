# [CODEX-PLAN-1] Multilingual Translation Quality & Speed Plan

> Goal: improve translation quality and speed without hardcoding Vietnamese.
> The app must support any source language and any target language. Vietnamese-specific
> behavior is allowed only when `target_lang == "vi"` or a Vietnamese language config
> explicitly requests it.

## 0. Current State Verified In Code

- `backend/translator/translator_ai.py`
  - Already has batch translation, mini-batch fallback, quality retry, prompt fingerprinting, thinking output reserve, genre blocks, and target-language-specific prompt injection.
  - Already has a "Previous Translation" instruction in the prompt, but the pipeline does not actually pass previous translated tail context into the user message.
  - Has Vietnamese-specific dialogue guidance guarded by `target_lang == "vi"`.
  - Some source-language guidance is currently English-focused (`source_lang == "en"`), so new work must avoid making English/Vietnamese the default assumption.

- `backend/orchestration/pipeline.py`
  - Translates chunks sequentially.
  - Sleeps `0.5s` after every chunk regardless of provider.
  - Has `content_type` available (`novel` / `subtitle`) but does not pass it into `TranslatorAI`.
  - Does not maintain cross-chunk previous translation context.

- `backend/translator/context_builder.py`
  - Rebuilds context per chunk.
  - Filters glossary by direct term match.
  - Character selection is broad: first characters with speech profiles, not necessarily active in the current chunk.
  - Has target language rules through `languages/*.json`.

- `backend/director/ai_provider.py`
  - Already supports role config tuning fields: `top_p`, `top_k`, `repeat_penalty`, `min_p`, `presence_penalty`, `frequency_penalty`, `seed`, `stop`, `n_ctx`, `n_gpu_layers`, `n_threads`, `enable_thinking`, `reasoning_effort`.
  - Has provider gating for strict cloud providers vs local providers.

## 1. Non-Negotiable Multilingual Rules

- Do not add Vietnamese-only logic to generic paths.
- Do not assume source language is English, Chinese, Japanese, or Korean.
- Do not assume target language is Vietnamese.
- Put target-language-specific behavior behind explicit checks:
  - `target_lang == "vi"` for Vietnamese-only checks/prompts.
  - `target_lang == "en"` for English-only checks/prompts.
  - language config files for scalable language-specific rules.
- Put source-language-specific behavior behind explicit checks:
  - `source_lang == "en"` etc.
  - if source is unknown/auto, use only generic rules.
- Generic quality checks must be language-agnostic: empty output, identical source echo, JSON leakage, thinking/explanation leakage, missing placeholders, wrong item count.
- Language-specific quality checks must live in small helper functions keyed by target/source language.

## 2. Implementation Order

## 2A. Bugs / Required Fixes Before Adding New Features

DeepSeek/Coding agent must fix these before attempting bigger refactors. Do not skip.

### BUG-1: Stable chunk IDs are not created from real chunk content

Current risk:
- `SessionManager.create_session(...)` supports `chunk_data` and can create stable content-based `chunk_ids`.
- `TranslationPipeline.start_translation(...)` currently creates sessions without passing `chunk_data=chunks`.
- This silently falls back to positional IDs such as `chunk_0000`, which weakens resume/dirty-chunk/cache behavior.

Required fix:
- In `TranslationPipeline.start_translation(...)`, call:

```python
session = self.session_manager.create_session(
    file_id=file_id,
    total_chunks=len(chunks),
    content_type=content_type,
    chunk_data=chunks,
)
```

Acceptance:
- New checkpoints contain chunk IDs shaped like `chunk_0000_<hash>`.
- Existing old sessions with positional IDs still resume.

### BUG-2: Content-type prompt exists but may not be active

Current risk:
- `TranslatorAI` already has `content_type` support and `_CONTENT_TYPE_BLOCKS`.
- Pipeline can still fail to pass `content_type` into `translate_batch`, making subtitle/novel prompt selection inert.

Required fix:
- In both start and resume loops, pass:

```python
content_type=content_type
```

or, in resume where no arg exists yet:

```python
content_type=session.get("content_type", "novel")
```

Acceptance:
- Subtitle translation calls reach `TranslatorAI.translate_batch(..., content_type="subtitle")`.
- Novel translation calls reach `content_type="novel"`.
- Do not duplicate `_CONTENT_TYPE_BLOCKS`; reuse existing implementation if present.

### BUG-3: Source language is not propagated through the translation pipeline

Current risk:
- `ContextBuilder` and `TranslatorAI` accept `source_lang`.
- Pipeline currently builds context and calls translator without passing source language.
- Source-language-specific guidance therefore may never activate.

Required fix:
- Add `source_lang` to `TranslationPipeline.__init__`, default `""`.
- Store `self.source_lang`.
- Pass `source_lang=self.source_lang` into:
  - `context_builder.build(...)`
  - `translator.translate_batch(...)`
- Ensure `_get_or_create_pipeline(...)` in API/router constructs `TranslationPipeline(..., source_lang=project.get("source_lang", "") or "")`.

Acceptance:
- Existing projects with empty source language keep auto-detect/generic behavior.
- Projects with explicit `source_lang` activate source-specific blocks.
- No hardcoded source assumptions.

### BUG-4: Concurrent checkpoint writes can corrupt session files

Current risk:
- `SessionManager` writes `checkpoint.json` and `translations.json` directly.
- Phase 3 concurrency would call save/mark methods from multiple tasks.
- Without locking, JSON writes can race and corrupt checkpoint state.

Required fix before enabling concurrency:
- Add an `asyncio.Lock` in `TranslationPipeline`, for example `self._checkpoint_lock`.
- Wrap every `save_chunk_translation`, `mark_chunk_failed`, `complete_session`, `pause_session`, and final assemble/save section that can run while concurrent chunk tasks exist.
- If implementation cannot confidently lock all writes, keep `translator_max_concurrency = 1` and do not implement Phase 3 yet.

Acceptance:
- Concurrent mode does not produce invalid JSON.
- Progress matches completed translations count, not loop index.

### BUG-5: Previous Translation section format is underspecified

Current risk:
- If implemented loosely, model may inject too much source text or entire previous chunks.

Required fix:
- Use this exact format in user context:

```text
## Previous Translation
- #<chunk_index>.<item_index>: <target translation>
- #<chunk_index>.<item_index>: <target translation>
```

Rules:
- Target translation only.
- Max items: subtitle `3`, novel `2`.
- No source text unless explicitly needed later.
- Omit section if no previous translated item exists.

Acceptance:
- Prompt remains compact.
- User message changes per chunk, but system prompt and prompt fingerprint remain stable.

### BUG-6: Some existing code may already implement parts of this plan

Current risk:
- `TranslatorAI` may already contain `_CONTENT_TYPE_BLOCKS`, script-aware quality checks, and `content_type` arguments.
- Coding agent may duplicate these blocks instead of wiring them correctly.

Required behavior:
- Before editing each phase, inspect current implementation.
- If functionality exists, wire/fix it; do not duplicate it.
- Prefer minimal patches over rewriting `translator_ai.py`.

Acceptance:
- No duplicate prompt blocks.
- No duplicate quality-guard helper names.
- No large unrelated rewrites.

### Phase 1 - Cross-Chunk Continuity

Purpose: improve pronoun, tone, terminology, and sentence flow across chunk boundaries.

Implement in:
- `backend/orchestration/pipeline.py`
- `backend/translator/context_builder.py`
- `backend/translator/translator_ai.py` only if the user-message builder needs a new field

Required behavior:
- Keep a rolling `previous_translation_tail` while translating a file.
- After each successful chunk, extract the last `N` translated items from that chunk.
- Pass this tail into the next chunk context under a section named exactly:
  - `## Previous Translation`
- Default `N = 3` for subtitle, `N = 2` for novel.
- The tail must use the exact format from BUG-5 and contain target text only.
- The section must be added to the user message, not the static system prompt, so prompt caching remains stable.
- Resume mode must rebuild `previous_translation_tail` from the checkpoint/session if prior chunks already exist.
- If no previous chunk exists, omit the section entirely.

Acceptance criteria:
- Chunk 2 receives the last translated lines from chunk 1.
- Prompt fingerprint does not change per chunk just because previous translation changes.
- Resume from chunk `k` includes previous translated tail from chunk `k-1` when available.
- Works for any target language.

Pitfalls:
- Do not inject the entire previous chunk.
- Do not inject full project history.
- Do not store previous tail as chat history; it is rebuilt from checkpoint/session output.

### Phase 2 - Content-Type Aware Translation

Purpose: subtitle and novel need different translation constraints.

Implement in:
- `backend/orchestration/pipeline.py`
- `backend/translator/translator_ai.py`

Required behavior:
- Add `content_type` parameter to:
  - `TranslatorAI.translate(...)`
  - `TranslatorAI.translate_batch(...)`
  - `_translate_batch_once(...)`
  - `_translate_mini_batch(...)`
- Pipeline must pass existing `content_type` into `translate_batch`.
- If `TranslatorAI` already has this parameter and `_CONTENT_TYPE_BLOCKS`, do not add another copy. Only wire missing call sites.
- Add generic content-type prompt blocks:
  - `subtitle`: concise, natural spoken/readable lines, preserve meaning, avoid overlong output, do not add explanations.
  - `novel`: fluent literary prose, preserve narrative rhythm, allow natural sentence restructuring.
- These blocks must be language-agnostic and use `{target_lang}` placeholders.
- Vietnamese-specific subtitle advice can be injected only when `target_lang == "vi"`.

Suggested generic subtitle block:

```text
## Subtitle Mode
- Translate for subtitles: concise, natural, and easy to read quickly.
- Preserve meaning and emotion, but avoid adding extra explanation.
- Prefer shorter phrasing when multiple translations are valid.
- Keep each item aligned to its source item; do not merge or split JSON items.
- Do not include speaker labels unless they are present in the source text.
```

Acceptance criteria:
- Subtitle files produce shorter, cleaner lines than novel mode.
- Novel mode keeps current literary behavior.
- Batch JSON item count remains exact.
- No language is privileged by default.

### Phase 3 - Configurable Translator Concurrency

Purpose: speed up cloud translation while keeping local models safe.

Implement in:
- `backend/director/ai_provider.py`
- `backend/orchestration/pipeline.py`
- project config read/write path if needed
- frontend settings only if there is already a suitable place; otherwise backend-only defaults are acceptable for this plan

Required behavior:
- Add a translator runtime setting:
  - `translator_max_concurrency: int`
- Defaults:
  - cloud/API provider: `3`
  - local provider: `1`
- Range:
  - minimum `1`
  - maximum `8`
- Pipeline should translate multiple chunks concurrently using `asyncio.Semaphore`.
- Do not enable concurrency before BUG-4 is fixed.
- Preserve output order by chunk index when assembling.
- Save checkpoint as each chunk finishes.
- Progress updates should use completed count, not loop index.
- If any chunk fails, mark only that chunk failed; do not cancel the whole file unless the provider connection is clearly unavailable.
- Keep pause/cancel cooperative. If cancellation is requested, stop launching new chunks and allow in-flight chunks to finish or fail.

Important constraint:
- Cross-chunk continuity conflicts with high concurrency because chunk `k+1` may start before chunk `k` finishes.
- Use this rule:
- if `previous_translation_tail_enabled == true`, default concurrency remains `1`.
- user/config may override, but then previous-tail context is only guaranteed for chunks whose predecessor has completed.

Recommended v1:
- Prefer keeping concurrency `1` until cross-chunk continuity and checkpoint locking are stable.
- Implement concurrency only as a separate patch after BUG-4 is resolved.
- Add comments explaining this tradeoff.

Acceptance criteria:
- Cloud translation can run with concurrency `3`.
- Local translation remains concurrency `1` by default.
- Checkpoints remain valid if chunks finish out of order.
- Pause does not start new chunks after pause request.

Pitfalls:
- Do not rely on `for i in range(...)` progress for concurrent tasks.
- Do not call `SessionManager` methods in ways that corrupt checkpoint if writes overlap. If needed, protect checkpoint writes with an `asyncio.Lock`.
- Do not sleep `0.5s` unconditionally after every chunk when using concurrency.

### Phase 4 - Rate Limit Backoff Instead Of Fixed Sleep

Purpose: remove unnecessary delay while still handling 429/5xx safely.

Implement in:
- `backend/orchestration/pipeline.py`
- optionally provider error wrappers in `backend/director/ai_provider.py`

Required behavior:
- Replace unconditional `await asyncio.sleep(0.5)` with provider-aware retry/backoff.
- For normal successful chunks, no fixed sleep is required.
- On HTTP 429 or provider rate-limit message:
  - retry chunk with exponential backoff: `2s`, `5s`, `10s`
  - after max retries, mark chunk failed.
- On transient 5xx:
  - retry similarly.
- On validation/parse failure:
  - use existing batch retry/mini-batch fallback before marking failed.
- Keep this patch separate from concurrency. Backoff is safer and should land first.

Acceptance criteria:
- Successful chunks do not pay a forced `0.5s` delay.
- Rate-limited chunks back off instead of hammering the API.
- Error details are visible in checkpoint/session errors.

Pitfalls:
- Do not hide provider errors behind generic `Translation failed`.
- Do not retry forever.

### Phase 5 - Smarter Memory Relevance

Purpose: improve terminology and pronoun consistency without injecting whole memory.

Implement in:
- `backend/translator/context_builder.py`
- possibly `backend/director/memory_manager.py` if parsed data is missing required fields

Required behavior:
- Glossary:
  - Keep direct term matching.
  - Also match case-insensitive and normalized forms.
  - Preserve `[LOCKED]` or category tags if available.
  - Prefer terms appearing in the current chunk over global first-N fallback.
- Characters:
  - Prefer characters whose names or aliases appear in current chunk.
  - Prefer speaker field when subtitle items contain `speaker`.
  - Include relationship/speech hints only for active characters.
  - If no active characters match, include at most the top 3 main characters instead of first 5 arbitrary profiles.
- Relationships:
  - If two active characters are present, include their relationship line.
  - Keep this compact.
- Keep total context within budget.

Acceptance criteria:
- A chunk mentioning character A includes character A profile before unrelated characters.
- A chunk with no matched character still has a small fallback context.
- Context size remains bounded.
- Works for all language pairs.

Pitfalls:
- Do not inject entire `characters.md`.
- Do not make Vietnamese pronoun rules run for non-Vietnamese targets.

### Phase 6 - Multilingual Quality Guard v2

Purpose: catch bad outputs without making false assumptions about languages.

Implement in:
- `backend/translator/translator_ai.py`

Required generic checks:
- empty output
- output identical to source
- JSON/code fence leaked into translation
- thinking/explanation leakage
- missing placeholder tokens `⟦number⟧`
- batch item count mismatch

Target-script checks:
- Add a small helper:
  - `expected_scripts_for_lang(lang_code) -> set[str]`
  - `forbidden_dominant_scripts_for_lang(lang_code) -> set[str]`
- Only enforce script checks when confidence is high:
  - target `zh/ja/ko` may contain CJK.
  - target `vi/en/fr/de/es/...` should not be dominated by CJK.
  - target `ar/ru/uk/hi/th/...` should not be judged by ASCII ratio alone.
- Remove or weaken generic ASCII ratio checks for all non-English targets; ASCII is valid for many names, romanized languages, technical text, and subtitles.

Vietnamese-only optional checks:
- If `target_lang == "vi"`, detect common English leakage only when words are not likely names or glossary terms.
- If `content_type == "subtitle"` and `target_lang == "vi"`, detect very long output and retry with concise subtitle prompt.

Acceptance criteria:
- English to Vietnamese still catches English leakage.
- Japanese to English does not fail just because names are ASCII.
- English to German/French/Spanish does not get penalized by ASCII ratio.
- Chinese/Japanese source echo is caught when target is non-CJK.

Pitfalls:
- Do not use one global ASCII heuristic for all target languages.
- Do not reject valid proper nouns.

## 3. Optional But High-Value Later Work

### Translation Cache

Add cache key:
- source text
- target language
- source language
- content type
- prompt fingerprint
- relevant glossary hash
- style/custom rule hash

Use cache only when:
- exact source item text matches
- same target language
- same prompt fingerprint
- same locked glossary hash

This can speed up retries/re-runs and avoid paying for unchanged chunks.

### Post-Edit / Humanizer Pass

Add optional per-chunk post-edit:
- input: translated chunk only
- instruction: improve fluency in target language without changing meaning, placeholders, names, or timing
- default off because it adds cost/time
- useful for final export mode

Must be target-language generic with optional target-specific blocks.

### Benchmark Set

Create `Docs/benchmarks/` with small multilingual samples:
- EN -> VI
- EN -> DE
- JA -> VI
- ZH -> EN
- KO -> VI
- VI -> EN

Each sample should include expected qualitative checks, not only exact expected text.

## 4. Public Interfaces / Config Additions

Recommended config fields:

```json
{
  "translation": {
    "previous_translation_tail_enabled": true,
    "previous_translation_tail_items_subtitle": 3,
    "previous_translation_tail_items_novel": 2,
    "translator_max_concurrency": 1,
    "retry_backoff_seconds": [2, 5, 10],
    "content_type_prompting_enabled": true,
    "quality_guard_level": "balanced"
  }
}
```

Defaults:
- `previous_translation_tail_enabled`: `true`
- `translator_max_concurrency`: `1` when previous tail is enabled, otherwise `3` for cloud and `1` for local
- `quality_guard_level`: `balanced`

Backward compatibility:
- Missing `translation` config must preserve current behavior as much as possible.
- Existing project `config.json` files must not require migration.
- If config is absent, use defaults in code.

## 5. Test Plan

Run these checks after implementation:

```bash
cd frontend && npm run build
```

Python syntax/import smoke test:

```bash
cd backend
python -c "import ast, pathlib; [ast.parse(pathlib.Path(p).read_text(encoding='utf-8'), filename=p) for p in ['translator/translator_ai.py','translator/context_builder.py','orchestration/pipeline.py','director/ai_provider.py']]; print('python syntax ok')"
```

Manual scenarios:
- Reopen an analyzed project and translate to Vietnamese.
- Translate a subtitle file and confirm output is concise.
- Translate a novel/text file and confirm output is literary, not subtitle-short.
- Run with target English and verify Vietnamese-only guidance does not appear.
- Run with target German/French/Spanish and verify quality guard does not reject normal Latin-script output.
- Run with source CJK and target non-CJK and verify source echo is caught.
- Pause during translation and confirm no new chunks start after pause.
- Resume and confirm previous translation tail is rebuilt from saved checkpoint.

## 6. Suggested Build Order For DeepSeek V4 Flash Medium Code

0. Inspect current code. Do not duplicate existing `content_type` or quality guard code.
1. Fix BUG-1, BUG-2, BUG-3 only.
2. Run syntax check.
3. Implement Phase 1 only.
4. Run syntax check.
5. Implement Phase 4 backoff only.
6. Run syntax check.
7. Implement Phase 6 generic quality guard cleanup only if current guard is incomplete.
8. Run syntax check and frontend build if UI/config changed.
9. Implement Phase 5 memory relevance.
10. Implement Phase 3 concurrency last, only after checkpoint locking is implemented and reviewed.

Do not combine all phases into one giant patch. Keep each phase reviewable.

## 6A. Hard Rules For DeepSeek / Coding Agent

- Do not rewrite whole files unless explicitly required.
- Do not add direct Electron calls in React components.
- Do not add Vietnamese-specific checks to generic code paths.
- Do not add new API endpoints unless the existing config/API path cannot support the change.
- Do not touch unrelated UI/theme files.
- Do not commit or modify `*.pyc`, `backend/data/*.db*`, or generated build output.
- Do not remove current batch/mini-batch fallback.
- Do not remove prompt fingerprinting.
- Do not disable thinking globally for all providers; only respect provider/user config.
- Do not make concurrency default higher than `1` while previous-translation tail is enabled.
- Do not hide provider error details. Preserve enough detail for Activity Log/session errors.

## 7. Definition Of Done

- No hardcoded Vietnamese behavior outside explicit `target_lang == "vi"` or language config.
- Previous translation tail appears in translator user prompt for chunk `k > 0`.
- Subtitle and novel prompts differ.
- Quality guard is multilingual-safe.
- Translation speed improves by removing fixed sleeps and/or adding safe concurrency.
- Existing projects still open and translate without config migration.
- Frontend build passes if frontend was touched.
