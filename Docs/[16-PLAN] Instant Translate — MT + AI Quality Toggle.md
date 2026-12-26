# [16-PLAN] Instant Translate — Pure MT ("Google Translate at home")

**Status**: Ready for implementation
**Scope**: "Google Translate at home" — pure MT, no AI, translate-to-understand only. Any language pair, any direction. Works standalone (no project) or inside a project. Supports paste text and file import. Results saved to project if open, or to ephemeral session (see [19-PLAN]).
**Warning shown to user**: "Dịch word-by-word — mất ngữ cảnh và sắc thái. Dùng để đọc hiểu, không phải xuất bản."
**Target executor**: Main (Claude Sonnet).
**Phasing**: 2 batches. A: Backend MT chain. B: Frontend UI panel.
**Test gate**: `npx tsc --noEmit` clean + `python -m pytest tests/ -q` (117+) after each batch.
**Dependencies**: [17-PLAN] VietPhrase for ZH→VI. [19-PLAN] Standalone Session for ephemeral save. NLLB-200 from MT-Hybrid plans.

---

## 0. Why (problem statement)

The full pipeline (Director → Translator → memory) adds 10–30s overhead and requires a project context. For quick lookups — checking a term, previewing a subtitle line, understanding a sentence — this is overkill. Users want a "Google Translate at home": paste text, get translation, done.

---

## 1. MT backend priority chain

```
Source language → Vietnamese:

ZH → Vietnamese:
  1. VietPhrase dictionary lookup ([17-PLAN])   →  <10ms, deterministic, offline
  2. NLLB-200 local                              →  ~200-500ms, offline
  3. Google Translate API (free tier)            →  ~300ms, online, 500k chars/month free
  ── quality toggle ──
  4. AI provider (project's configured LLM)      →  1-5s, uses API credits

EN → Vietnamese:
  1. NLLB-200 local                              →  ~200-500ms, offline
  2. Google Translate API                        →  ~300ms, online
  ── quality toggle ──
  3. AI provider

JA → Vietnamese:           ← NLLB weak for JP, Google first
  1. Google Translate API                        →  ~300ms, online
  2. NLLB-200 local                              →  fallback if offline
  ── quality toggle ──
  3. AI provider

Other pairs:
  1. Google Translate API  →  NLLB fallback  →  AI quality toggle
```

Backend selection is automatic based on source language and availability. User only sees the result and the quality toggle.

---

## 2. Batch A — Backend pipeline bypass

### 2.1 New endpoint: `POST /api/instant-translate`

In `api/router.py`:

```python
class InstantTranslateRequest(BaseModel):
    text: str
    source_lang: str = "auto"   # "zh", "en", "ja", "ko", etc. or "auto"
    target_lang: str = "vi"
    quality: bool = False        # False = MT, True = AI

class InstantTranslateResponse(BaseModel):
    translation: str
    backend: str    # "vietphrase" | "nllb" | "google" | "ai"
    latency_ms: int
```

```python
@router.post("/api/instant-translate", response_model=InstantTranslateResponse)
async def instant_translate(req: InstantTranslateRequest):
    import time
    t0 = time.monotonic()
    translation, backend = await _instant_translate_dispatch(
        req.text, req.source_lang, req.target_lang, req.quality
    )
    return InstantTranslateResponse(
        translation=translation,
        backend=backend,
        latency_ms=int((time.monotonic() - t0) * 1000),
    )
```

### 2.2 Dispatch logic `_instant_translate_dispatch`

```python
async def _instant_translate_dispatch(
    text: str, source_lang: str, target_lang: str, quality: bool
) -> tuple[str, str]:

    # Detect language if "auto"
    if source_lang == "auto":
        source_lang = _detect_lang(text)

    # Quality mode → AI directly
    if quality:
        result = await _ai_translate(text, source_lang, target_lang)
        return result, "ai"

    # ZH → VI: try VietPhrase first
    if source_lang in ("zh", "zh-hans", "zh-hant") and target_lang == "vi":
        from local_engine.vietphrase import translate as vp_translate, is_loaded
        if is_loaded():
            result = vp_translate(text)
            if result:
                return result, "vietphrase"

    # JA → VI: prefer Google over NLLB (NLLB weak for Japanese)
    if source_lang == "ja":
        result = await _google_translate(text, source_lang, target_lang)
        if result:
            return result, "google"

    # NLLB local (if available)
    result = await _nllb_translate(text, source_lang, target_lang)
    if result:
        return result, "nllb"

    # Google Translate fallback
    result = await _google_translate(text, source_lang, target_lang)
    if result:
        return result, "google"

    # Last resort: AI
    result = await _ai_translate(text, source_lang, target_lang)
    return result, "ai"
```

### 2.3 `_google_translate` helper

```python
async def _google_translate(text: str, source_lang: str, target_lang: str) -> str | None:
    """
    Uses Google Translate unofficial endpoint — no API key needed for small requests.
    Falls back gracefully if blocked.
    """
    try:
        import httpx, urllib.parse
        sl = source_lang if source_lang != "auto" else "auto"
        url = (
            "https://translate.googleapis.com/translate_a/single"
            f"?client=gtx&sl={sl}&tl={target_lang}&dt=t&q={urllib.parse.quote(text)}"
        )
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(url)
            data = r.json()
            return "".join(part[0] for part in data[0] if part[0])
    except Exception:
        return None
```

### 2.4 `_ai_translate` helper (quality mode)

```python
async def _ai_translate(text: str, source_lang: str, target_lang: str) -> str:
    """Minimal-context AI translation — no Director, no memory injection."""
    from director.ai_provider import get_provider
    from orchestration.project_manager import get_default_ai_config

    cfg = get_default_ai_config()   # reads from global settings, no project needed
    provider = get_provider(cfg)
    lang_name = {"vi": "Vietnamese", "en": "English", "ja": "Japanese", "zh": "Chinese"}.get(target_lang, target_lang)
    prompt = f"Translate the following text to {lang_name}. Output only the translation, no explanation.\n\n{text}"
    return await provider.generate(prompt, max_tokens=1024)
```

### 2.5 `_nllb_translate` (reuse from MT-Hybrid plan)

Reuse `NllbProvider` from `[PLAN] MT-Hybrid 50-50`. If not yet implemented, stub returns `None`.

### 2.6 Language detection `_detect_lang`

```python
def _detect_lang(text: str) -> str:
    """Heuristic language detection — no library needed for CJK vs Latin."""
    cjk = sum(1 for c in text if '一' <= c <= '鿿' or '぀' <= c <= 'ヿ')
    if cjk / max(len(text), 1) > 0.3:
        # Japanese hiragana/katakana check
        kana = sum(1 for c in text if '぀' <= c <= 'ヿ')
        return "ja" if kana / max(cjk, 1) > 0.2 else "zh"
    return "en"   # default fallback
```

### 2.7 Acceptance — Batch A

```bash
cd backend && python -m pytest tests/ -q    # 117+ pass
# Manual:
curl -X POST http://localhost:8000/api/instant-translate \
  -H "Content-Type: application/json" \
  -d '{"text": "今日は天気がいいです", "source_lang": "ja"}'
# → {translation: "Hôm nay thời tiết đẹp", backend: "google"|"nllb", latency_ms: <500}
```

---

## 3. Batch B — Frontend UI

### 3.1 "Instant Translate" panel

Accessible from the toolbar (lightning bolt icon `⚡`) — opens a floating panel, not a modal. Stays open while user works.

```
┌─────────────────────────────────────────────┐
│ ⚡ Instant Translate              [×]        │
│                                              │
│  [Tự động ▾] → [Tiếng Việt ▾]              │
│                                              │
│  ┌──────────────────────────────────────┐   │
│  │ Paste or type text here...           │   │
│  │                                      │   │
│  └──────────────────────────────────────┘   │
│                                              │
│  [Dịch ngay]              [✦ Quality mode]  │
│                                              │
│  ─────────────────────────────────────────  │
│  Hôm nay thời tiết đẹp.                    │
│                          [📋 Copy]  nllb ·3ms│
└─────────────────────────────────────────────┘
```

- Source/target language dropdowns (remember last used)
- "Quality mode" toggle → calls endpoint with `quality: true`
- Backend label shown subtly (nllb / google / ai / vietphrase)
- Latency shown in ms
- Copy button
- Auto-translate on paste (300ms debounce)
- No project required — works even on the home/welcome screen

### 3.2 New component: `frontend/src/components/InstantTranslatePanel.tsx`

State:
```ts
const [sourceText, setSourceText] = useState('')
const [result, setResult] = useState<{translation: string; backend: string; latency_ms: number} | null>(null)
const [quality, setQuality] = useState(false)
const [sourceLang, setSourceLang] = useState('auto')
const [loading, setLoading] = useState(false)
```

Auto-translate on input (debounced 300ms):
```ts
useEffect(() => {
  if (!sourceText.trim()) return
  const t = setTimeout(() => handleTranslate(), 300)
  return () => clearTimeout(t)
}, [sourceText, quality, sourceLang])
```

### 3.3 Toolbar button

In `App.tsx` toolbar, add:
```tsx
<button onClick={() => setShowInstantTranslate(v => !v)} title="Instant Translate">
  <Icons.Zap size={16} />
</button>
```

### 3.4 i18n keys

```json
"instantTranslate.title": "Instant Translate"
"instantTranslate.placeholder": "Paste or type text..."
"instantTranslate.translate": "Dịch ngay"
"instantTranslate.quality": "Quality mode"
"instantTranslate.copy": "Copy"
"instantTranslate.auto": "Auto-detect"
"instantTranslate.backend.nllb": "NLLB local"
"instantTranslate.backend.google": "Google Translate"
"instantTranslate.backend.vietphrase": "VietPhrase"
"instantTranslate.backend.ai": "AI"
```

Add to all 5 locale files.

### 3.5 api.ts additions

```ts
export async function instantTranslate(params: {
  text: string
  source_lang?: string
  target_lang?: string
  quality?: boolean
}): Promise<{ translation: string; backend: string; latency_ms: number }> {
  const res = await fetch(`${API_BASE}/api/instant-translate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  })
  if (!res.ok) throw new Error(await res.text())
  return res.json()
}
```

### 3.6 Acceptance — Batch B

```bash
npx tsc --noEmit    # clean
# Manual smoke:
# 1. Click ⚡ → panel opens
# 2. Paste Japanese text → auto-translates within 500ms, backend label shows
# 3. Toggle Quality mode → AI result appears, backend shows "ai"
# 4. Click Copy → clipboard contains translation
# 5. Panel stays open while switching project files
```

---

## 4. End-state file tree

```
New:
  backend/api/models.py              (InstantTranslateRequest/Response added)
  frontend/src/components/InstantTranslatePanel.tsx

Modified:
  backend/api/router.py              (POST /api/instant-translate)
  frontend/src/App.tsx               (toolbar button + panel state)
  frontend/src/services/api.ts       (instantTranslate())
  5 locale files
```

---

## 5. Hard prohibitions

- **DO NOT** inject project memory or glossary in instant translate — it must work without a project.
- **DO NOT** run Director for quality mode — just a bare AI translate prompt.
- **DO NOT** make the Google Translate call blocking — always `async` with timeout.
- **DO NOT** require Google API key — use the free `gtx` client endpoint; degrade gracefully if unavailable.
- **DO NOT** store translation history — instant translate is stateless by design.
- **DO NOT** use the unofficial Google endpoint for batches >500 chars without chunking.

---

## 6. Out of scope

- Translation history / clipboard memory.
- Side-by-side bilingual view.
- Sentence alignment.
- Custom MT model selection per language pair.
- Offline Google Translate cache.
