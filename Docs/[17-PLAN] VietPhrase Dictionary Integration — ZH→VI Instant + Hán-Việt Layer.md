# [17-PLAN] VietPhrase Dictionary Integration — ZH→VI Instant + Hán-Việt Layer

**Status**: Ready for implementation
**Scope**: Integrate the open-source VietPhrase dictionary (878K entries) as a zero-latency ZH→VI lookup engine. Used by two features: (1) Instant Translate [16] for fast Chinese→Vietnamese, (2) the Hán-Việt terminology layer in the main pipeline (supersedes [3A-TODO]).
**Source data**: `VietPhrase.txt` (878,800 entries, 32 MB) + `LuatNhan.txt` (24,000 entries) from https://github.com/truyencuatui/VietPhrase — Apache/public domain.
**Target executor**: Main (Claude Sonnet).
**Phasing**: 2 batches. A: Dictionary loader + lookup engine. B: Pipeline integration + Instant Translate hookup.
**Test gate**: `python -m pytest tests/ -q` (117+) after each batch.
**Supersedes**: [3A-TODO] Hán-Việt Deterministic Dictionary — this plan implements what that TODO specified.

---

## 0. Why (problem statement)

| Problem | This plan's fix |
|---|---|
| ZH→VI instant translate needs AI/NLLB (slow) | VietPhrase dict: <10ms deterministic lookup |
| Main pipeline has no ZH terminology layer | Inject VietPhrase matches into Translator context |
| [3A-TODO] Hán-Việt dict blocked on data source | VietPhrase.txt IS the data source (878K entries) |
| Chinese novel proper nouns not recognized | Names dict (158K entries in full VietPhrase suite) |

---

## 1. Dictionary format

`VietPhrase.txt` format (tab-separated):
```
汉字\t Vietnamese translation\n
```
Example:
```
你好	Xin chào
天气	Thời tiết
```

`LuatNhan.txt` — same format, pronoun/name rules:
```
他	anh ấy
她	cô ấy
```

Both files are UTF-8. No header. Simple key→value per line.

---

## 2. Batch A — Dictionary loader + lookup engine

### 2.1 New directory

```
backend/local_engine/vietphrase/
  __init__.py          ← exports translate(), is_loaded(), load()
  loader.py            ← parse + load VietPhrase.txt into memory
  lookup.py            ← longest-match segmentation + lookup
  downloader.py        ← download dict files from GitHub releases
```

### 2.2 `loader.py`

```python
from pathlib import Path

_DATA_DIR = Path(__file__).parent.parent.parent / "data" / "vietphrase"
_VP_FILE  = _DATA_DIR / "VietPhrase.txt"
_LN_FILE  = _DATA_DIR / "LuatNhan.txt"

_dict: dict[str, str] = {}
_loaded = False


def load(force: bool = False) -> bool:
    """Load dictionary files into memory. Returns True if successful."""
    global _dict, _loaded
    if _loaded and not force:
        return True
    if not _VP_FILE.exists():
        return False

    d: dict[str, str] = {}
    for path in [_VP_FILE, _LN_FILE]:
        if not path.exists():
            continue
        with open(path, encoding="utf-8", errors="ignore") as f:
            for line in f:
                parts = line.rstrip("\n").split("\t", 1)
                if len(parts) == 2 and parts[0]:
                    d[parts[0]] = parts[1]

    _dict = d
    _loaded = True
    return True


def is_loaded() -> bool:
    return _loaded


def get_dict() -> dict[str, str]:
    return _dict
```

### 2.3 `lookup.py` — longest-match segmentation

```python
from .loader import get_dict, is_loaded

MAX_WORD_LEN = 8   # max Chinese word length to try

def translate(text: str) -> str:
    """
    Segment Chinese text by longest-match and translate each segment.
    Falls back to character-by-character for unknown segments.
    Returns Vietnamese string.
    """
    if not is_loaded():
        return ""

    d = get_dict()
    result = []
    i = 0
    n = len(text)

    while i < n:
        matched = False
        for length in range(min(MAX_WORD_LEN, n - i), 0, -1):
            segment = text[i:i + length]
            if segment in d:
                result.append(d[segment])
                i += length
                matched = True
                break
        if not matched:
            # Unknown character: keep as-is (proper nouns, punctuation)
            result.append(text[i])
            i += 1

    return " ".join(result)


def lookup_term(term: str) -> str | None:
    """Direct single-term lookup (for glossary injection)."""
    if not is_loaded():
        return None
    return get_dict().get(term)
```

### 2.4 `downloader.py` — fetch dict files on demand

```python
import asyncio
import httpx
from pathlib import Path
from .loader import _DATA_DIR, _VP_FILE, _LN_FILE

# Raw file URLs from the GitHub repo
_VIETPHRASE_URL = "https://raw.githubusercontent.com/truyencuatui/VietPhrase/master/VietPhrase.txt"
_LUATNHAN_URL   = "https://raw.githubusercontent.com/truyencuatui/VietPhrase/master/LuatNhan.txt"


async def download_dicts(progress_cb=None) -> bool:
    """Download VietPhrase.txt + LuatNhan.txt. progress_cb(pct: int) called during download."""
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    files = [(_VIETPHRASE_URL, _VP_FILE), (_LUATNHAN_URL, _LN_FILE)]

    async with httpx.AsyncClient(timeout=60) as client:
        for i, (url, path) in enumerate(files):
            try:
                async with client.stream("GET", url) as r:
                    total = int(r.headers.get("content-length", 0))
                    downloaded = 0
                    with open(path, "wb") as f:
                        async for chunk in r.aiter_bytes(8192):
                            f.write(chunk)
                            downloaded += len(chunk)
                            if progress_cb and total:
                                pct = int(((i * total + downloaded) / (len(files) * total)) * 100)
                                progress_cb(pct)
            except Exception as e:
                return False
    return True
```

### 2.5 New API endpoints

```python
# GET /api/vietphrase/status
@router.get("/api/vietphrase/status")
async def vietphrase_status():
    from local_engine.vietphrase import is_loaded
    from local_engine.vietphrase.loader import _VP_FILE
    return {
        "loaded": is_loaded(),
        "file_exists": _VP_FILE.exists(),
        "file_size_mb": round(_VP_FILE.stat().st_size / 1_048_576, 1) if _VP_FILE.exists() else 0,
    }

# POST /api/vietphrase/download
@router.post("/api/vietphrase/download")
async def vietphrase_download(background_tasks: BackgroundTasks):
    background_tasks.add_task(_run_vietphrase_download)
    return {"status": "started"}

async def _run_vietphrase_download():
    from local_engine.vietphrase.downloader import download_dicts
    from local_engine.vietphrase.loader import load

    async def progress(pct: int):
        await _ws_broadcast({"type": "vietphrase:download_progress", "pct": pct})

    success = await download_dicts(progress_cb=lambda p: asyncio.create_task(progress(p)))
    if success:
        load(force=True)
    await _ws_broadcast({"type": "vietphrase:download_done", "status": "success" if success else "failed"})
```

### 2.6 Startup auto-load

In `main.py`:
```python
@app.on_event("startup")
async def startup_load_vietphrase():
    from local_engine.vietphrase.loader import load, _VP_FILE
    if _VP_FILE.exists():
        load()
        logger.info(f"VietPhrase dictionary loaded ({len(get_dict())} entries)")
```

### 2.7 Acceptance — Batch A

```python
# New test: tests/test_vietphrase.py
from local_engine.vietphrase.lookup import translate, lookup_term

def test_single_term():
    # Load mock dict directly
    from local_engine.vietphrase import loader
    loader._dict = {"你好": "xin chào", "天": "trời", "气": "khí"}
    loader._loaded = True
    assert lookup_term("你好") == "xin chào"

def test_longest_match():
    from local_engine.vietphrase import loader
    loader._dict = {"天气": "thời tiết", "天": "trời", "气": "khí"}
    loader._loaded = True
    assert translate("天气") == "thời tiết"   # longest match wins

def test_unknown_passthrough():
    from local_engine.vietphrase import loader
    loader._dict = {}
    loader._loaded = True
    assert translate("ABC") == "A B C"   # unknown chars pass through
```

```bash
python -m pytest tests/test_vietphrase.py -v    # all pass
python -m pytest tests/ -q                       # 117+ pass
```

---

## 3. Batch B — Pipeline integration + Instant Translate hookup

### 3.1 Instant Translate hookup ([16-PLAN])

In `api/router.py` `_instant_translate_dispatch`:
```python
# Already specified in [16-PLAN] §2.2 — VietPhrase branch runs first for ZH→VI
from local_engine.vietphrase import translate as vp_translate, is_loaded
if is_loaded():
    result = vp_translate(text)
    if result:
        return result, "vietphrase"
```

No additional work needed beyond what [16-PLAN] specifies.

### 3.2 Main pipeline — Hán-Việt injection

When translating a Chinese source chunk, inject VietPhrase matches as a terminology hint in the Translator context:

In `translator/context_builder.py`, add a new context section:

```python
def build_hanviet_hints(source_text: str, max_terms: int = 20) -> str:
    """
    Scan source_text for known VietPhrase terms, return a formatted hint block.
    Only injects terms with 2+ characters (avoids noise from single-char entries).
    """
    from local_engine.vietphrase.lookup import lookup_term
    from local_engine.vietphrase.loader import is_loaded, get_dict
    if not is_loaded():
        return ""

    d = get_dict()
    found: dict[str, str] = {}
    n = len(source_text)

    for start in range(n):
        for length in range(min(8, n - start), 1, -1):
            segment = source_text[start:start + length]
            if segment in d and segment not in found:
                found[segment] = d[segment]
                if len(found) >= max_terms:
                    break
        if len(found) >= max_terms:
            break

    if not found:
        return ""

    lines = [f"- {zh}: {vi}" for zh, vi in list(found.items())[:max_terms]]
    return "Hán-Việt reference (Chinese terms detected in source):\n" + "\n".join(lines)
```

In `context_builder.py` `build_context()`, insert the hint block when `source_lang == "zh"`:

```python
if source_lang in ("zh", "zh-hans", "zh-hant"):
    hanviet = build_hanviet_hints(chunk_text)
    if hanviet:
        context_parts.append(hanviet)
```

### 3.3 Frontend: download prompt in Settings

In the Local Engine settings section (from [15-PLAN]):

```
VietPhrase Dictionary (ZH→VI)
─────────────────────────────
○ Not downloaded  (~32 MB)
[⬇ Download VietPhrase Dictionary]
```

After download:
```
✓ VietPhrase loaded  (878,800 entries)
[Remove]
```

WS events `vietphrase:download_progress` and `vietphrase:download_done` update the UI.

### 3.4 i18n keys

```json
"settings.vietphrase.title": "VietPhrase Dictionary (ZH→VI)"
"settings.vietphrase.notDownloaded": "Chưa tải (~32 MB)"
"settings.vietphrase.download": "Tải từ điển VietPhrase"
"settings.vietphrase.loaded": "✓ VietPhrase ({count} entries)"
"settings.vietphrase.downloading": "Đang tải..."
"settings.vietphrase.failed": "Tải thất bại. Thử lại."
```

### 3.5 Acceptance — Batch B

```bash
python -m pytest tests/ -q    # 117+ pass
npx tsc --noEmit               # clean

# Manual smoke:
# 1. POST /api/vietphrase/download → WS progress events → done
# 2. GET /api/vietphrase/status → {loaded: true, file_size_mb: 32}
# 3. POST /api/instant-translate {text: "今天天气好", source_lang: "zh"} → backend: "vietphrase"
# 4. Translate ZH source chunk in main pipeline → context includes Hán-Việt hint block
```

---

## 4. End-state file tree

```
New:
  backend/local_engine/vietphrase/__init__.py
  backend/local_engine/vietphrase/loader.py
  backend/local_engine/vietphrase/lookup.py
  backend/local_engine/vietphrase/downloader.py
  backend/data/vietphrase/                        ← downloaded at runtime (gitignored)
  backend/tests/test_vietphrase.py

Modified:
  backend/api/router.py             (status + download endpoints)
  backend/main.py                   (startup auto-load)
  backend/translator/context_builder.py   (Hán-Việt hint injection)
  frontend/src/App.tsx              (download UI in settings)
  5 locale files
```

---

## 5. Hard prohibitions

- **DO NOT** bundle `VietPhrase.txt` in the repo (32 MB, licensed separately — download at runtime).
- **DO NOT** add `backend/data/vietphrase/` to git — add to `.gitignore`.
- **DO NOT** load the dictionary synchronously at import time — lazy load on first use.
- **DO NOT** inject VietPhrase hints for non-Chinese source languages.
- **DO NOT** use VietPhrase as a translation engine for the main pipeline — only as a terminology hint. AI translator makes the final call.
- **DO NOT** require VietPhrase to be present — all features degrade gracefully if dict not downloaded.

---

## 6. Out of scope

- Full sentence translation via VietPhrase in the main pipeline (it's a dict, not a sentence translator).
- Custom user dictionary that merges with VietPhrase (separate plan).
- Cantonese / Classical Chinese support.
- Reverse lookup (VI→ZH).
- Updating VietPhrase dict automatically (user downloads manually when they want to refresh).
