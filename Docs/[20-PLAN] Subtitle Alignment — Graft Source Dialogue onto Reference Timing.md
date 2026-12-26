# [20-PLAN] Subtitle Alignment — Graft Source Dialogue onto Reference Timing

**Status**: Ready for implementation
**Scope**: Given two subtitle files — source (correct dialogue, wrong timing) and reference (correct timing, wrong/different dialogue) — produce a third subtitle file that grafts source dialogue onto reference timing. All three supported subtitle formats (SRT, ASS/SSA, VTT) in, same format out.
**Use case**: Retime a fan-translated sub using a timing-accurate auto-sub; recombine OCR-extracted dialogue with a synced karaoke file; align a novel-derived sub to the broadcast version.
**Target executor**: Main (Claude Sonnet).
**Phasing**: 3 batches. A: Backend alignment engine (sequential + merge/split). B: Frontend dialog UI + preview. C: AI alignment mode (optional, uses AI credits).
**Test gate**: `python -m pytest tests/ -q` (162+) + `npx tsc --noEmit` clean after each batch.
**Dependencies**: Reuses existing `parser/srt_parser.py`, `parser/ass_parser.py`, `parser/vtt_parser.py` and exporters. No new external packages required for Batch A/B.

---

## 0. Why (problem statement)

| Situation | Example |
|---|---|
| Fan translation sub with correct text, wrong timing | Translated from novel, timed by hand |
| Auto-generated sub with correct timing, broken text | Whisper/CCtuber output — timing ✓, OCR ✗ |
| Two versions of the same episode | TV-broadcast timing vs. BD release timing |
| Dub sub over sub timing | English dub lines, Japanese sub timing |

Current workflow: open both files in Aegisub, manually drag lines. Time-consuming and requires specialized software. This plan makes it a one-click operation inside NovelFlow.

---

## 1. Core concept

```
source.srt          reference.srt         output.srt
──────────────      ──────────────         ──────────────
1 [wrong time]      1 00:00:01 → 00:00:03  1 00:00:01 → 00:00:03
  "Xin chào"          "Hello"                "Xin chào"

2 [wrong time]  +   2 00:00:04 → 00:00:06  2 00:00:04 → 00:00:06
  "Tên tôi là"        "My name is"           "Tên tôi là"

3 [wrong time]      3 00:00:07 → 00:00:09  3 00:00:07 → 00:00:09
  "Mai"               "Mai"                  "Mai"
```

The reference file provides the **slot structure** (timing + count). Source provides the **text content**. When counts differ, the alignment engine distributes source lines across reference slots.

---

## 2. Alignment algorithm (Batch A)

### 2.1 Terminology

- `S` = source entries (list of `{start, end, text}`) — correct dialogue
- `R` = reference entries (list of `{start, end, text}`) — correct timing
- `M` = len(S), `N` = len(R)
- `A` = aligned output (list of `{index, start, end, text}`) — N entries

### 2.2 Sequential strategy (default, no AI)

```
Case M == N  → trivial 1:1
  A[i] = {timing: R[i], text: S[i].text}  for i in 0..N-1

Case M != N  → proportional distribution
  For each ref slot i (0-indexed):
    src_start = floor(i * M / N)
    src_end   = floor((i+1) * M / N)
    if src_end == src_start: src_end = src_start + 1   # never empty
    text = join_lines(S[src_start : min(src_end, M)])
    A[i] = {timing: R[i], text: text}
```

`join_lines`: join with `\n` when merging multiple source lines into one slot.

This is O(N) — no AI, no network, runs in < 1ms on a 1000-line file.

### 2.3 Warnings generated

The engine always returns a `warnings` list alongside the aligned entries:

| Condition | Warning |
|---|---|
| `abs(M - N) / max(M, N) > 0.1` | "Số dòng lệch >10% ({M} source / {N} ref) — kiểm tra kết quả" |
| Any merged text > 200 chars | "Slot #{i}: văn bản quá dài sau khi gộp — thử AI alignment" |
| Any aligned slot has empty text | "Slot #{i}: không có text source tương ứng" |
| Source line appears in 3+ slots | "Source dòng #{j} bị lặp lại nhiều slot — cân nhắc AI alignment" |
| `M / N > 2.0` or `N / M > 2.0` | "Tỉ lệ lệch >2x — Sequential có thể cho kết quả kém; dùng AI alignment" |

### 2.4 Format-aware parsing

Reuse existing parsers:

```python
def _parse_subtitle(path: Path) -> list[dict]:
    ext = path.suffix.lower()
    if ext == ".srt":
        from parser.srt_parser import SrtParser
        data = SrtParser().parse(path)
        return data["entries"]  # [{index, start, end, text}]
    elif ext in (".ass", ".ssa"):
        from parser.ass_parser import AssParser
        data = AssParser().parse(path)
        return data["entries"]
    elif ext == ".vtt":
        from parser.vtt_parser import VttParser
        data = VttParser().parse(path)
        return data["entries"]
    else:
        raise ValueError(f"Unsupported subtitle format: {ext}")
```

Output format = reference file's format (preserves ASS styles if ref is .ass).

### 2.5 New module: `backend/subtitle_aligner/aligner.py`

```python
from pathlib import Path


def align_sequential(
    source_entries: list[dict],
    ref_entries: list[dict],
) -> dict:
    """
    Returns:
        {
            "entries": [{index, start, end, text}, ...],   # N entries, ref timing + source text
            "warnings": [str, ...],
            "strategy": "sequential",
            "source_count": M,
            "ref_count": N,
            "count_matched": bool,
        }
    """
    S, R = source_entries, ref_entries
    M, N = len(S), len(R)
    warnings: list[str] = []
    aligned: list[dict] = []

    if M == 0 or N == 0:
        raise ValueError("Empty subtitle list")

    if abs(M - N) / max(M, N) > 0.1:
        warnings.append(
            f"Số dòng lệch {abs(M-N)} ({M} source / {N} ref) — kiểm tra kết quả"
        )
    if M / N > 2.0 or N / M > 2.0:
        warnings.append(
            f"Tỉ lệ lệch {max(M,N)/min(M,N):.1f}× — Sequential có thể cho kết quả kém; thử AI alignment"
        )

    source_usage: dict[int, int] = {}  # src_index → how many times used

    for i in range(N):
        if M == N:
            src_start, src_end = i, i + 1
        else:
            src_start = int(i * M / N)
            src_end = int((i + 1) * M / N)
            if src_end <= src_start:
                src_end = src_start + 1

        src_texts = []
        for j in range(src_start, min(src_end, M)):
            src_texts.append(S[j]["text"])
            source_usage[j] = source_usage.get(j, 0) + 1

        text = "\n".join(src_texts) if src_texts else ""
        if not text:
            warnings.append(f"Slot #{i+1}: không có text source tương ứng")
        elif len(text) > 200:
            warnings.append(f"Slot #{i+1}: text dài ({len(text)} ký tự) — thử AI alignment")

        aligned.append({
            "index": i + 1,
            "start": R[i]["start"],
            "end": R[i]["end"],
            "text": text,
        })

    for j, count in source_usage.items():
        if count >= 3:
            warnings.append(f"Source dòng #{j+1} xuất hiện trong {count} slot liên tiếp")

    return {
        "entries": aligned,
        "warnings": warnings,
        "strategy": "sequential",
        "source_count": M,
        "ref_count": N,
        "count_matched": M == N,
    }
```

### 2.6 New API endpoint: `POST /api/subtitle-align`

```python
# backend/api/subtitle_align.py

from fastapi import APIRouter, UploadFile, File, Form, HTTPException
from pathlib import Path
import tempfile, shutil

router = APIRouter(prefix="/api")


@router.post("/subtitle-align")
async def subtitle_align(
    source_file: UploadFile = File(...),
    ref_file:    UploadFile = File(...),
    strategy:    str        = Form(default="sequential"),   # "sequential" | "ai"
    project_id:  str        = Form(default=""),
):
    """
    Align source dialogue onto reference timing.
    Returns aligned entries + warnings.
    Accepts: SRT, ASS/SSA, VTT.
    """
    # Save uploads to temp files
    with tempfile.TemporaryDirectory() as tmp:
        src_path = Path(tmp) / source_file.filename
        ref_path = Path(tmp) / ref_file.filename
        src_path.write_bytes(await source_file.read())
        ref_path.write_bytes(await ref_file.read())

        from subtitle_aligner.aligner import align_sequential, _parse_subtitle
        source_entries = _parse_subtitle(src_path)
        ref_entries    = _parse_subtitle(ref_path)

        if strategy == "ai":
            from subtitle_aligner.ai_aligner import align_with_ai
            result = await align_with_ai(source_entries, ref_entries, project_id or None)
        else:
            result = align_sequential(source_entries, ref_entries)

        # Build output file content (same format as ref)
        from subtitle_aligner.aligner import _export_subtitle
        output_content = _export_subtitle(result["entries"], ref_path.suffix)
        result["output_content"] = output_content
        result["output_filename"] = _make_output_filename(
            source_file.filename, ref_file.filename
        )

    return result


def _make_output_filename(src_name: str, ref_name: str) -> str:
    from pathlib import PurePosixPath
    stem = PurePosixPath(src_name).stem
    ext  = PurePosixPath(ref_name).suffix
    return f"{stem}_aligned{ext}"
```

### 2.7 `_export_subtitle` helper

```python
def _export_subtitle(entries: list[dict], ext: str) -> str:
    """Serialize aligned entries back to subtitle text in the ref's format."""
    ext = ext.lower()
    if ext == ".srt":
        blocks = []
        for e in entries:
            start = e["start"].replace(".", ",")
            end   = e["end"].replace(".", ",")
            blocks.append(f"{e['index']}\n{start} --> {end}\n{e['text']}")
        return "\n\n".join(blocks) + "\n"

    elif ext in (".ass", ".ssa"):
        # Minimal: output as plain ASS Dialogue lines (no style header)
        # Caller is responsible for preserving full ASS header from ref
        lines = []
        for e in entries:
            lines.append(
                f"Dialogue: 0,{e['start']},{e['end']},Default,,0,0,0,,{e['text']}"
            )
        return "\n".join(lines)

    elif ext == ".vtt":
        blocks = ["WEBVTT", ""]
        for e in entries:
            blocks.append(f"{e['index']}")
            blocks.append(f"{e['start']} --> {e['end']}")
            blocks.append(e["text"])
            blocks.append("")
        return "\n".join(blocks)

    raise ValueError(f"Unknown format: {ext}")
```

> **Note**: For ASS output, the full file header (styles, script info) is copied from the reference file unchanged — only the Dialogue section is replaced. `_export_subtitle` returns the replacement Dialogue block; the endpoint patches it into the ref file's header. This preserves fonts, styles, and resolution metadata.

### 2.8 Acceptance — Batch A

```bash
python -m pytest tests/test_subtitle_align.py -v    # new tests
python -m pytest tests/ -q                           # 162+ pass

# Manual:
curl -X POST http://localhost:8000/api/subtitle-align \
  -F "source_file=@my_translated.srt" \
  -F "ref_file=@timing_correct.srt" \
  -F "strategy=sequential"
# → {entries: [...], warnings: [], strategy: "sequential", output_filename: "my_translated_aligned.srt"}
```

---

## 3. Batch B — Frontend dialog UI + preview

### 3.1 Dialog layout

```
┌────────────────────────────────────────────────────┐
│  🔤 Căn chỉnh phụ đề                         [×]  │
│                                                    │
│  ┌─────────────────────┐  ┌──────────────────────┐ │
│  │  📄 Sub nguồn        │  │  📄 Sub tham chiếu   │ │
│  │  (thoại đúng,        │  │  (timing đúng,       │ │
│  │   timing sai)        │  │   thoại sai/khác)    │ │
│  │                      │  │                      │ │
│  │  [Chọn file / kéo]  │  │  [Chọn file / kéo]  │ │
│  │  my_trans.srt ✓     │  │  broadcast.srt ✓     │ │
│  │  847 dòng           │  │  923 dòng            │ │
│  └─────────────────────┘  └──────────────────────┘ │
│                                                    │
│  Chiến lược:  ● Sequential  ○ AI (tốn credit)      │
│                                                    │
│  ⚠ Số dòng lệch 76 dòng (8%) — kiểm tra kết quả   │
│                                                    │
│  ─────────────────────────────────────────────── │
│  Preview (20 dòng đầu):                           │
│  #   Timing (ref)              Thoại (source)     │
│  1   00:00:01 → 00:00:03       Xin chào...        │
│  2   00:00:04 → 00:00:06       Tên tôi là...      │
│  3   00:00:07 → 00:00:09       Mai                │
│  ...                                              │
│                                                   │
│              [Hủy]   [Căn chỉnh & Tải xuống]      │
└────────────────────────────────────────────────────┘
```

### 3.2 UX behavior

- Both file zones support **drag-and-drop** and click-to-browse.
- Accepts `.srt`, `.ass`, `.ssa`, `.vtt` only — other formats show an error immediately.
- After both files are selected → **auto-align** runs immediately with sequential strategy and shows preview.
- Preview shows first 20 aligned entries in a table.
- Warnings appear as amber chips above preview.
- Switching strategy → re-runs alignment, updates preview.
- "Căn chỉnh & Tải xuống" → downloads the `output_filename` directly (no server-side save needed).

### 3.3 New component: `frontend/src/components/SubtitleAlignDialog.tsx`

Key state:
```ts
const [sourceFile, setSourceFile] = useState<File | null>(null)
const [refFile, setRefFile] = useState<File | null>(null)
const [strategy, setStrategy] = useState<'sequential' | 'ai'>('sequential')
const [result, setResult] = useState<AlignResult | null>(null)
const [loading, setLoading] = useState(false)
const [error, setError] = useState<string | null>(null)
```

Types:
```ts
interface AlignEntry {
  index: number
  start: string
  end: string
  text: string
}
interface AlignResult {
  entries: AlignEntry[]
  warnings: string[]
  strategy: string
  source_count: number
  ref_count: number
  count_matched: boolean
  output_content: string
  output_filename: string
}
```

Download on confirm:
```ts
const handleDownload = () => {
  if (!result) return
  const blob = new Blob([result.output_content], { type: 'text/plain;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = result.output_filename
  a.click()
  URL.revokeObjectURL(url)
}
```

### 3.4 Toolbar trigger

In `App.tsx` toolbar, add an icon button:
```tsx
<button onClick={() => setShowSubtitleAlign(true)} title={t('subtitleAlign.title', 'Căn chỉnh phụ đề')}>
  <Icons.AlignLeft size={16} />
</button>
```

Or accessible from the Import/Export dialog as an additional tab.

### 3.5 api.ts addition

```ts
export async function subtitleAlign(params: {
  sourceFile: File
  refFile: File
  strategy?: 'sequential' | 'ai'
  project_id?: string
}): Promise<AlignResult> {
  const form = new FormData()
  form.append('source_file', params.sourceFile)
  form.append('ref_file', params.refFile)
  form.append('strategy', params.strategy ?? 'sequential')
  if (params.project_id) form.append('project_id', params.project_id)
  const res = await fetch(`${API_BASE}/api/subtitle-align`, { method: 'POST', body: form })
  if (!res.ok) throw new Error(await res.text())
  return res.json()
}
```

### 3.6 i18n keys

```json
"subtitleAlign.title": "Căn chỉnh phụ đề"
"subtitleAlign.sourceLabel": "Sub nguồn (thoại đúng, timing sai)"
"subtitleAlign.refLabel": "Sub tham chiếu (timing đúng)"
"subtitleAlign.dropHere": "Kéo file vào đây hoặc nhấn để chọn"
"subtitleAlign.strategy": "Chiến lược"
"subtitleAlign.sequential": "Sequential"
"subtitleAlign.ai": "AI (tốn credit)"
"subtitleAlign.preview": "Xem trước"
"subtitleAlign.confirm": "Căn chỉnh & Tải xuống"
"subtitleAlign.lineCount": "{n} dòng"
"subtitleAlign.processing": "Đang căn chỉnh..."
"subtitleAlign.colIndex": "#"
"subtitleAlign.colTiming": "Timing (ref)"
"subtitleAlign.colText": "Thoại (source)"
```

### 3.7 Acceptance — Batch B

```bash
npx tsc --noEmit    # clean
# Manual smoke:
# 1. Open dialog → two empty drop zones
# 2. Drop source.srt → "847 dòng" shows
# 3. Drop ref.srt → auto-aligns, preview table appears
# 4. Warnings shown if count mismatch
# 5. Click "Căn chỉnh & Tải xuống" → browser downloads output.srt
# 6. Open output.srt in VLC → timing matches ref, dialogue matches source
```

---

## 4. Batch C — AI alignment mode

### 4.1 When to use

Sequential alignment is 1:1 proportional. It fails when:
- The two files have completely different episode structure (multiple episodes merged, OP/ED removed)
- Source lines are reordered relative to reference
- Source has large empty sections (chapter headers, translator notes)

AI alignment reads both lists semantically and produces an explicit mapping.

### 4.2 Prompt design

```python
_AI_ALIGN_PROMPT = """\
You are a subtitle alignment expert. Given two subtitle line lists, map each reference slot to the source lines that contain the corresponding dialogue.

Reference slots (correct timing, {N} entries):
{ref_block}

Source lines (correct dialogue, {M} entries):
{source_block}

Output a JSON object: {{ "mapping": [{{ "ref_index": 0, "source_indices": [0] }}, ...] }}
- ref_index is 0-based
- source_indices is a list of 0-based source line indices to merge for this slot
- Every ref_index 0..{N_minus_1} must appear exactly once
- source_indices may be empty [] if no source line corresponds (will produce empty slot)
- source_indices may contain multiple indices if merging is needed
"""
```

### 4.3 `backend/subtitle_aligner/ai_aligner.py`

```python
import json
from director.ai_provider import create_provider
from orchestration.global_config import load_global_config


async def align_with_ai(
    source_entries: list[dict],
    ref_entries: list[dict],
    project_id: str | None = None,
) -> dict:
    M, N = len(source_entries), len(ref_entries)

    # Format compact line blocks for the prompt (index + text only, no timing noise)
    def fmt(entries, label=""):
        return "\n".join(f"[{i}] {e['text'][:80]}" for i, e in enumerate(entries))

    prompt = _AI_ALIGN_PROMPT.format(
        N=N, M=M, N_minus_1=N - 1,
        ref_block=fmt(ref_entries),
        source_block=fmt(source_entries),
    )

    cfg = load_global_config()
    provider = create_provider(cfg)
    raw = await provider.generate(system_prompt="", user_prompt=prompt, max_tokens=N * 20)

    # Parse JSON response
    mapping_data = json.loads(raw)
    mapping: list[dict] = mapping_data["mapping"]   # [{ref_index, source_indices}]

    # Build aligned entries
    aligned = []
    warnings = []
    for item in sorted(mapping, key=lambda x: x["ref_index"]):
        i = item["ref_index"]
        src_idxs = item.get("source_indices", [])
        text = "\n".join(source_entries[j]["text"] for j in src_idxs if j < M)
        if not text:
            warnings.append(f"Slot #{i+1}: AI không tìm được source tương ứng (empty)")
        aligned.append({
            "index": i + 1,
            "start": ref_entries[i]["start"],
            "end": ref_entries[i]["end"],
            "text": text,
        })

    return {
        "entries": aligned,
        "warnings": warnings,
        "strategy": "ai",
        "source_count": M,
        "ref_count": N,
        "count_matched": M == N,
    }
```

### 4.4 Token cost guard

AI alignment on a 1000-line file ≈ 40k–80k input tokens (both sub lists). Show a warning in the UI before sending:
```
⚠ AI alignment sẽ tốn khoảng ~{estimated_tokens} token (~${estimated_cost}).
   Tiếp tục?  [Hủy]  [Căn chỉnh với AI]
```

Estimate: `(M + N) * 25` tokens (rough upper bound per line).

### 4.5 Chunked AI alignment for large files (>500 lines)

Split into overlapping windows of 100 ref slots each, run AI per window, merge results. Prevents context overflow and reduces per-call cost.

### 4.6 Acceptance — Batch C

```bash
python -m pytest tests/test_subtitle_align.py::TestAiAligner -v
# Manual:
# 1. Upload source.srt (847 lines) + ref.srt (923 lines)
# 2. Switch to AI strategy → token cost estimate appears
# 3. Confirm → streaming progress bar → result
# 4. Compare AI vs Sequential result in preview — AI should align semantically better
```

---

## 5. End-state file tree

```
New:
  backend/subtitle_aligner/__init__.py
  backend/subtitle_aligner/aligner.py          ← sequential engine + parse/export helpers
  backend/subtitle_aligner/ai_aligner.py       ← AI mapping strategy (Batch C)
  backend/api/subtitle_align.py                ← POST /api/subtitle-align
  backend/tests/test_subtitle_align.py         ← unit tests for aligner
  frontend/src/components/SubtitleAlignDialog.tsx

Modified:
  backend/api/router.py                        ← include subtitle_align router
  frontend/src/App.tsx                         ← toolbar button + dialog state
  frontend/src/services/api.ts                 ← subtitleAlign()
  5 locale files
```

---

## 6. Test coverage plan

```python
# tests/test_subtitle_align.py

class TestSequentialAligner:
    def test_equal_count_1to1(self): ...           # M==N → perfect 1:1
    def test_more_source_merges(self): ...          # M>N → source lines merged
    def test_fewer_source_spreads(self): ...        # M<N → source lines repeated
    def test_large_mismatch_warning(self): ...      # M/N > 2 → warning generated
    def test_empty_source_raises(self): ...         # ValueError on empty input
    def test_long_merged_text_warns(self): ...      # >200 chars → warning

class TestParseExport:
    def test_srt_roundtrip(self): ...               # parse → align → export → re-parse
    def test_vtt_roundtrip(self): ...
    def test_ass_roundtrip(self): ...
    def test_unsupported_format_raises(self): ...
```

---

## 7. Hard prohibitions

- **DO NOT** require a project to use subtitle alignment — it is a standalone utility.
- **DO NOT** auto-save aligned output to project files — always download-only.
- **DO NOT** modify the source or reference files — read-only inputs.
- **DO NOT** show the AI alignment option without the token cost warning.
- **DO NOT** attempt AI alignment on files > 2000 lines without chunking (Batch C §4.5).
- **DO NOT** silently drop source lines — every source line must appear in at least one output slot (except AI mode where AI may explicitly leave slots empty with a warning).
- **DO NOT** use the full Director/translation pipeline — this is a pure file transformation.

---

## 8. Out of scope

- Subtitle editor / visual timeline (Aegisub-like).
- Automatic source language detection per-line.
- Merging more than 2 subtitle files.
- Time-shift / offset correction (separate feature).
- Bilingual output (source + reference side by side).
- Cloud storage of aligned results.
- Subtitle format conversion unrelated to alignment.
