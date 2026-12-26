# [18-PLAN] Fast Translate — Bare AI, No Pipeline ("Mì ăn liền")

**Status**: Ready for implementation
**Scope**: AI translation stripped of all quality layers — no Director, no memory, no glossary injection, no humanizer, no retry, no delta extraction. Better quality than Instant (MT), but "loses its soul" compared to full AI pipeline. Any language pair. Works standalone or inside a project. Supports paste text and file import.
**Warning shown to user**: "Dịch nhanh bằng AI — tốt hơn MT nhưng không có bộ nhớ, glossary hay chỉnh sửa chất lượng. Kết quả ở mức chấp nhận được."
**Target executor**: Main (Claude Sonnet).
**Phasing**: 2 batches. A: Backend bare-AI endpoint. B: Frontend UI panel.
**Test gate**: `npx tsc --noEmit` clean + `python -m pytest tests/ -q` (117+) after each batch.
**Dependencies**: [19-PLAN] Standalone Session for ephemeral save. Requires at least one AI provider configured.

---

## 0. Why (problem statement)

| Use case | Best mode |
|---|---|
| "Hiểu đại ý đoạn này nói gì" | Instant (MT) |
| "Dịch cái này ra bản đọc được, không cần xịn" | **Fast (bare AI)** |
| "Dịch ra thành phẩm, giữ văn phong, đúng tên nhân vật" | AI (full pipeline) |

Fast Translate fills the gap between "understand" and "publish". Use cases: translating a random article, checking a game string, previewing a chapter before committing to a full project.

---

## 1. What "bare AI" means

**Stripped out** (compared to full pipeline):
- Director bootstrap/delta — no glossary extraction, no character profiling
- Memory injection — no `glossary.md`, no `characters.md`, no `summaries.md`
- Humanizer pass — no soul/vividness post-processing
- Retry logic — one shot, no retry on low quality score
- Token cost tracking — no `cost_tracker.py`
- Chunk splitting by semantic boundary — split by character count only (simple)

**Kept**:
- AI provider abstraction (`director/ai_provider.py`) — reuse existing
- Source/target language in prompt
- Basic system prompt for translation style
- File chunking (large files split into chunks, translated sequentially)

**Optional context** (injected only if project is open and has data):
- `source_lang` / `target_lang` from project config
- Up to 5 glossary entries if project glossary exists (lightweight hint, not full injection)

---

## 2. Batch A — Backend bare-AI endpoint

### 2.1 System prompt

```python
_FAST_TRANSLATE_PROMPT = """\
You are a translator. Translate the following {source_lang} text to {target_lang}.
Output only the translation. Do not explain, do not add notes, do not skip any content.
Preserve formatting (line breaks, punctuation, paragraph structure).
"""
```

Simple and direct. No character names, no style guidance, no glossary — that is intentional.

### 2.2 New endpoint: `POST /api/fast-translate`

```python
class FastTranslateRequest(BaseModel):
    text: str
    source_lang: str = "auto"
    target_lang: str = "vi"
    project_id: str | None = None   # optional — inject minimal project context if provided

class FastTranslateResponse(BaseModel):
    translation: str
    chunks_processed: int
    latency_ms: int
    provider: str   # "claude" | "gpt" | "gemini" | "ollama" | "llamacpp"
```

```python
@router.post("/api/fast-translate", response_model=FastTranslateResponse)
async def fast_translate(req: FastTranslateRequest):
    import time
    t0 = time.monotonic()

    # Resolve provider
    config = await _get_ai_config(req.project_id)
    provider = get_provider(config)

    # Language detection if auto
    source_lang = req.source_lang
    if source_lang == "auto":
        from api.translation import _detect_lang
        source_lang = _detect_lang(req.text)

    # Optional: grab up to 5 glossary hints from project
    glossary_hint = ""
    if req.project_id:
        glossary_hint = await _get_mini_glossary(req.project_id, req.text, max_terms=5)

    # Split text into chunks (2000 chars each — simple split)
    chunks = _split_text(req.text, max_chars=2000)

    results = []
    for chunk in chunks:
        prompt = _FAST_TRANSLATE_PROMPT.format(
            source_lang=source_lang,
            target_lang=req.target_lang,
        )
        if glossary_hint:
            prompt += f"\nTerm reference:\n{glossary_hint}\n"
        prompt += f"\n{chunk}"

        result = await provider.generate(prompt, max_tokens=3000)
        results.append(result)

    return FastTranslateResponse(
        translation="\n\n".join(results),
        chunks_processed=len(chunks),
        latency_ms=int((time.monotonic() - t0) * 1000),
        provider=config.get("provider", "unknown"),
    )


def _split_text(text: str, max_chars: int = 2000) -> list[str]:
    """Split by paragraph boundaries up to max_chars."""
    paragraphs = text.split("\n\n")
    chunks, current = [], ""
    for para in paragraphs:
        if len(current) + len(para) > max_chars and current:
            chunks.append(current.strip())
            current = para
        else:
            current = (current + "\n\n" + para).strip() if current else para
    if current:
        chunks.append(current.strip())
    return chunks or [text]


async def _get_mini_glossary(project_id: str, text: str, max_terms: int = 5) -> str:
    """Extract up to max_terms glossary entries relevant to the text."""
    try:
        from orchestration.project_manager import get_project_path
        import json
        path = get_project_path(project_id) / "memory" / "glossary.md"
        if not path.exists():
            return ""
        content = path.read_text(encoding="utf-8")
        # Simple: find lines where source term appears in text
        lines = [l for l in content.splitlines() if "|" in l and not l.startswith("|---")]
        hits = [l for l in lines if any(cell.strip() in text for cell in l.split("|")[1:3])]
        return "\n".join(hits[:max_terms])
    except Exception:
        return ""
```

### 2.3 File translate via Fast mode

For file input (imported chunks), add `mode: "fast"` parameter to the existing multi-file or single-file translate endpoints — they skip the Director and call `_fast_translate_chunk` instead of the full pipeline.

```python
# In existing translate endpoint, add mode dispatch:
if translation_mode == "fast":
    return await _fast_translate_chunk(chunk_text, source_lang, target_lang, provider)
```

### 2.4 Acceptance — Batch A

```bash
python -m pytest tests/ -q    # 117+ pass

# Manual:
curl -X POST http://localhost:8000/api/fast-translate \
  -H "Content-Type: application/json" \
  -d '{"text": "The quick brown fox jumps over the lazy dog.", "source_lang": "en"}'
# → {translation: "Con cáo nâu nhanh nhẹn nhảy qua con chó lười.", provider: "claude", latency_ms: <3000}
```

---

## 3. Batch B — Frontend UI panel

### 3.1 "Fast Translate" panel

Same floating panel pattern as Instant Translate [16], different accent color (blue vs amber for Instant).

```
┌──────────────────────────────────────────────┐
│ ⚡ Fast Translate                    [×]      │
│                                              │
│  ┌──────────────────────────────────────┐   │
│  │ ⚠ Dịch nhanh bằng AI — không có bộ  │   │
│  │ nhớ hay chỉnh sửa chất lượng.        │   │
│  └──────────────────────────────────────┘   │
│                                              │
│  [Tự động ▾] → [Tiếng Việt ▾]              │
│                                              │
│  ┌──────────────────────────────────────┐   │
│  │ Paste or type text...                │   │
│  │                                      │   │
│  └──────────────────────────────────────┘   │
│  [+ Import file]                            │
│                                             │
│  [Dịch nhanh]                              │
│                                              │
│  ─────────────────────────────────────────  │
│  Con cáo nâu nhanh nhẹn...                 │
│          [📋 Copy]  claude · 1.2s · 1 chunk │
└─────────────────────────────────────────────┘
```

Warning banner always visible (not dismissible) — reminds user this is not production quality.

For file import: same file picker as ImportExportDialog, calls `/api/fast-translate` per chunk sequentially, shows progress bar.

### 3.2 Mode switcher (when inside a project)

In the main translation toolbar, add a mode pill:

```
[● AI Translate ▾]
  ─────────────────
  ● AI Translate      (full pipeline — default)
  ⚡ Fast Translate   ⚠ mất não
  🔤 Instant (MT)     ⚠ word-by-word
```

Selecting Fast or Instant shows the warning inline under the pill:
```
⚠ Fast mode: không có bộ nhớ hay chỉnh sửa chất lượng
```

Mode selection persists for the session but does NOT save to project config — next time the project opens it resets to AI Translate.

### 3.3 New component: `frontend/src/components/FastTranslatePanel.tsx`

Same structure as `InstantTranslatePanel.tsx` but calls `/api/fast-translate`. Key differences:
- Shows chunk progress bar for multi-chunk text
- Shows provider name + latency per chunk
- Warning banner always visible

### 3.4 i18n keys

```json
"fastTranslate.title": "Fast Translate"
"fastTranslate.warning": "Dịch nhanh bằng AI — không có bộ nhớ hay chỉnh sửa chất lượng. Kết quả ở mức chấp nhận được."
"fastTranslate.translate": "Dịch nhanh"
"fastTranslate.importFile": "Import file"
"fastTranslate.placeholder": "Paste text or import a file..."
"fastTranslate.processing": "Đang dịch chunk {n}/{total}..."
"translate.modeSelector.ai": "AI Translate"
"translate.modeSelector.fast": "Fast Translate"
"translate.modeSelector.instant": "Instant (MT)"
"translate.modeWarning.fast": "Fast mode: không có bộ nhớ hay chỉnh sửa chất lượng"
"translate.modeWarning.instant": "Instant mode: dịch word-by-word, mất ngữ cảnh"
```

### 3.5 Acceptance — Batch B

```bash
npx tsc --noEmit    # clean
# Manual smoke:
# 1. Open Fast Translate panel → warning banner visible
# 2. Paste text → Dịch nhanh → result appears, latency shown
# 3. Import .txt file → chunk progress bar → full translation
# 4. Inside project → mode pill → switch to Fast → warning shows under pill
# 5. Close project, reopen → mode resets to AI Translate
```

---

## 4. End-state file tree

```
New:
  frontend/src/components/FastTranslatePanel.tsx

Modified:
  backend/api/router.py              (POST /api/fast-translate)
  backend/api/models.py              (FastTranslateRequest/Response)
  backend/api/translation.py         (mode dispatch for file translate)
  frontend/src/App.tsx               (mode pill + Fast panel state)
  frontend/src/services/api.ts       (fastTranslate())
  5 locale files
```

---

## 5. Hard prohibitions

- **DO NOT** run Director, humanizer, or delta in Fast mode — that defeats the purpose.
- **DO NOT** inject full glossary/memory — at most 5 glossary hints, nothing more.
- **DO NOT** save mode preference to project config — always resets to AI Translate on project open.
- **DO NOT** hide the warning banner — user must always know they're in Fast mode.
- **DO NOT** retry failed chunks automatically — one shot, show error inline.

---

## 6. Out of scope

- Streaming output (token-by-token display).
- Parallel chunk translation (sequential is intentional — simpler, avoids rate limits).
- Custom system prompt for Fast mode.
- Quality scoring in Fast mode.
