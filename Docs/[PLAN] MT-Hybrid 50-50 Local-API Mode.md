# [PLAN] MT-Hybrid — 50/50 Local+API Mode

**Status**: Ready for phased implementation
**Scope**: Add NLLB-200 neural MT as a fast draft layer, then use a local LLM (7B) as a post-editor instead of a from-scratch translator. Director stays on API (cheap, rare). This gives near-API quality at near-zero running cost.
**Target executor**: DeepSeek. Reviewer: Main.
**Phasing**: 2 batches. A: MT draft engine + integration. B: Director API override + config UI.

---

## 0. Why this mode (problem statement)

| Problem | Root cause | This plan's fix |
|---|---|---|
| Local 7B generates bad grammar/names | From-scratch translation is too hard for 7B | 7B only edits an NLLB draft — much easier task |
| Delta/bootstrap fail silently with local models | Local models can't output structured JSON | Director uses API (rare, cheap) |
| App needs to run on many machines | Full-API requires internet + cost | NLLB on CPU (600MB), API only for Director |

The architecture:
```
NLLB-200-distilled (CPU, free, fast)  →  draft translation
Local 7B Qwen2.5                      →  post-editor: fix names, honorifics, style
API (DeepSeek V3 / Gemini Flash)      →  Director only (bootstrap + delta, rare)
```

Post-editing prompt is simpler: "Here is the source and a machine translation draft. Fix names per glossary, correct honorifics, improve dialogue flow." This is dramatically easier than "translate from scratch with all these rules."

---

## 1. Cross-cutting conventions

### 1.1 Config schema — new `translation_mode` field

Add to per-project `config.json`:
```json
{
  "translation_mode": "api" | "local" | "mt_hybrid"
}
```
Default: `"api"` — backward compatible, existing projects unaffected.

`mt_hybrid` activates the MT draft layer. `local` is the existing pipeline unchanged.

### 1.2 MT provider interface

New file `backend/mt/nllb_provider.py`:
```python
class NllbProvider:
    def __init__(self, model_name: str = "facebook/nllb-200-distilled-600M",
                 src_lang: str = "eng_Latn", tgt_lang: str = "vie_Latn",
                 device: str = "cpu"):
        ...
    def translate_batch(self, texts: list[str]) -> list[str]:
        """Synchronous batch translation. Raises RuntimeError on import failure."""
        ...
    def is_available(self) -> bool:
        """True if ctranslate2 + sentencepiece are installed and model is loaded."""
        ...
```

The provider is **synchronous** (ctranslate2 is not async-compatible). Wrap calls in `asyncio.get_event_loop().run_in_executor(None, ...)` at the call site.

### 1.3 Language code mapping

NLLB uses FLORES-200 language codes. Map from the project's `source_lang`/`target_lang`:

```python
NLLB_LANG_MAP = {
    "en": "eng_Latn",
    "vi": "vie_Latn",
    "zh": "zho_Hans",
    "ja": "jpn_Jpan",
    "ko": "kor_Hang",
}
```
If a project's language is not in `NLLB_LANG_MAP`, fall back to `"api"` mode silently and log a warning. Do NOT crash.

### 1.4 New dependencies (backend only)

```
ctranslate2>=4.0.0
sentencepiece>=0.2.0
```
Add to `backend/requirements.txt`. These are optional — if not installed, `is_available()` returns False and `mt_hybrid` gracefully falls back to `"local"` mode.

The NLLB model weights (~1.2GB) are NOT bundled. On first use, `NllbProvider.__init__` downloads them via `huggingface_hub.snapshot_download` (already a transitive dep). Cache dir: `~/.cache/huggingface/`. Document this in the UI (see Batch B).

---

## 2. Batch A — MT provider + post-edit prompt + fallback

### 2.1 MT provider (`backend/mt/nllb_provider.py`)

- Lazy import: `from ctranslate2 import Translator` and `from sentencepiece import SentencePieceProcessor` inside `__init__` so import failure doesn't break the rest of the app.
- `__init__` loads the CTranslate2-converted model from HuggingFace Hub (`ctranslate2` format model: `Helsinki-NLP/opus-mt-en-vi` OR `facebook/nllb-200-distilled-600M` CTranslate2 converted). Use `facebook/nllb-200-distilled-600M` converted to CTranslate2 format (available on HuggingFace as `Helsinki-NLP/nllb-200-distilled-600M-ct2` or equivalent).
  
  **Note**: If a pre-converted CTranslate2 model is not available under the exact ID, use the original `facebook/nllb-200-distilled-600M` via the `transformers` pipeline instead. Document whichever is chosen in comments.

- `translate_batch(texts)`: tokenize → translate → detokenize. Batch up to 16 items at once.
- `is_available()`: wraps the lazy import check in `try/except ImportError`.
- Thread-safe: the provider instance is created once per process (singleton in `mt/__init__.py` via a module-level `_instance: NllbProvider | None = None` + `get_nllb_provider()` factory).

### 2.2 Post-edit system prompt block

New constant in `backend/translator/translator_ai.py`:

```python
_POST_EDIT_PREFIX = """You are a post-editor. You will receive a source text and a rough machine translation draft.
Your task: improve the draft, do NOT retranslate from scratch.
Fix only:
1. Proper names and character names — use the Glossary exactly.
2. Honorifics and titles — follow the genre rules strictly.
3. Unnatural phrasing — minimal rewrite; preserve meaning.
4. Missing or extra punctuation compared to source.
Keep every sentence that is already correct. Output only the corrected translation, one line per source line.
"""
```

Inject this BEFORE the genre block when `translation_mode == "mt_hybrid"`. The existing `_build_system_prompt` accepts a `mode` parameter for this:

```python
def _build_system_prompt(
    target_lang, source_lang, genre, content_type, style_note, custom_rule,
    *, translation_mode: str = "api"
) -> str:
    prefix = _POST_EDIT_PREFIX if translation_mode == "mt_hybrid" else _PROMPT_PREFIX
    ...
```

### 2.3 Modified user prompt for mt_hybrid

In `translator_ai.py::translate_batch`, when `translation_mode == "mt_hybrid"`:

1. Run `nllb_provider.translate_batch([item["text"] for item in items])` to get draft translations.
2. Inject draft into the user message alongside source:
   ```
   ## Source
   [i=0] Hello, world.
   
   ## Machine Translation Draft
   [i=0] Xin chào thế giới.
   
   ## Glossary
   ...
   ```
3. Ask the AI to return the corrected JSON batch (same format as always).

Fall back to the standard `"local"` prompt (no draft) if:
- `nllb_provider.is_available()` returns False
- `nllb_provider.translate_batch()` raises (timeout, memory error)
- Draft list length doesn't match `items` length

Log fallbacks at WARNING level.

### 2.4 `translation_mode` propagation

`TranslationLoop` constructor adds `translation_mode: str = "api"` parameter. It passes it to `TranslatorAi` which passes it to `_build_system_prompt` and `translate_batch`.

`_get_or_create_pipeline` in `translation.py` reads `translation_mode` from the project config and passes it through.

### 2.5 Acceptance — Batch A

```
cd backend
python -c "import ast; ast.parse(open('mt/nllb_provider.py',encoding='utf-8').read()); ast.parse(open('translator/translator_ai.py',encoding='utf-8').read()); print('syntax OK')"
python -m pytest tests/ -q
```
New test file `tests/test_mt_hybrid.py`:
- `TestNllbProvider.test_is_available_false_when_not_installed`: monkeypatch ctranslate2 import to raise ImportError → `is_available()` returns False.
- `TestNllbProvider.test_translate_batch_offline`: skip if ctranslate2 not installed; otherwise translate 2 English sentences to Vietnamese and assert non-empty output.
- `TestPostEditPrompt.test_post_edit_prefix_injected`: with `translation_mode="mt_hybrid"`, verify `_POST_EDIT_PREFIX` appears in the system prompt from `_build_system_prompt`.
- `TestPostEditPrompt.test_fallback_to_local_when_nllb_unavailable`: when `NllbProvider.is_available()` returns False, the translate_batch call proceeds with the standard prompt (no draft section in user message).
All offline-capable tests must pass < 4s.

---

## 3. Batch B — Director API override + config UI

### 3.1 Separate AI roles for mt_hybrid

When `translation_mode == "mt_hybrid"`, the project uses SEPARATE AI configs:
- **Translator role**: reads from `config.json["ai"]["translator"]` (local Ollama/GGUF)
- **Director role**: reads from `config.json["ai"]["director"]` (API key required)

If `config.json["ai"]["mode"] == "shared"`, `mt_hybrid` falls back to `"local"` and logs a warning: "mt_hybrid requires separate director/translator configs; falling back to local mode."

### 3.2 Config UI (`frontend/src/App.tsx`)

In the AI settings section (wherever the existing provider dropdowns live), add a new `Translation Mode` segmented control:

```
[API]  [Local]  [MT Hybrid]
```

- `API`: existing behavior. Single provider config shown.
- `Local`: existing behavior. Single provider config shown.  
- `MT Hybrid`: shows TWO sections — "Translator (Local)" and "Director (API)". Each gets its own provider/model selector. Also shows a note: "NLLB-200 model (~1.2GB) will be downloaded on first use."

Save `translation_mode` to `config.json` on change (via existing `updateProjectConfig` API or equivalent).

### 3.3 NLLB download status endpoint

`GET /api/projects/{project_id}/mt/status`:
```json
{
  "nllb_available": bool,       // ctranslate2 installed
  "nllb_model_cached": bool,    // model weights in ~/.cache/huggingface/
  "nllb_model_size_mb": int,    // 0 if not cached
}
```
Frontend shows a "Download NLLB model" button (calls `POST /api/mt/download`) when `nllb_model_cached` is False and mode is `mt_hybrid`. Download runs as a background task; status is polled.

### 3.4 i18n

Add to all 5 locales:
```
"settings.translationMode": "Chế độ dịch"
"settings.mode.api": "API (chất lượng cao)"
"settings.mode.local": "Local AI"
"settings.mode.mtHybrid": "MT Hybrid (local + API Director)"
"settings.nllb.downloading": "Đang tải model NLLB-200..."
"settings.nllb.notCached": "Chưa có model NLLB (~1.2GB)"
"settings.nllb.download": "Tải về"
"settings.nllb.ready": "NLLB sẵn sàng"
```

### 3.5 Acceptance — Batch B

- `npx tsc --noEmit` clean.
- `GET /api/projects/{id}/mt/status` returns correct JSON.
- Config UI shows correct sections for each mode (manual smoke).
- `python -m pytest tests/ -q` still 117+ pass.

---

## 4. Hard prohibitions

- **DO NOT** modify `TranslationStartRequest` or `translate_chunks` signatures.
- **DO NOT** bundle NLLB model weights in the repo or Docker image.
- **DO NOT** make ctranslate2/sentencepiece hard dependencies — if unavailable, silently fall back to `"local"` mode.
- **DO NOT** call `NllbProvider.translate_batch` on the event loop thread — use `run_in_executor`.
- **DO NOT** break `"api"` or `"local"` modes by any change in this plan.
- **DO NOT** add a new ViewId or router library.
- **DO NOT** add `# noqa` or `type: ignore`.

---

## 5. Out of scope

- Fine-tuning or quantizing NLLB for specific domain (Chinese palace drama).
- Source languages not in `NLLB_LANG_MAP` (can be added later by extending the dict).
- Multi-GPU or CUDA inference (CPU is the target; CUDA can be a later flag).
- Automatic selection of best post-edit model based on VRAM detection.
- Per-chunk quality scoring to decide when to use draft vs. from-scratch.

---

## 6. End-state (after both batches)

```
1 new file: backend/mt/nllb_provider.py
1 modified: backend/translator/translator_ai.py (_POST_EDIT_PREFIX + mt_hybrid branch)
1 modified: backend/translation/translation_loop.py (translation_mode param)
1 modified: backend/api/translation.py (reads + passes translation_mode)
1 new endpoint: GET /api/projects/{id}/mt/status + POST /api/mt/download
1 frontend section: Translation Mode selector in AI settings
5 locale files: new settings.mode.* + settings.nllb.* keys
2 new deps in requirements.txt: ctranslate2, sentencepiece
```

Successful regenerate:
```
cd backend && python -m pytest tests/ -q    # 117+ pass, offline
cd frontend && npx tsc --noEmit            # clean
# Manual smoke: set mode=mt_hybrid, translate 1 subtitle chunk →
#   system prompt contains _POST_EDIT_PREFIX,
#   user message contains "## Machine Translation Draft" section.
```
