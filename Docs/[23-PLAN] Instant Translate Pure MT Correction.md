# [23-PLAN] Instant Translate Pure MT Correction

**Status**: Ready for DeepSeek implementation.
**Scope**: Fix Instant Translate so it is pure MT / local dictionary-style translation, never AI. Keep Fast Translate as bare AI. Keep AI Translate as full Director + memory pipeline.
**Target executor**: DeepSeek / CommandCodeBot.
**Test gate**: `cd backend && python -m pytest tests/test_instant_translate.py tests/test_fast_translate.py -q` and `cd frontend && npx tsc --noEmit`.

---

## 0. Problem

Product definition says:

```text
Instant Translate = pure MT, “Google Translate at home”, understand-only, no AI.
Fast Translate = bare AI, no Director/memory/humanizer.
AI Translate = full Director + Translator + memory pipeline, with AI tiers.
```

Current code violates this in two places:

1. `/api/instant-translate` has `quality: true` path that calls AI.
2. Project translation toolbar maps `translationMode === 'instant'` to backend `mode='fast'`, so project Instant uses bare AI instead of pure MT.

Both must be fixed.

---

## 1. Target behavior

### 1.1 Mode matrix

| Mode | Uses AI? | Uses Director/memory? | Backend path |
|---|---:|---:|---|
| Instant Translate | No | No | pure MT chain only |
| Fast Translate | Yes | No | bare AI path |
| AI Translate | Yes | Yes | full pipeline |
| AI Fast tier | Yes | Yes | full AI pipeline preset |
| AI Balanced tier | Yes | Yes | full AI pipeline preset |
| AI Quality tier | Yes | Yes | full AI pipeline preset |

### 1.2 Instant MT chain

Instant may use these backends only:

```text
vietphrase
nllb
google
stub/fallback error
```

Do not use:

```text
ai
fast_translate
Director pipeline
Translator AI provider
```

### 1.3 Failure behavior

If no MT backend can translate:

- Return clear error, not AI fallback.
- Example detail: `Instant Translate has no MT backend available for this language pair.`
- UI may suggest Fast Translate if user wants AI.

---

## 2. Backend changes

### 2.1 `backend/api/models.py`

Change Instant request/response docs and backend enum meaning.

Current:

```py
class InstantTranslateRequest(BaseModel):
    """Request for instant (MT or AI) translation."""
    text: str = Field(..., min_length=1, max_length=5000)
    source_lang: str = "auto"
    target_lang: str = "vi"
    quality: bool = False  # False = MT chain, True = AI
```

Target:

```py
class InstantTranslateRequest(BaseModel):
    """Request for instant pure-MT translation."""
    text: str = Field(..., min_length=1, max_length=5000)
    source_lang: str = "auto"
    target_lang: str = "vi"
```

Compatibility option:

```py
quality: bool | None = None  # deprecated, ignored; Instant is always pure MT
```

Pick shortest safe path:

- If frontend already stops sending `quality`, backend can keep optional deprecated field one release to avoid old clients breaking.
- Add comment: `ponytail: remove deprecated quality after standalone clients update.`

Response backend allowed values:

```py
backend: str   # "vietphrase" | "nllb" | "google"
```

Do not include `"ai"` for instant response.

### 2.2 `backend/api/router.py`

Remove AI path from Instant dispatch.

Current bad behavior:

```py
# Quality mode => AI directly
if quality:
    result = await _ai_translate(...)
    return result, "ai"
...
# Last resort: AI
result = await _ai_translate(...)
return result, "ai"
```

Target:

```py
async def _instant_translate_dispatch(text: str, source_lang: str, target_lang: str) -> tuple[str, str]:
    """Pure MT route. Never calls AI."""
```

Rules:

- Auto-detect language still OK.
- ZH→VI VietPhrase first still OK.
- JA route to Google still OK.
- Google fallback still OK.
- NLLB placeholder remains TODO if not implemented.
- No call to `_ai_translate` from instant path.
- If all MT backends fail, raise `HTTPException(status_code=503, detail=...)` in endpoint or return sentinel and endpoint raises.

Endpoint target:

```py
@api_router.post("/instant-translate", response_model=InstantTranslateResponse)
async def instant_translate(req: InstantTranslateRequest):
    """Translate text instantly with pure MT only — no AI fallback."""
```

### 2.3 New project instant file path in `backend/api/translation.py`

Current project toolbar cannot use Instant correctly because `/translate/start` only supports `ai` and `fast`.

Add `mode == "instant"` support in project translation endpoint.

Required helper:

```py
async def _instant_translate_file(
    project: dict,
    file_id: str,
    chunks: list[dict],
    target_lang: str,
    update_progress: callable,
) -> dict:
```

Behavior:

- Mirrors `_fast_translate_file` output shape.
- Calls `_instant_translate_dispatch`, not `_fast_translate_dispatch`.
- Does source language detection per item/chunk same as fast path.
- Saves to `translated/{file_id}_translated.json` same shape as fast path.
- Does not create Director session.
- Does not sync memory.
- Does not run humanizer.
- Does not use glossary hints.
- If some lines fail because MT backend unavailable, choose one policy and test it:
  - preferred: fail whole task with clear error before partial save, or
  - mark failed item statuses and set task failed.

Minimum code: copy `_fast_translate_file` then replace dispatch. No abstraction unless duplication becomes painful.

### 2.4 `TranslationStartRequest.mode`

Update doc comment:

```py
mode: str = "ai"  # "ai" full pipeline | "fast" bare AI | "instant" pure MT
```

Add mode validation if cheap:

```py
if data.mode not in {"ai", "fast", "instant"}:
    raise HTTPException(status_code=400, detail="mode must be ai, fast, or instant")
```

This prevents silent full AI when typo mode is sent.

### 2.5 Start endpoint mode branching

Current:

```py
if data.mode != "fast":
    pipeline = _get_or_create_pipeline(...)
else:
    pipeline = None
...
if data.mode == "fast":
    result = await _fast_translate_file(...)
else:
    result = await _translate_one_file(...)
```

Target:

```py
if data.mode == "ai":
    pipeline = _get_or_create_pipeline(...)
else:
    pipeline = None
...
if data.mode == "fast":
    result = await _fast_translate_file(...)
elif data.mode == "instant":
    result = await _instant_translate_file(...)
else:
    result = await _translate_one_file(...)
```

Completion status logic should treat `fast` and `instant` as no-session quick modes.

```py
if data.mode in {"fast", "instant"}:
    _task_status[task_id]["status"] = "completed"
    ...
```

### 2.6 Multi-file behavior

Do not add multi-file Instant in this plan unless there is time and tests.

Current `start-multi` uses full AI path despite request model having `mode`. For now:

- UI must not offer multi-file Instant/Fast.
- Backend may reject non-`ai` `start-multi` with 400 to avoid false support.
- If changing backend, add test.

---

## 3. Frontend changes

### 3.1 `frontend/src/services/api.ts`

Update types:

```ts
export async function startTranslateTask(..., mode = 'ai', tier = 'balanced')
```

No shape change needed if backend accepts `instant`.

Update instant API params:

Current:

```ts
quality?: boolean
```

Target:

```ts
// Instant is pure MT. No quality/AI toggle.
```

Remove `quality` from `instantTranslate` params, or keep optional deprecated but never send from UI.

### 3.2 `frontend/src/components/InstantTranslatePanel.tsx`

Remove Quality mode toggle.

Current bad UI:

```tsx
const [quality, setQuality] = useState(false)
...
quality: quality || undefined
...
<label>Quality mode</label>
```

Target:

- Remove `quality` state.
- Remove checkbox.
- Auto-translate dependency removes `quality`.
- Add small notice:

```text
Instant uses MT only. For AI draft, use Fast Translate.
```

- If backend returns 503/no MT backend, show message and optional text:

```text
No MT backend available for this language pair. Try Fast Translate for AI draft.
```

### 3.3 `frontend/src/App.tsx`

Fix project toolbar translate call.

Current bad behavior:

```ts
translationMode === 'instant' ? 'fast' : translationMode
```

Target:

```ts
translationMode
```

This appears twice in retry path. Change both.

Also update tooltip/warning copy:

```text
Instant mode: pure MT only, no AI/context/style.
Fast mode: bare AI, no Director memory/humanizer.
AI mode: full context pipeline; choose AI tier.
```

If project Instant fails due no MT backend, error surface from backend is OK.

### 3.4 `frontend/src/locales/*.json`

Update keys:

- Remove or de-emphasize `instantTranslate.quality`.
- Add copy:
  - `instantTranslate.pureMtNotice`
  - `instantTranslate.noMtBackendHint`
  - `translate.modeWarning.instant`: pure MT only, no AI/context/style.
  - `translate.modeWarning.fast`: bare AI, no Director memory/humanizer.
  - `translate.tier.*`: make clear these are AI tiers.

At least update `en.json` and `vi.json`. Other locales can use English fallback if current i18n supports fallback; if not, add same English strings to JA/KO/ZH to avoid missing keys.

### 3.5 Plans [21]/[22]

Update docs so DeepSeek does not preserve current wrong mapping.

Required doc changes:

- [21]: Instant project mode should become backend `mode='instant'`, not `mode='fast'`.
- [22]: remove instruction “preserve current mapping”; replace with “fix in [23] first or as prerequisite”.

---

## 4. Tests

### 4.1 Backend tests — `backend/tests/test_instant_translate.py`

Add unit tests by monkeypatching dispatch dependencies; do not call real Google/network.

Required tests:

1. `quality=True` does not call AI / ignored or rejected.
2. `_instant_translate_dispatch` never calls `_ai_translate` when Google/VietPhrase unavailable.
3. No MT backend raises/returns 503 from `/api/instant-translate`.
4. ZH→VI VietPhrase path returns `backend == "vietphrase"` when loaded.
5. Response backend never equals `"ai"`.

Example intent:

```py
async def boom_ai(*args, **kwargs):
    raise AssertionError("Instant must not call AI")
```

Monkeypatch `api.router._ai_translate = boom_ai`.

### 4.2 Backend tests — project mode

Add or extend test file, e.g.:

```text
backend/tests/test_project_instant_translate.py
```

Tests:

1. `/projects/{id}/translate/start` accepts `mode='instant'`.
2. It calls `_instant_translate_dispatch`, not `_fast_translate_dispatch`.
3. It writes translated output file.
4. Invalid mode returns 400.

Keep fixtures small. Reuse existing project/import test helpers if present.

### 4.3 Frontend validation

Run:

```bash
cd frontend && npx tsc --noEmit
```

Manual smoke:

1. Open Instant panel.
2. Confirm no Quality mode checkbox exists.
3. Translate ZH/JA/EN sample.
4. Backend label never shows AI.
5. Open project translation toolbar.
6. Select Instant.
7. Start translation.
8. Confirm request payload has `mode: "instant"`.
9. Select Fast.
10. Confirm request payload has `mode: "fast"`.
11. Select AI + AI Fast tier.
12. Confirm request payload has `mode: "ai", tier: "fast"`.

---

## 5. DeepSeek coding rules

### 5.1 Must do

- Make Instant pure MT everywhere.
- Remove AI quality toggle from Instant UI.
- Add backend `mode='instant'` path for project translation.
- Add tests proving Instant never calls AI.
- Keep Fast Translate as bare AI.
- Keep AI Translate as full pipeline.
- Keep AI tier only for AI mode.
- Keep output JSON shape compatible with existing translated viewer/export.

### 5.2 Must not do

- Do not call `_ai_translate` from Instant path.
- Do not call `_fast_translate_dispatch` from Instant project mode.
- Do not silently fall back to AI when MT fails.
- Do not rename Fast Translate to Instant.
- Do not change Director/Translator pipeline for AI mode.
- Do not add new dependencies.
- Do not wire real network calls in tests.
- Do not commit `backend/data/ai_config.json`.

---

## 6. Suggested implementation order

1. Backend: update `InstantTranslateRequest` docs/quality deprecation.
2. Backend: remove AI fallback from `_instant_translate_dispatch`.
3. Backend: add `_instant_translate_file` and `mode='instant'` branch.
4. Backend: add invalid mode validation.
5. Backend tests for Instant no-AI and project instant mode.
6. Frontend API type cleanup.
7. `InstantTranslatePanel`: remove quality toggle, add pure-MT notice.
8. `App.tsx`: send `translationMode` directly, no instant→fast mapping.
9. Locale copy update.
10. Update [21]/[22] references if not already done.
11. Run backend tests and frontend typecheck.

---

## 7. Files DeepSeek likely touches

Required:

```text
backend/api/models.py
backend/api/router.py
backend/api/translation.py
backend/tests/test_instant_translate.py
frontend/src/services/api.ts
frontend/src/components/InstantTranslatePanel.tsx
frontend/src/App.tsx
frontend/src/locales/en.json
frontend/src/locales/vi.json
```

Likely / if missing fallback keys:

```text
frontend/src/locales/ja.json
frontend/src/locales/ko.json
frontend/src/locales/zh.json
```

Recommended new test:

```text
backend/tests/test_project_instant_translate.py
```

Docs to keep in sync:

```text
Docs/[21-PLAN] LinguaGacha-Inspired Utility Hub + Model Manager + Director Tasks.md
Docs/[22-PLAN] UI UX Cleanup — Design Tokens Contrast Layout and Button Hierarchy.md
Docs/[23-PLAN] Instant Translate Pure MT Correction.md
```
