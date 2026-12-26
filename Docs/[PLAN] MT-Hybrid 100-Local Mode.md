# [PLAN] MT-Hybrid — 100% Local Mode (No API)

**Status**: Ready for phased implementation
**Scope**: Full offline operation: NLLB-200 generates translation draft, local LLM (7B–13B) post-edits it. No internet connection required at runtime. Director also runs locally but with a simplified prompt to stay within 7B capabilities.
**Target executor**: DeepSeek. Reviewer: Main.
**Phasing**: 3 batches. A: NLLB draft + post-edit prompt (shared with 50/50 plan, reuse if already done). B: Local Director simplified mode. C: Offline bootstrap + degraded-mode UI.
**Dependency**: This plan reuses `backend/mt/nllb_provider.py` and the `translation_mode` config field from `[PLAN] MT-Hybrid 50-50 Local-API Mode.md`. If that plan hasn't been implemented yet, implement Batches A of this plan OR that plan first — they are identical.

---

## 0. Why this mode (problem statement)

| Problem | Root cause | This plan's fix |
|---|---|---|
| Local 7B generates low-quality from-scratch translations | Too hard for 7B with no draft | Give it an NLLB draft to correct |
| Director bootstrap/delta crash with local models (JSON output) | Local 7B hallucinates schema | Simplified Director: plain-text output, parsed by regex |
| App can't run on air-gapped machines or without internet | Everything needs an API key | All models local (Ollama or GGUF) |
| Delta AI extraction fails silently | Local model can't produce structured JSON | Replace JSON prompt with a simpler key:value extraction |

The architecture:
```
NLLB-200-distilled (CPU, free, fast)    →  draft translation
Local 7B Qwen2.5 / Llama3               →  post-editor: fix names, honorifics, style
Local 7B (same or different model)      →  Director: simplified glossary + character extraction
                                            (no JSON, no summaries, plain-text output)
```

Director quality in 100% local mode is intentionally lower than API mode. The tradeoff: runs on a laptop with no internet at cost-zero.

---

## 1. Cross-cutting conventions (shared with 50/50 plan)

### 1.1 Config `translation_mode` field

```json
{ "translation_mode": "local_full" }
```
`local_full` is the new value for this mode. (`"mt_hybrid"` from the 50/50 plan uses API Director; `"local_full"` uses local Director.)

Full enum: `"api"` | `"local"` | `"mt_hybrid"` | `"local_full"`

### 1.2 `NllbProvider` (identical to 50/50 plan)

Reuse `backend/mt/nllb_provider.py` exactly as specified in `[PLAN] MT-Hybrid 50-50 Local-API Mode.md` §2.1. If already implemented, skip.

### 1.3 Language code mapping (same as 50/50 plan)

Reuse `NLLB_LANG_MAP` from the 50/50 plan. Same fallback: if language not in map, fall back to `"local"` mode with a warning.

---

## 2. Batch A — MT draft + post-edit (reuse from 50/50 plan)

This batch is **identical** to Batch A of `[PLAN] MT-Hybrid 50-50 Local-API Mode.md`. The `local_full` mode uses the same NLLB draft + post-edit prompt flow as `mt_hybrid`. The only difference is what runs the Director (Batch B below).

If Batch A of the 50/50 plan is already implemented:
- Add `"local_full"` to the mode check: `if translation_mode in ("mt_hybrid", "local_full"):` wherever `"mt_hybrid"` is checked.
- No other changes needed in this batch.

If not yet implemented: implement it following the 50/50 plan Batch A spec, then add `"local_full"` to all mode checks.

### Acceptance — Batch A (same as 50/50 plan Batch A acceptance)

```
cd backend && python -m pytest tests/ -q
```
All 117+ tests pass.

---

## 3. Batch B — Local Director simplified mode

### 3.1 Problem statement

Local 7B models fail at structured JSON output for Director tasks (glossary, character, delta extraction). The current `director/orchestrator.py` instructs the AI to output JSON; local models hallucinate fields or emit malformed JSON, causing silent crashes.

The fix: replace the JSON prompt with plain-text output using a `key: value` format the Director can parse with simple regex. Quality is lower but never crashes.

### 3.2 Simplified glossary prompt

New constant in `director/orchestrator.py` (or a new `director/local_prompts.py`):

```python
_LOCAL_GLOSSARY_PROMPT = """Read the text below. Extract up to 20 proper names (characters, places, items, titles).
For each, output one line in this exact format:
  TERM: <source term> | TRANS: <translation or romanization> | NOTE: <short note or leave blank>
Output ONLY these lines. No explanation, no JSON, no markdown.

Text:
{text}
"""
```

Parser function in `director/local_prompts.py`:
```python
import re

_GLOSSARY_LINE_RE = re.compile(
    r'TERM:\s*(?P<term>[^|]+)\|?\s*TRANS:\s*(?P<trans>[^|]+)\|?\s*NOTE:\s*(?P<note>.*)$',
    re.IGNORECASE
)

def parse_glossary_response(response: str) -> list[dict]:
    """Parse plain-text TERM:/TRANS:/NOTE: lines into glossary entries."""
    entries = []
    for line in response.splitlines():
        m = _GLOSSARY_LINE_RE.match(line.strip())
        if m:
            entries.append({
                "source": m.group("term").strip(),
                "target": m.group("trans").strip(),
                "note": m.group("note").strip(),
            })
    return entries
```

### 3.3 Simplified character prompt

```python
_LOCAL_CHARACTER_PROMPT = """Read the text below. Extract character names and their role/description.
For each character, output one line:
  NAME: <name> | ROLE: <role or title> | NOTE: <personality trait or leave blank>
Output ONLY these lines.

Text:
{text}
"""

_CHARACTER_LINE_RE = re.compile(
    r'NAME:\s*(?P<name>[^|]+)\|?\s*ROLE:\s*(?P<role>[^|]+)\|?\s*NOTE:\s*(?P<note>.*)$',
    re.IGNORECASE
)

def parse_character_response(response: str) -> list[dict]:
    entries = []
    for line in response.splitlines():
        m = _CHARACTER_LINE_RE.match(line.strip())
        if m:
            entries.append({
                "name": m.group("name").strip(),
                "role": m.group("role").strip(),
                "note": m.group("note").strip(),
            })
    return entries
```

### 3.4 Director mode dispatch

In `director/orchestrator.py`, the `run_bootstrap` and `run_delta` methods dispatch based on `translation_mode`:

```python
async def _extract_glossary(self, text: str) -> list[dict]:
    if self.translation_mode == "local_full":
        response = await self.ai.generate(_LOCAL_GLOSSARY_PROMPT.format(text=text))
        return parse_glossary_response(response)
    else:
        # existing JSON-based extraction
        ...

async def _extract_characters(self, text: str) -> list[dict]:
    if self.translation_mode == "local_full":
        response = await self.ai.generate(_LOCAL_CHARACTER_PROMPT.format(text=text))
        return parse_character_response(response)
    else:
        ...
```

`translation_mode` is stored on the `Orchestrator` instance (passed from `TranslationLoop` constructor).

### 3.5 Delta mode simplified

For delta extraction (after each chunk), when `translation_mode == "local_full"`:
- Skip JSON delta. Instead: run `_extract_glossary` on the translated chunk text, merge new entries into `glossary.md` (same merge logic as the existing glossary writer).
- Do NOT attempt to update `summaries.md` — arc summaries require coherent multi-paragraph output that local 7B can't reliably produce. Summaries stay empty in `local_full` mode.

If a summary file is empty in `local_full` mode, `context_builder.py` must not inject an empty section into the prompt (existing behavior: it already skips empty files — no change needed).

### 3.6 Memory file format compatibility

The simplified Director still writes to the same `memory/glossary.md`, `memory/characters.md` files as the full Director. The schema inside the files must remain compatible so that:
1. Switching from `local_full` to `api` mode later continues to read/update the same memory files.
2. Existing memory files created by the API Director are readable by `local_full` mode.

The existing `memory_manager.py` merge logic appends new entries and deduplicates by `source` field. The simplified parser must produce dicts with the same `source`/`target`/`note` keys as the JSON Director.

### 3.7 Acceptance — Batch B

New tests in `tests/test_local_director.py`:
- `TestGlossaryParser.test_parse_valid_lines`: feed 3 valid `TERM:/TRANS:/NOTE:` lines → 3 entries.
- `TestGlossaryParser.test_parse_ignores_malformed`: one valid line + two garbage lines → 1 entry.
- `TestCharacterParser.test_parse_characters`: 2 valid `NAME:/ROLE:/NOTE:` lines → 2 entries.
- `TestDirectorDispatch.test_local_mode_uses_plain_text_prompt`: mock `ai.generate`; with `translation_mode="local_full"`, verify `_LOCAL_GLOSSARY_PROMPT` is used, not the JSON prompt.
- `TestDirectorDispatch.test_api_mode_uses_json_prompt`: same mock; with `translation_mode="api"`, verify JSON schema is used.

```
cd backend && python -m pytest tests/ -q    # 117+ pass
```

---

## 4. Batch C — Offline bootstrap + degraded-mode UI

### 4.1 Offline bootstrap contract

When `translation_mode == "local_full"`:
- `run_bootstrap` is **always attempted** (even on slow machines) — local LLM is always "available".
- Timeout: 120s per bootstrap call (vs. 30s default for API calls). Configurable via `config.json["local_director_timeout_s"]`.
- If bootstrap times out or the local model returns no parseable entries, log a warning and continue with empty glossary/characters. Never fail the pipeline.
- No retry: if the model produced 0 entries, try once more with a shorter excerpt (first 1000 characters). If still 0, continue.

### 4.2 NLLB warm-up on startup

When `translation_mode == "local_full"` and `NllbProvider.is_available()`:
- Warm up the NLLB model on `FastAPI.on_startup` by translating a dummy 5-word sentence. This ensures the first real chunk doesn't take an extra 8–10s for model load.
- Log at INFO level: "NLLB warm-up complete."
- If warm-up fails (ctranslate2 error), log ERROR and set `_nllb_healthy = False` (module-level flag in `mt/__init__.py`). The pipeline then falls back to `"local"` mode (no draft) for this session.

### 4.3 UI — degraded mode indicator

When project `translation_mode == "local_full"` and `nllb_model_cached` is False:
- Show a banner in the translation panel: "NLLB model not downloaded. Translations will use local AI without MT draft."
- Provide a "Download NLLB" button (same endpoint as 50/50 plan §3.3).

When `translation_mode == "local_full"` and summaries are disabled:
- In the memory panel (if one exists), show a note: "Arc summaries disabled in 100% local mode."

### 4.4 i18n additions

Add to all 5 locales (supplement the keys from the 50/50 plan):
```
"settings.mode.localFull": "100% Local (offline)"
"settings.localFull.nllbMissing": "NLLB model chưa tải. Dịch không có bản nháp MT."
"settings.localFull.summariesDisabled": "Tóm tắt arc bị tắt ở chế độ 100% local."
"settings.localFull.directorTimeout": "Timeout Director (giây)"
```

### 4.5 Acceptance — Batch C

- `python -m pytest tests/ -q` — 117+ pass.
- `npx tsc --noEmit` clean.
- Manual smoke: create project with `translation_mode="local_full"`, no NLLB installed → banner shown in UI.
- Manual smoke: NLLB installed + Ollama running → translate 1 subtitle chunk → translated JSON exists, glossary.md updated.

---

## 5. Hard prohibitions

- **DO NOT** require internet access at runtime for `local_full` mode.
- **DO NOT** crash the pipeline if the local Director returns 0 entries — degrade gracefully.
- **DO NOT** write arc summaries in `local_full` mode (local 7B can't do it reliably).
- **DO NOT** call `NllbProvider.translate_batch` on the event loop thread — use `run_in_executor`.
- **DO NOT** break `"api"`, `"local"`, or `"mt_hybrid"` modes.
- **DO NOT** add `# noqa` or `type: ignore`.
- **DO NOT** bundle NLLB model weights in the repo or Docker image.

---

## 6. Out of scope

- CUDA acceleration for NLLB (CPU is the target; CUDA can be added later as a flag).
- Local embeddings-based translation memory retrieval.
- Fine-tuning NLLB or the post-editor for specific genres.
- Fully offline UI build (Electron without network access for package fetching is a separate task).
- Per-chunk quality scoring / automatic mode selection between `local_full` and `mt_hybrid`.

---

## 7. End-state (after all batches)

```
Reused from 50/50 plan (if done):
  backend/mt/nllb_provider.py
  backend/translator/translator_ai.py (mt_hybrid branch)

New/modified for local_full:
  backend/director/local_prompts.py    (new — TERM:/NAME: prompts + parsers)
  backend/director/orchestrator.py     (dispatch on translation_mode)
  backend/orchestration/pipeline.py    (120s timeout, warm-up on startup)
  backend/api/translation.py           (pass translation_mode="local_full")
  frontend/src/App.tsx                 (degraded-mode banner + mode selector)
  5 locale files                       (localFull.* keys)
  tests/test_local_director.py         (5 new unit tests)
```

Successful regeneration:
```
cd backend && python -m pytest tests/ -q    # 117+ pass, offline
cd frontend && npx tsc --noEmit            # clean
# Manual smoke: local_full mode, Ollama running, no API key → translation works.
```
