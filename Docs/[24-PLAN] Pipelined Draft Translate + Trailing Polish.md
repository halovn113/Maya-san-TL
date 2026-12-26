# [24-PLAN] Pipelined Draft Translate + Trailing Polish

**Status**: Ready for DeepSeek implementation.
**Scope**: Speed up AI Translate mode when Humanize is on, by running the polish (Humanizer) pass concurrently with the draft translate pass instead of after it finishes — and fix a real ordering gap where term-consistency currently gets checked *before* polish, so polish can silently re-break a term fix.
**Target executor**: DeepSeek / CommandCodeBot.
**Phasing**: 3 batches. A: session storage + Humanizer refactor. B: pipelined orchestration in `_translate_one_file`. C: API/frontend wiring.
**Test gate**: `cd backend && python -m pytest tests/ -q` after every backend batch. `cd frontend && npx tsc --noEmit` after batch C.
**Dependencies**: Builds on existing `TranslationLoop` ([backend/translation/translation_loop.py](../backend/translation/translation_loop.py)), `Humanizer` ([backend/humanizer/humanizer.py](../backend/humanizer/humanizer.py)), `ConsistencyPass` ([backend/consistency/consistency_pass.py](../backend/consistency/consistency_pass.py)), `SessionManager` ([backend/orchestration/session_manager.py](../backend/orchestration/session_manager.py)).

---

## 0. Why — read this before coding

This does **NOT** touch Fast Translate or Instant Translate. Per [21], Fast Translate is explicitly "no Director, no memory, no humanizer" — that rule stays. This plan only changes **AI Translate mode (`mode='ai'`) with `enable_humanize=True`**.

### 0.1 Current flow (unchanged code, for reference)

`_translate_one_file` in [backend/api/translation.py:439](../backend/api/translation.py#L439) runs 4 phases **strictly sequentially**:

```
Phase 1: pipeline.translate_chunks(...)       ← draft-translates ALL chunks, saves output file
Phase 3: ConsistencyPass.run() + apply_fixes  ← checks/fixes LOCKED term drift, re-translates dirty chunks
Phase 4: Humanizer.humanize_file(file_id)     ← reads output file, polishes EVERY chunk, re-saves
```

Two problems:

1. **Slow**: Phase 4 doesn't start until Phase 1 is 100% done. Wall-clock = draft_time + humanize_time, even though Humanizer works chunk-by-chunk and could start on chunk 1 as soon as it's translated.
2. **Ordering bug**: consistency (Phase 3) runs *before* polish (Phase 4). If Humanizer rewords a sentence containing a locked term, nothing re-checks it afterward — the whole point of "LOCKED terms must appear EXACTLY as given" in the Humanizer prompt is trusted blindly, with no verification pass after it runs.

### 0.2 Target flow

```
Phase 1+2 (concurrent): draft loop runs ahead; polish loop trails N=3 chunks behind,
                         consuming each chunk's draft the moment it's saved.
Phase 3 (moved to LAST): consistency check + fix runs on the FINAL (polished) text.
```

Wall-clock ≈ `max(draft_time, polish_time)` instead of the sum. Consistency now verifies what actually ships.

### 0.3 Hard constraint — do not reassemble-and-overwrite

`TranslationLoop.translate_chunks()` already auto-saves the assembled output file at the end of its own run (draft only, no polish). The *existing* Phase-3 fix mechanism calls `pipeline.translate_chunks(...)` again to re-translate dirty chunks — which re-assembles and re-saves the **entire file from session drafts**, silently wiping out every already-polished chunk, not just the fixed one.

**Rule**: in the new pipelined path, when consistency fixes a chunk, re-translate + re-polish **that one chunk only** and patch it directly into the already-saved output JSON. Never call `pipeline.translate_chunks()` a second time inside the pipelined path. Section 4 gives the exact function to use instead.

---

## 1. Batch A — session storage + Humanizer refactor

### 1.1 `backend/orchestration/session_manager.py`

Add a second overlay file, symmetric to the existing `translations.json` pattern (see `save_chunk_translation` / `get_translated_chunks` / `_save_translations` / `_load_translations` near [session_manager.py:146](../backend/orchestration/session_manager.py#L146)):

```python
HUMANIZED_FILE = "humanized.json"
```

Add near `get_translated_chunks`:

```python
def save_chunk_humanized(self, session_id: str, chunk_id: str, translated_items: list[dict]):
    """Save a polished (humanized) version of one chunk. Separate from the
    draft translations file so the draft is never lost if polish fails."""
    humanized = self._load_humanized(session_id)
    humanized[chunk_id] = translated_items
    session_dir = self.sessions_dir / session_id
    session_dir.mkdir(parents=True, exist_ok=True)
    (session_dir / HUMANIZED_FILE).write_text(
        json.dumps(humanized, ensure_ascii=False, indent=2), encoding="utf-8"
    )

def get_humanized_chunks(self, session_id: str) -> dict[str, list[dict]]:
    return self._load_humanized(session_id)

def _load_humanized(self, session_id: str) -> dict:
    path = self.sessions_dir / session_id / HUMANIZED_FILE
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
```

No changes to any existing method. Purely additive.

### 1.2 `backend/humanizer/humanizer.py`

Two changes, both small:

**(a) Extract a per-chunk entrypoint.** `humanize_file`'s loop body (building `context`/`locked`/`honorific` then calling `self._humanize_chunk(...)`, see [humanizer.py:104-126](../backend/humanizer/humanizer.py#L104-L126)) already does exactly what a single-chunk caller needs. Add a public method and have `humanize_file` call it, so there is exactly one place that builds context for a chunk:

```python
async def humanize_items(
    self, source_items: list[str], draft_items: list[str], chunk_id: str = ""
) -> list[str] | None:
    """Polish one chunk's draft translation. Returns revised lines (same
    length/order as draft_items) or None if the AI call failed — caller
    should keep the draft on None."""
    chunk_text = " ".join(source_items)
    context, _, _ = self._compiler.build_for_prompt(chunk_text, chunk_id)
    locked = self._compiler.dictionary.get_locked()
    honorific = self._compiler.style.get_honorific_rule()
    try:
        return await self._humanize_chunk(source_items, draft_items, context, locked, honorific)
    except Exception as e:
        logger.warning(f"Humanize chunk {chunk_id[:12]} failed: {e}; keeping draft")
        return None
```

In `humanize_file`, replace the block that builds `context`/`locked`/`honorific` and calls `self._humanize_chunk(...)` (lines ~104-123) with a call to `self.humanize_items(source_items, draft_items, chunk.get("id", ""))`. Keep everything else in `humanize_file` (the `chunk.get("humanized")` skip check, the apply-and-write loop) exactly as-is — this is a pure extract-method refactor, behavior must not change.

**(b) Add a `close()` method.** `Humanizer` currently never closes its `self._provider` — same bug class already fixed this session in `backend/api/director.py`'s `/ai/test-translate` endpoint. Add:

```python
async def close(self):
    if self._provider and hasattr(self._provider, "close"):
        await self._provider.close()
```

Call `await humanizer.close()` in a `finally` block everywhere a `Humanizer(...)` is constructed (currently only the Phase-4 call site in `_translate_one_file`, plus the new pipelined path added in Batch B).

### 1.3 `backend/translation/translation_loop.py`

`on_progress` callers need the chunk_id of the chunk that just finished, so the pipelined consumer knows what to enqueue. Extend the call signature with an **optional keyword arg** so every existing caller keeps working unmodified unless it opts in:

At the three `self.on_progress(...)` call sites inside `translate_chunks` ([translation_loop.py:259-260](../backend/translation/translation_loop.py#L259-L260), [translation_loop.py:299-300](../backend/translation/translation_loop.py#L299-L300), [translation_loop.py:321-322](../backend/translation/translation_loop.py#L321-L322)), add `, chunk_id=chunk_id`:

```python
if self.on_progress:
    self.on_progress(completed, len(chunks), "cached", chunk_id=chunk_id)
...
if self.on_progress:
    self.on_progress(processed, len(chunks), f"failed: {err}", chunk_id=chunk_id)
...
if self.on_progress:
    self.on_progress(processed, len(chunks), "translated", chunk_id=chunk_id)
```

`chunk_id` is already an in-scope local at all three sites — confirm before editing, don't rename.

**Then grep every `on_progress`/`update_progress` closure definition in the backend and add a tolerant kwarg so none of them crash on the new call**:

```bash
grep -rn "def on_progress\|def update_progress" backend/
```

Expected hits (verify against current code, this list may drift): `backend/api/translation.py` (single-file start handler, multi-file `make_file_progress`, resume handler — roughly 4 closures). Each currently looks like:

```python
def on_progress(completed_count: int, total: int, status: str):
    ...
```

Change to:

```python
def on_progress(completed_count: int, total: int, status: str, chunk_id: str | None = None):
    ...
```

Do not use the `chunk_id` param in these existing closures — just accept and ignore it. Only the new pipelined consumer (Batch B) actually reads it.

### 1.4 Batch A tests

New file `backend/tests/test_session_humanized_storage.py`:

- `save_chunk_humanized` then `get_humanized_chunks` round-trips.
- `get_humanized_chunks` on a session with no humanized file returns `{}`.
- `save_chunk_humanized` twice for the same `chunk_id` overwrites, doesn't duplicate.

Update/add to `backend/tests/test_humanizer.py` (check if it exists; if not, add a small one):

- `humanize_items(source, draft, chunk_id)` returns a list same length as `draft`.
- `humanize_file` behavior is byte-identical to before the refactor (run against a fixture with a known mocked AI response, assert same output).

---

## 2. Batch B — pipelined orchestration

All new code lives in `backend/api/translation.py`, near `_translate_one_file`.

### 2.1 New constant

```python
HUMANIZE_LAG = 3  # polish trails this many chunks behind the draft loop
```

### 2.2 New function: `_pipelined_translate_and_humanize`

```python
async def _pipelined_translate_and_humanize(
    project: dict,
    file_id: str,
    chunks: list[dict],
    content_type: str,
    target_lang: str,
    rule_id: str,
    chapter_indices: list[int],
    pipeline: "TranslationLoop",
    prog: callable,
    resume_session_id: str = "",
) -> tuple[dict, "Humanizer"]:
    """Run draft translation and polish concurrently. Polish trails the draft
    by HUMANIZE_LAG chunks so it always has a finished draft to read, while
    the draft loop keeps moving — wall-clock ~= max(draft, polish), not the sum.

    Returns (translate_chunks result, the Humanizer instance so the caller
    can close() it after the consistency pass also uses it).
    """
    from humanizer import Humanizer
    root = Path(project["root_path"])
    ai_config = _load_ai_config(root)
    humanizer = Humanizer(root, ai_config, target_lang=target_lang,
                          content_type=content_type, rule_id=rule_id or "")

    ready_queue: asyncio.Queue = asyncio.Queue()
    lag_buffer: list[str] = []
    humanize_done = 0

    def on_chunk_progress(completed, total, status, chunk_id=None):
        prog(completed, total, "translating", f"Chunk {completed}/{total}")
        if status == "translated" and chunk_id:
            lag_buffer.append(chunk_id)
            if len(lag_buffer) > HUMANIZE_LAG:
                ready_queue.put_nowait(lag_buffer.pop(0))

    pipeline.on_progress = on_chunk_progress

    async def humanize_consumer():
        nonlocal humanize_done
        sm = pipeline.session_manager
        while True:
            chunk_id = await ready_queue.get()
            if chunk_id is None:
                break
            session_id = pipeline._session_id
            if not session_id:
                continue
            items = sm.get_translated_chunks(session_id).get(chunk_id)
            if not items:
                continue
            source_items = [it.get("text", "") for it in items]
            draft_items = [it.get("translation", "") for it in items]
            revised = await humanizer.humanize_items(source_items, draft_items, chunk_id)
            if revised:
                new_items = [{**it, "translation": rv} for it, rv in zip(items, revised)]
                sm.save_chunk_humanized(session_id, chunk_id, new_items)
            humanize_done += 1
            prog(humanize_done, len(chunks), "polishing", f"Polished {humanize_done}")

    consumer_task = asyncio.create_task(humanize_consumer())

    try:
        result = await pipeline.translate_chunks(
            chunks=chunks, file_id=file_id, content_type=content_type,
            session_id=resume_session_id or None,
            chapter_indices=chapter_indices or None,
        )
    finally:
        # Drain whatever never crossed the lag threshold (last <=HUMANIZE_LAG chunks),
        # including the case where translate_chunks raised or was paused.
        for cid in lag_buffer:
            ready_queue.put_nowait(cid)
        lag_buffer.clear()
        await ready_queue.put(None)
        await consumer_task

    return result, humanizer
```

Notes for DeepSeek:

- `pipeline.on_progress = on_chunk_progress` **replaces** whatever `on_progress` the caller had set. This function must be called with a `pipeline` that has no other progress consumer active concurrently — it already reads `prog(...)` itself, so the caller in `_translate_one_file` must NOT also wrap `pipeline.on_progress` afterward. Set it up once, here.
- Humanize consumer processes chunks **one at a time** (sequential `await`), same as `humanize_file` does today. Do not parallelize this loop — `Humanizer` holds a single provider instance.
- If `pipeline.was_paused` is true after `translate_chunks` returns, still drain and finish the consumer (so nothing is stuck writing after the caller moves on) — the `finally` block already handles this.

### 2.3 New function: `_merge_humanized_into_output`

```python
def _merge_humanized_into_output(root: Path, file_id: str, sm, session_id: str) -> int:
    """Overlay humanized chunks onto the already-saved draft output file.
    Returns count of chunks merged. No-op (returns 0) if no session_id or
    nothing was humanized."""
    if not session_id:
        return 0
    humanized = sm.get_humanized_chunks(session_id)
    if not humanized:
        return 0
    out_path = root / "translated" / f"{file_id}_translated.json"
    if not out_path.exists():
        return 0
    import json as _json
    assembled = _json.loads(out_path.read_text(encoding="utf-8"))
    count = 0
    for chunk in assembled:
        cid = chunk.get("id")
        if cid in humanized:
            chunk["items"] = humanized[cid]
            chunk["humanized"] = True
            count += 1
    out_path.write_text(_json.dumps(assembled, ensure_ascii=False, indent=2), encoding="utf-8")
    return count
```

### 2.4 New function: `_apply_consistency_fix_pipelined`

This replaces calling `pipeline.translate_chunks()` again for the pipelined path (see §0.3 — that call would wipe every polished chunk). Fixes only the flagged chunks, in place:

```python
async def _apply_consistency_fix_pipelined(
    pipeline: "TranslationLoop",
    humanizer,
    root: Path,
    file_id: str,
    session_id: str,
    dirty_chunk_ids: list[str],
    chunks: list[dict],
) -> int:
    """Re-translate + re-polish ONLY the chunks consistency flagged, and patch
    them directly into the saved output file. Never calls
    pipeline.translate_chunks() again — that reassembles the WHOLE file from
    session drafts and would silently discard every other chunk's polish."""
    if not dirty_chunk_ids:
        return 0
    sm = pipeline.session_manager
    session = sm.get_session(session_id)
    chunk_ids = session.get("chunk_ids", []) if session else []

    out_path = root / "translated" / f"{file_id}_translated.json"
    import json as _json
    assembled = _json.loads(out_path.read_text(encoding="utf-8"))
    by_id = {c.get("id"): c for c in assembled}

    fixed = 0
    for cid in dirty_chunk_ids:
        if cid not in chunk_ids:
            continue
        idx = chunk_ids.index(cid)
        if idx >= len(chunks):
            continue
        chunk = chunks[idx]
        res = await pipeline._translate_single_chunk(chunk, idx)
        sm.save_chunk_translation(session_id, cid, res["items"])

        source_items = [it.get("text", "") for it in res["items"]]
        draft_items = [it.get("translation", "") for it in res["items"]]
        revised = await humanizer.humanize_items(source_items, draft_items, cid)
        final_items = res["items"]
        if revised:
            final_items = [{**it, "translation": rv} for it, rv in zip(res["items"], revised)]
            sm.save_chunk_humanized(session_id, cid, final_items)

        if cid in by_id:
            by_id[cid]["items"] = final_items
            by_id[cid]["humanized"] = bool(revised)
            fixed += 1

    out_path.write_text(_json.dumps(assembled, ensure_ascii=False, indent=2), encoding="utf-8")
    sm.clear_dirty_chunks(session_id, dirty_chunk_ids)
    return fixed
```

`pipeline._translate_single_chunk` is a private method but already used the same way internally by `translate_chunks` itself — calling it directly for a single targeted re-translate is the intended reuse (no new abstraction needed).

### 2.5 Rewire `_translate_one_file`

Current phase order (§0.1) becomes, **only when `enable_humanize and pipeline_polish`**:

```python
async def _translate_one_file(
    project, file_id, chunks, content_type, target_lang, enable_delta,
    enable_humanize, rule_id, chapter_indices, pipeline,
    update_progress=None, resume_session_id="",
    pipeline_polish: bool = True,   # NEW param, see §3
) -> dict:
    root = Path(project["root_path"])
    chap = chapter_indices or []

    def prog(completed, total, phase, step):
        if update_progress:
            update_progress(completed, total, phase, step)

    # Phase 0: bootstrap — UNCHANGED

    use_pipelined = enable_humanize and pipeline_polish
    humanizer_instance = None

    if use_pipelined:
        prog(0, len(chunks), "translating", "Translating + polishing…")
        result, humanizer_instance = await _pipelined_translate_and_humanize(
            project, file_id, chunks, content_type, target_lang, rule_id,
            chap, pipeline, prog, resume_session_id,
        )
    else:
        prog(0, len(chunks), "translating", "Translating…")
        result = await pipeline.translate_chunks(
            chunks=chunks, file_id=file_id, content_type=content_type,
            session_id=resume_session_id or None,
            chapter_indices=chap or None,
        )

    if pipeline.was_paused:
        result["completed_chunks"] = result.get("completed_chunks", 0)
        if humanizer_instance:
            await humanizer_instance.close()
        return result

    if use_pipelined:
        prog(result.get("completed_chunks", 0), len(chunks), "merging", "Merging polish…")
        merged_count = _merge_humanized_into_output(root, file_id, pipeline.session_manager, result.get("session_id"))
        result["humanized_chunks"] = merged_count

    # Consistency pass — now runs LAST when pipelined (was Phase 3, before humanize)
    prog(result.get("completed_chunks", 0), len(chunks), "consistency", "Checking consistency…")
    try:
        from consistency.consistency_pass import ConsistencyPass
        ai_config = _load_ai_config(root)
        session_id = result.get("session_id")
        cp = ConsistencyPass(root, ai_config)
        issues = await cp.run(session_id, []) if session_id else []
        fixable = [i for i in issues if i.issue_type == "term"]
        if fixable:
            fix_summary = cp.apply_fixes(session_id, fixable)
            if use_pipelined:
                fixed_n = await _apply_consistency_fix_pipelined(
                    pipeline, humanizer_instance, root, file_id, session_id,
                    fix_summary["dirty_chunks"], chunks,
                )
                result["consistency_fixed"] = fixed_n
            else:
                # existing behavior, unchanged — full re-translate via translate_chunks
                result = await pipeline.translate_chunks(
                    chunks=chunks, file_id=file_id, content_type=content_type,
                    session_id=resume_session_id or None,
                    chapter_indices=chap or None,
                )
        result["consistency_issues"] = len(issues)
    except Exception as ce:
        logger.warning(f"Consistency pass skipped: {ce}")

    # Phase 4: humanize — SKIP when already pipelined, otherwise unchanged (existing code)
    if enable_humanize and not use_pipelined:
        prog(result.get("completed_chunks", 0), len(chunks), "humanize", "Polishing…")
        try:
            from humanizer import Humanizer
            ai_config = _load_ai_config(root)
            humanizer = Humanizer(root, ai_config, target_lang=target_lang,
                                  content_type=content_type, rule_id=rule_id or "")
            try:
                hr = await humanizer.humanize_file(file_id)
                if hr.get("ok"):
                    result["humanized_chunks"] = hr.get("chunks", 0)
                    result["humanized_items"] = hr.get("items", 0)
            finally:
                await humanizer.close()
        except Exception as he:
            logger.warning(f"Humanize pass skipped: {he}")

    if humanizer_instance:
        await humanizer_instance.close()

    # Sync knowledge → memory — UNCHANGED
    try:
        _sync_knowledge_to_memory(root)
    except Exception as se:
        logger.warning(f"Memory sync skipped: {se}")

    result["completed_chunks"] = result.get("completed_chunks", len(chunks))
    return result
```

Everything not shown above (`Phase 0` bootstrap block, the final `_sync_knowledge_to_memory` call, the return shape) stays exactly as it is today — this is a reorder + branch, not a rewrite. Diff against the real current file carefully; the snippet above is the target shape, not a literal patch.

### 2.6 Batch B tests

New file `backend/tests/test_pipelined_translate_humanize.py`:

1. `pipeline_polish=True, enable_humanize=True` → asserts `_pipelined_translate_and_humanize` was used (mock `Humanizer.humanize_items`, assert call count == chunk count, assert every chunk got `save_chunk_humanized`).
2. `pipeline_polish=False, enable_humanize=True` → asserts the OLD sequential path runs (`Humanizer.humanize_file` called once, `_pipelined_translate_and_humanize` NOT called).
3. `enable_humanize=False` → pipelined path never invoked regardless of `pipeline_polish`.
4. Consistency fix in pipelined mode: seed a locked-term drift, assert `_apply_consistency_fix_pipelined` patches only the flagged chunk in the output JSON — assert every OTHER chunk's `humanized` field is untouched (this is the regression test for the §0.3 clobber bug).
5. `_merge_humanized_into_output` with no humanized chunks returns `0` and doesn't rewrite the file (assert mtime/content unchanged — proves the no-op path is truly a no-op).
6. Pause mid-run (`pipeline.pause()` triggered by a mocked chunk 2 raising or via `pipeline._running = False`): assert the humanize consumer still drains and exits cleanly (no hung task, no exception escaping `_translate_one_file`).

---

## 3. Batch C — API + frontend wiring

### 3.1 `backend/api/models.py`

Add one field to `TranslationStartRequest` ([models.py:172-182](../backend/api/models.py#L172-L182)):

```python
class TranslationStartRequest(BaseModel):
    project_id: str
    file_id: str
    target_lang: str = ""
    enable_delta: bool = True
    enable_humanize: bool = False
    rule_id: str | None = None
    chapter_indices: list[int] = []
    mode: str = "ai"
    tier: str = "balanced"
    pipeline_polish: bool = True  # NEW: when enable_humanize=True, run polish concurrently
                                    # (trailing HUMANIZE_LAG chunks behind draft) instead of
                                    # after the full file finishes. No effect otherwise.
```

Do **not** add this field to `MultiFileTranslationStartRequest` in this batch — multi-file stays on the old sequential path. Out of scope (see §5).

### 3.2 `backend/api/translation.py` — endpoint wiring

Find the single-file `/translate/start` handler that calls `_translate_one_file(...)` (search for the call site — there are two: the initial start and the retry-after-error path, matching the pattern already fixed in `frontend/src/App.tsx` for `startTranslateTask`). Pass `pipeline_polish=data.pipeline_polish` through both.

### 3.3 `frontend/src/services/api.ts`

`startTranslateTask` ([api.ts:971-999](../frontend/src/services/api.ts#L971-L999)) gets one new trailing optional param:

```ts
export async function startTranslateTask(
  projectId: string,
  fileId: string,
  targetLang = '',
  enableDelta = true,
  ruleId?: string,
  chapterIndices?: number[],
  enableHumanize = false,
  mode = 'ai',
  tier = 'balanced',
  pipelinePolish = true,
): Promise<{ task_id: string }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/translate/start`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      project_id: projectId, file_id: fileId, target_lang: targetLang,
      enable_delta: enableDelta, rule_id: ruleId || '',
      chapter_indices: chapterIndices || [],
      enable_humanize: enableHumanize,
      mode: mode,
      tier: tier,
      pipeline_polish: pipelinePolish,
    }),
  })
  ...
}
```

### 3.4 `frontend/src/App.tsx`

No new UI control in this batch (default `true` covers everyone who already has the Humanize checkbox on — pure speed win, silent). Both call sites of `startTranslateTask` ([App.tsx:1328](../frontend/src/App.tsx#L1328) and [App.tsx:1339](../frontend/src/App.tsx#L1339)) keep their existing arguments; the new 10th param is optional and defaults to `true`, so **no edit is required there** unless DeepSeek wants to be explicit — if so, append `true` after `aiTier` at both call sites, nothing else changes.

### 3.5 Progress display

`taskStatus.step || taskStatus.phase` is already rendered raw ([App.tsx:1447](../frontend/src/App.tsx#L1447)) — the new phase strings (`"polishing"`, `"merging"`) and step text (`"Polished N"`, `"Merging polish…"`) need no frontend changes; they flow through the existing generic renderer exactly like `"bootstrap"` / `"consistency"` / `"humanize"` do today. Confirm this by reading the surrounding ~20 lines before assuming — if there's a hardcoded phase→label map anywhere, add the two new phases to it instead of leaving them to fall through untranslated.

### 3.6 Batch C tests

- `cd backend && python -m pytest tests/ -q` — full suite, not just new files (this batch touches request models and endpoint wiring, both have existing coverage).
- `cd frontend && npx tsc --noEmit`.
- Manual smoke (`/run` skill or `npm run dev` + `npm run electron:dev`):
  1. Open a project with an existing multi-chapter source file, target lang set.
  2. Enable Humanize checkbox, `translationMode='ai'`, tier `balanced`.
  3. Click Translate All. Watch progress step text — should show `"Chunk N/M"` then start showing `"Polished N"` interleaved (not all-translate-then-all-polish) once past `HUMANIZE_LAG` chunks.
  4. Compare total wall-clock against Humanize-on translate before this change (rough — should be visibly faster for files with more than ~10 chunks).
  5. Open the finished file in the editor — confirm every chunk shows polished (natural-sounding) text, not raw draft.
  6. Pause mid-translate, resume — confirm it completes without hanging or duplicate work.

---

## 4. Hard rules

- Never call `pipeline.translate_chunks()` a second time inside the pipelined path (§0.3). Use `_apply_consistency_fix_pipelined` instead.
- Humanize consumer is sequential (one chunk at a time), never parallel.
- `pipeline_polish` only takes effect when `enable_humanize=True`. Do not let it silently turn Humanize on.
- Multi-file translate (`start-multi`) is untouched in this plan — do not add `pipeline_polish` there.
- Fast Translate and Instant Translate are untouched — this plan only reaches code paths gated by `mode == 'ai'`.
- Always `await humanizer.close()` on every exit path of `_translate_one_file` (paused, error, success) for both the pipelined and Phase-4 humanizer instances — don't leak the provider connection.
- Keep the diff scoped to the files named above. Do not refactor `TranslationLoop` beyond the `on_progress` kwarg addition.

## 5. Out of scope

- Multi-file translate pipelining.
- A user-facing lag/concurrency slider (HUMANIZE_LAG stays a backend constant).
- Applying this to Fast Translate or Instant Translate.
- Tier-2 (AI pronoun) consistency check — it already never runs in the current code (`cp.run(session_id, [])` always passes an empty dirty list), and this plan preserves that call exactly. Enabling it is a separate, later plan.
- Batch Translate (provider batch API) — separate workflow, not affected.
