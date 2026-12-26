# AI Translate Problem Analysis
**Date:** 30-05-2026
**Status:** Issues identified, pending fixes

---

## Problem Summary

Translation is extremely slow and outputs thinking content due to batch mode failing and falling back to item-by-item translation.

---

## Issue #1: Batch Mode Fails, Falls Back to Item-by-Item

**Severity:** CRITICAL (Performance)

### Symptoms
- 1 ebook chunk (20 items) = 20 API calls instead of 1
- Each item call includes thinking/CoT in output
- Translation speed: ~20-30 seconds per chunk instead of ~3-5 seconds

### Root Cause
```
1. translate_batch() calls _translate_batch_once()
2. _translate_batch_once() sends ALL items as JSON array to AI
3. AI model (reasoning model) includes CoT/Thinking in JSON response:
   
   "<think>
   Let me translate this carefully...
   [{"i":0,"translation":"Quý ngài"},{"i":1,"translation":"..."}]
   "
   
4. _parse_batch_response():
   - Finds "[" at position 30 → start of JSON
   - Finds "]" at correct end
   - json.loads() fails because "[...]" is truncated
   
5. Exception thrown → catches at line ~172-174 → fallback to item-by-item

6. translate_batch() item-by-item:
   - for item in items:
     - await self.translate() → 1 call per item
     - Each call sends FULL context+glossary+characters
     - Each call produces thinking output
```

### Code Location
- `backend/translator/translator_ai.py`
  - `_translate_batch_once()` (line ~203-243) — batch parsing
  - `_parse_batch_response()` (line ~245-267) — JSON extraction
  - `translate_batch()` (line ~149-201) — fallback logic
  - `translate()` (line ~111-147) — single item (also has thinking issue)

### Evidence
```
Original AI response for batch:
"<think>
The user wants me to translate...
[{"i":0,"translation":"Quý ngài"},{"i":1,"translation":"Đinh Nhụ Thang lại đòi tiền..."}]
</think>"

After _strip_thinking():
"[{"i":0,"translation":"Quý ngài"},{"i":1,"translation":"Đinh Nhụ Thang lại đòi tiền..."}]"

→ Missing closing ] → JSON parse fails → fallback
```

### Fix Direction
1. **Better JSON extraction** — find `[` and `]` more robustly
2. **Retry batch** — if first parse fails, retry once with cleaner prompt
3. **Smarter fallback** — don't fallback to 1-item calls, use mini-batch of 5-10 items

---

## Issue #2: Thinking/CoT Output in Translation

**Severity:** HIGH (Correctness)

### Symptoms
- Translation output contains `<think>...</think>` tags
- Sometimes thinking text appears before actual translation
- Output: `"Quý ngài Ừ, trong bối cảnh triều đình thì..."`

### Root Cause
```
1. _strip_thinking() in translator_ai.py (line ~297-300):
   text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)

2. Only strips content WITHIN tags
3. Does NOT strip thinking text that appears BEFORE the translation
```

### Code Location
- `backend/translator/translator_ai.py`
  - `_strip_thinking()` (line ~297-300)
  - `_clean_translation()` (line ~269-295) — also has partial strip but incomplete

### Fix Direction
1. **Strip text before first `"translation":` or before `[{`**
2. **Or:** Modify system prompt to explicitly ban CoT
3. **Or:** Use model with CoT disabled for translation

---

## Issue #3: No Progress Reporting from Backend

**Severity:** MEDIUM (UX)

### Symptoms
- Frontend polls every 3 seconds
- Each poll reads from disk (translated/{file_id}_translated.json)
- No real-time % progress — only chunk count when complete

### Root Cause
```
Backend pipeline:
- for chunk in chunks:
    - translate
    - save checkpoint
    - if on_progress: on_progress(i, total, "translated")

But on_progress callback is passed to start_translation() in router.py
and is NEVER CALLED during the async task.

Task status only shows "running" → "completed/failed"
```

### Code Location
- `backend/orchestration/pipeline.py` — `on_progress` param exists but not wired to task status
- `backend/api/router.py` — `_task_status` dict only updates on task complete/fail

### Fix Direction
1. Wire `on_progress` callback to update `_task_status`
2. Or use WebSocket to push progress updates

---

## Issue #4: Pause/Resume Not Fully Implemented

**Severity:** MEDIUM (UX)

### Symptoms
- Pause button exists but pipeline doesn't true-pause mid-chunk
- Resume sometimes starts from wrong chunk

### Root Cause
```
pipeline.pause() sets self._running = False
→ Current chunk completes
→ Loop exits after current chunk
→ Session marked as "paused"
→ Resume reads from get_next_untranslated_chunk()

But: translated output already saved, session state is correct
→ Resume SHOULD work, but frontend may have race condition
```

### Code Location
- `backend/orchestration/pipeline.py` — `pause()` (line ~188-193)
- `backend/orchestration/session_manager.py` — session state tracking

### Fix Direction
1. Test pause/resume cycle end-to-end
2. Fix race condition in frontend polling

---

## Issue #5: Language Detection Endpoint Returns Wrong Format

**Severity:** LOW (Minor)

### Symptoms
- `POST /detect-language` returns `{"detected": "ja", "error": null}`
- But frontend expects different format

### Code Location
- `backend/api/router.py` — line ~126-137

---

## Performance Comparison

| Scenario | Items | API Calls | Est. Time |
|----------|-------|-----------|-----------|
| **Batch mode (correct)** | 20 | 1 | ~3-5s |
| **Item-by-item (fallback)** | 20 | 20 | ~60-120s |
| **Current state** | 20 | 20 | ~60-120s |

**Impact:** Current state is ~20-30x SLOWER than expected.

---

## Priority Fix Order

1. **#1 + #2 (Critical)** — Fix batch mode parsing + strip thinking
2. **#3 (Medium)** — Add real progress reporting
3. **#4 (Medium)** — Test and fix pause/resume
4. **#5 (Low)** — Clean up detect-language

---

## Notes

- Translation speed test: 1 chunk (20 items) with batch mode should be ~3-5s
- With item-by-item fallback: ~60-120s (20-30x slower)
- Batch mode fails because reasoning models include CoT in response
- System prompt currently does NOT ban CoT explicitly