# [PLAN] Multi-Format Import/Export — Books · Subs · Game · Docs

**Status**: Ready for phased implementation
**Scope**: Add 7 new formats (CSV, JSON, PO, HTML, RTF, XLSX, ODS) for both import and export; regroup the existing + new formats into 4 use-case groups (Sách / Phụ đề / Game / Tài liệu) in a dedicated popup.
**Target executor**: DeepSeek. Reviewer: Main.
**Phasing**: 3 batches, each self-contained, each independently verifiable. Run sequentially: A → B → C.
---

## 0. Why groups (not a flat list)

Current export menu is a flat dropdown of 7 entries; add 7 entries and the list collapses into noise. The user-requested popup groups by **use case** rather than by extension family, so a screenshot to a writer ("Sách"), a subtitler ("Phụ đề"), a loc-dev ("Game"), or a docs author ("Tài liệu") is immediately actionable.

| Group | Tags | Import formats | Export formats |
|---|---|---|---|
| 📚 Sách | novels, light novels | epub, docx, pdf | epub, docx |
| 🎬 Phụ đề | subtitles | srt, ass, ssa, vtt | srt, ass, vtt |
| 🎮 Game | loc strings, grids | csv, json, po, xlsx, ods | csv, json, po, xlsx, ods |
| 📄 Tài liệu | docs, scripts | txt, md, html, htm, rtf | txt, md, html, rtf, pdf |

Note: pdf stays import-only (export pdf currently shunts to TxtExporter — leave that alias alone for backward compatibility; it remains visible only in "Tài liệu" export list of the UI).

**Spreadsheets (XLSX, ODS) live in the Game group, not the Docs group.** A spreadsheet cell is the smallest translateable unit, the same data-model role as a CSV row or a JSON key — a 1:1 key↔string pair. Translation memory, glossary masking, and the `key` field all reuse the same path as CSV/JSON. Docs, by contrast, is prose-oriented (paragraphs that flow); spreadsheet "tables" placed under Docs would invite the misconception that the pipeline styles native spreadsheet layouts (merge cells, formulas, styling) — it does not.
---

## 1. Cross-cutting conventions (apply to all 3 batches)

### 1.1 Exporter interface — unchanged signature

Every exporter implements:

```python
class XxxExporter:
    def export(
        self,
        chunks: list[dict],
        output_path: str | Path,
        *,
        mode: str = "translation_only",   # "translation_only" | "bilingual"
        title: str = "Translation",
        language: str = "vi",
        **_ignored,                        # tolerate kwargs added later by router
    ) -> Path: ...
```

- `**_ignored` lets the router pass `title` / `language` indiscriminately without each exporter having to know every kwarg.
- Return the resolved output `Path`.
- Create parent dirs: `output_path.parent.mkdir(parents=True, exist_ok=True)`.
- UTF-8 everywhere.
- Use `item.get("text", "")` for source, `item.get("translation", "")` for target; respect `chunk.get("translated", False)` the same way `TxtExporter` does (fall back to source text when not yet translated, so partial exports work).

### 1.2 Parser interface — unchanged signature

Every parser implements:

```python
class XxxParser:
    def parse(self, file_path: str | Path) -> dict:
        """Returns dict with keys:
            "content_type": "novel" | "subtitle" | "game" | "docs"
            "items": list[dict]  # each {"i": int, "text": str, ...}
            "chapters": list[dict] (optional, for novel markup)
        """
```

- Items MUST carry `i` (monotonic index) and `text`. No `translation` on input — source-only.
- `ChunkBuilder` already consumes `items`. New parsers feed it the same way the existing ones do (see `txt_parser.py` for the simplest template).
- For game formats, preserve an optional `key` field on each item (string). The exporter can read it back. Not required for subtitle/novel parsers.

### 1.3 Registry additions — single source of truth

| Where | What | How |
|---|---|---|
| `backend/export/__init__.py` | New exporters in `__all__` + imports | Add 7 imports (csv, json, po, html, rtf, xlsx, ods) |
| `backend/api/router.py::EXPORTERS` | `"csv": "CsvExporter"` etc. | Add 7 entries |
| `backend/api/router.py::export_translation` | `exporter_classes` dict | Add 7 lazy-imported classes. **Do NOT** add `title`/`language` kwarg branching for the new formats — the `**_ignored` swallow means you don't need to special-case them. Keep the existing `data.format in ("epub","docx","md")` branching as is. |
| `backend/orchestration/import_service.py::PARSERS` | `".csv": (CsvParser(), "game")`, etc. | Add 8 entries (csv, json, po, html, htm, rtf, xlsx, ods). content_type values: `"game"` (csv/json/po/xlsx/ods), `"docs"` (html/htm/rtf). |
| `backend/parser/__init__.py` | New parsers in `__all__` + imports | Add 7 imports (csv, json, po, html, rtf, xlsx, ods) |

### 1.4 File layout for new modules

- `backend/export/{csv,json,po,html,rtf,xlsx,ods}_exporter.py` — one class each, named `CsvExporter`, `JsonExporter`, `PoExporter`, `HtmlExporter`, `RtfExporter`, `XlsxExporter`, `OdsExporter`.
- `backend/parser/{csv,json,po,html,rtf,xlsx,ods}_parser.py` — one class each, mirror naming.

### 1.5 Cache-fingerprint caveat for parsers (DO NOT regress)

`TranslationCache.get(chunk_text, dictionary_version, wiki_version, style_version, prompt_fingerprint)` keys on the **chunk text**. New parsers feed the same `ChunkBuilder`, so chunk text is derived from items the same way. Do NOT special-case parsing to fingerprint differently.

### 1.6 New Python dependencies (only XLSX + ODS)

Two new pip packages are REQUIRED. They are pure-Python, widely used, and small:

- `openpyxl` (~0.5 MB installed) — read+write OOXML `.xlsx`. Used by `XlsxExporter` and `XlsxParser`.
- `odfpy` (~1.0 MB installed) — read+write OpenDocument `.ods`. Used by `OdsExporter` and `OdsParser`.

**These are the ONLY exceptions to the project's "no new deps" rule in this plan.** All other new formats (CSV, JSON, PO, HTML, RTF) remain pure stdlib. Add both lines to `backend/requirements.txt` pinning the latest stable versions (verify with `pip index versions openpyxl odfpy` at implementation time):
```
openpyxl==3.1.5
odfpy==1.4.2
```
(Versions illustrative — pin whatever `pip install` resolves at coding time.)

RTF, CSV, JSON, PO, HTML stay stdlib (`re`, `csv`, `json`, `html.parser`, `html.escape`) — NO new dep for those five.

---

## 2. Batch A — 7 new exporters + router registry + tests (and deps add)

### 2.1 CsvExporter (`backend/export/csv_exporter.py`)

- Use stdlib `csv` module with `csv.writer` and `newline=""` on file open.
- Header row (always):
  - `translation_only`: `key, target`
  - `bilingual`: `key, source, target`
- `key` per item: `f"{chunk.get('id', chunk.get('context',{}).get('chapter','chunk'))}.{item['i']}"`. If item carries `key`, prefer it.
- One row per item. Quote-char per `csv.QUOTE_MINIMAL`. UTF-8 with BOM on Windows-safe is acceptable but `utf-8-sig` is preferred so Excel opens Vietnamese correctly.

### 2.2 JsonExporter (`backend/export/json_exporter.py`)

- Pretty-printed, `ensure_ascii=False`, `indent=2`.
- Shape (translation_only):
  ```json
  [
    { "key": "A.0", "target": "..." },
    ...
  ]
  ```
- Shape (bilingual):
  ```json
  [
    { "key": "A.0", "source": "...", "target": "..." },
    ...
  ]
  ```
- One flat array — easy to load back inCsvParser.

### 2.3 PoExporter (`backend/export/po_exporter.py`)

- gettext PO format, hand-rolled (no `polib` dependency).
- Per item: block
  ```
  msgctxt "A.0"
  msgid "source text"
  msgstr "target text"

  ```
- Header: minimal
  ```
  msgid ""
  msgstr ""
  "Content-Type: text/plain; charset=UTF-8\n"
  "Language: vi\n"
  ```
  (with a trailing blank line, then the entry blocks).
- bilingual mode: same as translation_only (PO is inherently bilingual — the `msgid` IS the source).
- Escape `"` → `\"`, `\n` → `\\n\n"` continuation, `\t` → `\\t`. Provide a small `_po_escape(s: str) -> str` helper.
- Wrap msgid/msgstr lines at 78 cols per gettext convention using soft wrapping (`"\n"` continuation). Optional but recommended.

### 2.4 HtmlExporter (`backend/export/html_exporter.py`)

- Use stdlib `html.escape` for both source and target text.
- Skeleton:
  ```html
  <!DOCTYPE html>
  <html lang="{language}">
  <head><meta charset="utf-8"><title>{title}</title></head>
  <body>
    <h1>{title}</h1>
    <!-- per chapter: -->
    <h2>{chapter}</h2>
    <!-- per item, translation_only: -->
    <p>{target}</p>
    <!-- per item, bilingual: -->
    <div class="i"><p class="src">{source}</p><p class="trn">{target}</p></div>
  </body>
  </html>
  ```
- No external CSS, no scripts. Title + language come from kwargs.

### 2.5 RtfExporter (`backend/export/rtf_exporter.py`)

- Hand-rolled minimal RTF (stdlib only, no `striprtf`).
- Escape: `\` → `\\`, `{` → `\{`, `}` → `\}`, `\n` → `\line\n`.
- For Vietnamese: declare `{\urtf1\ansi` and emit UTF-8 code points via `\uN?` for non-ASCII chars (N = signed codepoint, fallback char after `?`). Helper `_rtf_escape_unicode(s)`.
- Document wrap:
  ```
  {\urtf1\ansi\ansicpg65001\deff0
  {\fonttbl{\f0 Segoe UI;}}
  \f0\fs24
  {title as fs48 bold paragraph}
  {per chapter: \par\fs40 chapter\par}
  {per item, translation_only: \par target \par}
  {per item, bilingual: \par\b source\b0 \par target \par}
  }
  ```
- Return the `Path`. Verify the file opens in WordPad/Word (manual at QA time; do not add to the automated test beyond a header sanity check).

### 2.6 XlsxExporter (`backend/export/xlsx_exporter.py`)

- Use `openpyxl.Workbook` (dep `openpyxl`, see §1.6).
- Two sheets on `bilingual`, one sheet on `translation_only`:
  - `translation_only`: sheet "Target" — columns `key`, `target`, one header row then one row per item.
  - `bilingual`: sheet "Source" (`key`, `source`) and sheet "Target" (`key`, `target`), row-aligned by `i`/`key`. Sheets share the same row count.
- `key` per item: item `key` if present, else `f"{chunk.get('id','chunk')}.{item['i']}"`.
- Cells are plain strings; no formulas, no styling, no merged cells. Sheet tab colors default.
- Save with `wb.save(output_path)`. UTF-8 covered by openpyxl.
- Chunk grouping: append a blank separator row between chunks ONLY within the Source sheet; the Target sheet stays purely key/target row-for-row so it is machine-readable. (The exporter does NOT depend on this separator for round-trip.)

### 2.7 OdsExporter (`backend/export/ods_exporter.py`)

- Use `odf.opendocument.OpenDocumentSpreadsheet` + `odf.table.Table` / `TableRow` / `TableCell` (dep `odfpy`, see §1.6).
- Mirror the XlsxExporter layout: two sheets (Source, Target) for `bilingual`, one sheet (Target) for `translation_only`. Header row `key`, `target` (and `source` where applicable). One row per item.
- Strings via `odf.text.P(text=...)` inside TableCell, `valuetype="string"`.
- Save via `doc.save(output_path)`. UTF-8 inherent in ODF.
- No styles, no formulas, no merged cells.

### 2.8 Router integration (`backend/api/router.py`)

Extend both `EXPORTERS` and the local `exporter_classes` dict in `export_translation`. Add 7 lazy imports. Add 7 format keys. **No** new kwarg branching — `**_ignored` swallows everything the router already passes.

### 2.9 Export `__init__.py` registry

Add the 7 imports and `__all__` entries, matching the section's existing style.

### 2.10 Acceptance — Batch A

All assertions offline, fast, no LLM, no network.

New `tests/test_export_formats.py`:
- One parameterized test (or seven individual tests) per new exporter:
  - Feed a small in-memory chunk list (2 chunks, 3 items each, one translated, one not).
  - Call `exporter.export(chunks, tmp_path/"out.fmt", mode="translation_only")` and `mode="bilingual"`.
  - Assert the file exists, decodes as UTF-8, contains expected substrings (the locked term, the chapter heading, header token if any e.g. `msgstr`, `<html`, `{\urtf`, `"key"`, and for XLSX/ODS assert programmatically — see below).
  - Assert row/block count matches the input item count (per the B1 regression class — never silently drop items).
- For XLSX: reopen with `openpyxl.load_workbook`, count rows in "Target" sheet (header + items), assert equals 1 + N items.
- For ODS: reopen with `odf.opendocument.load` + iterate `doc.spreadsheet.tables[0]`, count non-header rows; assert equals N items.
- Router integration test: import `EXPORTERS` and assert it has all 15 keys (7 existing + 7 new + "pdf" alias). Do NOT start the FastAPI app in unit tests (per project convention; the api has no test infra here).

Verify:
```
cd backend
python -c "import ast; [ast.parse(open(f,encoding='utf-8').read()) for f in ['export/csv_exporter.py','export/json_exporter.py','export/po_exporter.py','export/html_exporter.py','export/rtf_exporter.py','export/xlsx_exporter.py','export/ods_exporter.py','api/router.py','export/__init__.py']]; print('syntax OK')"
python -m pytest tests/ -q
```
Expected: previous 74 + new tests pass, < 4s, offline.

---

## 3. Batch B — 7 new parsers + import_service registry + tests

### 3.1 CsvParser (`backend/parser/csv_parser.py`)

- Use stdlib `csv` module. Stream via `csv.DictReader`.
- Accept either of two header schemas (autodetect by set intersection of lowercase fieldnames):
  - `[key, source, target]` (full bilingual) — `text = source`.
  - `[key, source]` (mono source-only) — `text = source`.
  - `[source]` only — `text = source`, no key.
- Each row → one item `{"i": idx, "text": source, "key": key_or_None}`.
- `content_type = "game"`.

### 3.2 JsonParser (`backend/parser/json_parser.py`)

- Accept two top-level shapes:
  - Array of objects: `[{"key":..., "source":...}]` (canonical).
  - Dict keyed by string: `{"keyA": "source A", "keyB": ...}` — flatten to items with `key=keyA, text=value` (stringified).
- Walk any nested dicts/arrays only 1 level deep (do NOT recurse indefinitely — bound scope). If a value is an array, treat each string element as a separate item with `key = parent_key + "." + index`.
- Each item → `{"i": idx, "text": str(value), "key": key}`.
- `content_type = "game"`.

### 3.3 PoParser (`backend/parser/po_parser.py`)

- Hand-rolled PO reader: scan the file, group by blank-line-separated entries.
- Per entry extract `msgctxt` (optional -> `key`), `msgid` (-> `text`), `msgstr` (-> ignored on import; we only take the source).
- Handle multiline continuation (`"..."\n"..."`). Handle escapes (`\"`, `\n`, `\t`).
- Skip the empty header entry (msgid == "").
- `content_type = "game"`.

### 3.4 HtmlParser (`backend/parser/html_parser.py`)

- Use `html.parser.HTMLParser` (stdlib) — subclass it.
- Accumulate text from `<p>`, `<h1>`–`<h6>`, `<li>`, `<dt>` and `<dd>` tags. Other tags skipped.
- Each block of contiguous text in one of these containers → one item `{"i": idx, "text": stripped}`.
- `<title>` content → metadata (returned as `chapters[0]["title"]` if non-empty).
- `content_type = "docs"`.

### 3.5 RtfParser (`backend/parser/rtf_parser.py`)

- Minimal RTF stripper using stdlib `re`.
- Drop RTF control words (`\word`, `\*\xxx`, `\par`, `\line`), groups we don't care about, font tables, color tables.
- `\par` and `\line` → newline (item separator).
- Result text → split by `\n` (filter empties) → items.
- `content_type = "docs"`.
- Acceptable to be best-effort; do not crash on malformed input — return what was extracted.

### 3.6 XlsxParser (`backend/parser/xlsx_parser.py`)

- Use `openpyxl.load_workbook(file_path, read_only=True, data_only=True)`.
- Open the FIRST sheet carrying a `key` column in row 1; if no `key` header is found on any sheet, fall back to the first sheet of the workbook.
- Expected header schema (case-insensitive): `key`, `source` (`target` is ignored on import). Reuse the CsvParser autodetect tolerance — `[source]` alone is acceptable.
- Iterate rows after the header. Non-empty `source` cell → one item `{"i": idx, "text": str(source), "key": str(key)}`. Skip rows with empty `source`. Numeric cells cast to `str`. Non-string cells (formulas, errors) → `text = ""` and skipped.
- Multi-sheet workbooks: only the FIRST non-empty sheet is imported in scope. (Multi-sheet import is out of scope — see §7.)
- `content_type = "game"`.

### 3.7 OdsParser (`backend/parser/ods_parser.py`)

- Use `odf.opendocument.load(file_path)` + iterate `doc.spreadsheet.tables[0]`.
- Same header schema and tolerance as XlsxParser (`key`, `source` columns; accept `source` only).
- Iterate `<table:table-row>` after the header row. Extract `<text:p>` text from the relevant `<table:table-cell>` columns (skip header row).
- One row → one item `{"i": idx, "text": str(value), "key": str(key)}`. Skip blank rows.
- Multi-sheet: only the first table is imported in scope (per §7).
- `content_type = "game"`.

### 3.8 `import_service.py::PARSERS` additions

```python
PARSERS = {
    ...existing...
    ".csv": (CsvParser(), "game"),
    ".json": (JsonParser(), "game"),
    ".po": (PoParser(), "game"),
    ".html": (HtmlParser(), "docs"),
    ".htm": (HtmlParser(), "docs"),
    ".rtf": (RtfParser(), "docs"),
    ".xlsx": (XlsxParser(), "game"),
    ".ods": (OdsParser(), "game"),
}
```
The `content_type` arg in the tuple overrides what the parser returns, per the existing convention (`PARSERS` value tuple is `(parser, subtitle_flag)` — today it stores the content type string, used by `ChunkBuilder`). Keep that semantics — extend it; do NOT change the existing parser APIs.

### 3.9 `parser/__init__.py` registry

Add the 7 imports and `__all__` entries, matching the style already there.

### 3.10 Acceptance — Batch B
New `tests/test_import_formats.py`:
- Parameterized per parser: write a small real source file under `tmp_path`, call `parser.parse(file_path)`, assert `content_type`, `len(items)` matches expectation, and at least one `item["text"]` substring round-trips (e.g. for PO, a known msgid reappears as `item["text"]`).
- For HtmlParser: write a tiny HTML doc with 3 paragraphs → 3 items.
- For PoParser: write a 2-entry PO file → 2 items, one of them with `key` set from `msgctxt`.
- For RTF: write a minimal RTF with 2 paragraphs → 2 items.
- For XlsxParser and OdsParser: write a 3-row workbook/spreadsheet (header + 2 data rows) → 2 items; assert `key` and `text` round-trip.
- All assertions offline, no fixtures beyond `tmp_path`.
- Cross-check: `ImportService().import_file(tmp_file, tmp_project_root)` returns a dict with `chunks.total_chunks >= 1` for one representative format (e.g. CSV).
- Import registry test: `ImportService.PARSERS` has all 16 keys (8 existing + 8 new incl. `.htm`).

Verify:
```
cd backend
python -c "import ast; [ast.parse(open(f,encoding='utf-8').read()) for f in ['parser/csv_parser.py','parser/json_parser.py','parser/po_parser.py','parser/html_parser.py','parser/rtf_parser.py','parser/xlsx_parser.py','parser/ods_parser.py','orchestration/import_service.py']]; print('syntax OK')"
python -m pytest tests/ -q
```
Expected: previous tests + new tests pass, < 4s, offline.


---

## 4. Batch C — frontend grouped popup

### 4.1 Group registry — single source on the frontend

Create `frontend/src/components/ImportExportDialog.tsx` as the new modal hosting BOTH directions (import picker trigger + export chooser). It owns the 4-group taxonomy:

```ts
type Group = 'books' | 'subs' | 'game' | 'docs'

interface FormatMeta {
  fmt: string          // extension key used by backend ('epub', 'csv', ...)
  ext: string          // file extension with dot ('.epub', '.csv', ...)
  label: string        // i18n key or fallback label
  icon?: string        // optional icon key (use existing Icons)
}

interface GroupMeta {
  id: Group
  label: string        // i18n key, fallback 'Sách'/'Phụ đề'/'Game'/'Tài liệu'
  icon: string          // reuse existing Icons component
  formats: FormatMeta[] // ordered list shown in the group
  importExts: string[]  // accepted extensions for the import picker in this group
}
```

Suggested order and contents (this is canonical — Batch A/B MUST use the matching extensions in the registries):

```ts
const GROUPS: GroupMeta[] = [
  {
    id: 'books', label: 'Sách', icon: 'Book',
    formats: [ {fmt:'epub',ext:'.epub',label:'EPUB'}, {fmt:'docx',ext:'.docx',label:'DOCX'} ],
    importExts: ['epub','docx','pdf'],
  },
  {
    id: 'subs', label: 'Phụ đề', icon: 'Film',
    formats: [ {fmt:'srt',ext:'.srt',label:'SRT'}, {fmt:'ass',ext:'.ass',label:'ASS'}, {fmt:'vtt',ext:'.vtt',label:'VTT'} ],
    importExts: ['srt','ass','ssa','vtt'],
  },
  {
    id: 'game', label: 'Game', icon: 'Gamepad',
    formats: [ {fmt:'csv',ext:'.csv',label:'CSV'}, {fmt:'json',ext:'.json',label:'JSON'}, {fmt:'po',ext:'.po',label:'PO (gettext)'}, {fmt:'xlsx',ext:'.xlsx',label:'Excel (XLSX)'}, {fmt:'ods',ext:'.ods',label:'OpenDocument (ODS)'} ],
    importExts: ['csv','json','po','xlsx','ods'],
  },
  {
    id: 'docs', label: 'Tài liệu', icon: 'FileText',
    formats: [ {fmt:'txt',ext:'.txt',label:'TXT'}, {fmt:'md',ext:'.md',label:'Markdown'}, {fmt:'html',ext:'.html',label:'HTML'}, {fmt:'rtf',ext:'.rtf',label:'RTF'}, {fmt:'pdf',ext:'.pdf',label:'PDF'} ],
    importExts: ['txt','md','html','htm','rtf'],
  },
]
```

(PDF in the docs export list reuses the existing `pdf → TxtExporter` alias on the backend — no backend change needed. Document this alias in the popup tooltip via `title` attribute.)

### 4.2 New icons (only if missing)

Add to `frontend/src/components/Icons.tsx` the icons referenced by `GROUPS` above that do not already exist: `Book`, `Film`, `Gamepad`, `FileText`. Inline SVG, same style as existing icons (24×24 viewBox, stroke-based). Do NOT add an icon library.

### 4.3 Popup component (`ImportExportDialog.tsx`)

Modal dialog with:
- Backdrop, ESC to close, click outside to close.
- Header: project name + close button.
- Tabs (4): one per group, alphabetical or by canonical order above. Default tab = books.
- Each tab renders:
  - **Import path**: a single "Nhập file" button per group that opens the OS file picker filtered to `group.importExts` via `adapter.openFileDialog([{name: group.label, extensions: group.importExts}])`.  Reuse `handleImport` logic but pass the filters.
  - **Export path**: a grid of buttons, one per `group.formats`. Clicking a button calls the existing `exportTranslation(project.id, activeFileId, format)` flow (lifted from `App.tsx::handleExport`). Disable grid when no active file / no translated chunks (mirror the existing `translatedChunks.size > 0` gate).
- Show a transient "Exporting…" overlay / spinner on the clicked button; on success toast (reuse `useToast`) and close dialog; on failure toast error and keep dialog open.
- For game formats, an extra inline mode selector (`translation_only` | `bilingual`) — small segmented control at top of the export grid for the Game and Docs tabs. Persist choice in component state; default `translation_only`. Pass `mode` as a query/body param (see §4.5).

### 4.4 Integration into `App.tsx`

- Replace the inline export dropdown (lines ~1766-1814 of `App.tsx` today) with a single "Export" button that opens `ImportExportDialog`.
- Replace the import handler surface (the inline `handleImport` invokes `adapter.openFileDialog?.()` with no filters today) — delegate to the dialog's per-group picker so each click provides the right filter group. Existing `handlePaste` stays as-is beside the new dialog; do not delete it.
- Add a small "Nhập / Xuất" toolbar button in `Header` (or wherever the existing import entry point lives) that opens the same `ImportExportDialog`.
- Remove the now-dead single-button dropdown JSX from `App.tsx` to avoid leaving dead UI (consistent with §6 cleanup discipline).

### 4.5 API surface (`services/api.ts`)

Extend `exportTranslation` to accept an optional `mode` parameter (default `'translation_only'`, fallback `'translation_only'` if undefined) and pass it through to the backend. Update the backend `ExportRequest` Pydantic model in `backend/api/models.py` to add `mode: str = "translation_only"` and have `export_translation` use `data.mode or "translation_only"` instead of hard-coded logic.

- For `bilingual` mode, the existing TXT/MD/EPUB/DOCX exporters that read `mode` already honor it; new exporters added in Batch A read `mode` per §1.1; PO ignores `mode` (inherently bilingual).
- Keep `mode` default `translation_only` so existing frontend calls without the param remain compatible.

### 4.6 i18n

Add the following keys to all 5 locale files (`en, vi, zh, ja, ko`) per the existing flat-key style:

```
"importExport.title": "Nhập & Xuất"
"importExport.tab.books": "Sách"
"importExport.tab.subs": "Phụ đề"
"importExport.tab.game": "Game"
"importExport.tab.docs": "Tài liệu"
"importExport.import": "Nhập file"
"importExport.export": "Xuất file"
"importExport.mode.translationOnly": "Chỉ bản dịch"
"importExport.mode.bilingual": "Song ngữ"
"importExport.noFile": "Chưa chọn file nguồn"
"importExport.noChunks": "Chưa có đoạn dịch — chạy dịch trước"
```
Use `useI18n` `t()` everywhere in the dialog; never hardcode Vietnamese strings in JSX.

### 4.7 Acceptance — Batch C

- `npx tsc --noEmit` clean.
- Manual smoke (documented as a checklist item, not automated): start backend + frontend dev server, import a single CSV through the Game tab, see it appear in source list; run translate (small chunk); open the dialog, switch to bilingual mode, click CSV export → open the resulting file and confirm 3 columns (`key, source, target`) and the rows count matches items.
- Visual: dialog renders 4 tabs; each tab shows its grid; the popup does NOT exceed viewport height (cap body `max-h-[80vh] overflow-y-auto`). No horizontal scrolling on a 1280px window.
- Replaces the inline `App.tsx` export JSX cleanly — no orphan handlers / state left behind.

---

## 5. Hard prohibitions (FORBIDDEN — will reject PR across all batches)

- **DO NOT** add any new Python dependency EXCEPT `openpyxl` and `odfpy` (documented in §1.6). RTF is hand-rolled stdlib; HTML via `html.parser`; PO/CSV/JSON use stdlib. No `polib`, no `striprtf`, no `beautifulsoup` (already present, may use for HTML if cleaner than `html.parser`, but prefer stdlib `html.parser` since it's lighter and we wanted no new deps). If BeautifulSoup proves strictly necessary, only use the already-installed `beautifulsoup4`. XLSX and ODS MUST use `openpyxl` and `odfpy` respectively — do NOT attempt hand-rolled OOXML/ODF XML parsing.
- **DO NOT** change `export(chunks, output_path, mode=...)` signature except via `**_ignored` addition.
- **DO NOT** modify any existing exporter / parser's signature or body (extend only).
- **DO NOT** touch `_build_system_prompt`, prompt blocks, `prompt_fingerprint`, cache schema, translation loop, or any AI-side module.
- **DO NOT** add new views / `ViewId` entries — `ImportExportDialog` is a modal, not a routed view.
- **DO NOT** change router path shapes (`/api/projects/{id}/import`, `/api/projects/{id}/export`). Only widen accepted `format` values + add `mode`.
- **DO NOT** add an icon library, router library, or any UI library.
- **DO NOT** run a reload LLM call in any test. All tests use `FakeAiProvider` or pure I/O — none of these new formats involve AI.
- **DO NOT** leave the dead export dropdown in `App.tsx` after Batch C lands.
- **DO NOT** add `# noqa` or `type: ignore` lines.
- **DO NOT** silently drop rows/items: any exporter writes one record per input item; any parser produces one item per logical input unit. A row/item countRegex assertion is mandatory in the new tests.

---

## 6. Reviewer checklist (what Main will verify, per batch)

### Batch A
- [ ] 7 new exporter files; each `export(..., **_ignored)` swallows router kwargs.
- [ ] `EXPORTERS` and `exporter_classes` dicts in `router.py` extended; no `title`/`language` branching added for new formats.
- [ ] `export/__init__.py` `__all__` updated.
- [ ] `openpyxl` + `odfpy` added to `backend/requirements.txt` (pinned). No other new deps.
- [ ] New tests assert item-count preserved per mode (incl. programmatic re-open of XLSX/ODS); offline; < 4s.
- [ ] No existing exporter modified.

### Batch B
- [ ] 7 new parser files; each returns the documented dict shape with `content_type` + `items`.
- [ ] `PARSERS` dict in `import_service.py` extended; `.htm` alias included; `.xlsx` + `.ods` present with `content_type="game"`.
- [ ] `parser/__init__.py` `__all__` updated.
- [ ] New tests round-trip a known substring (incl. XLSX + ODS); offline; < 4s.
- [ ] No existing parser modified.

### Batch C
- [ ] `ImportExportDialog.tsx` exists; 4 tabs; no overflow on 1280×800.
- [ ] `App.tsx` inline export dropdown removed; `ImportExportDialog` wired in its place and from header import entry.
- [ ] `exportTranslation` accepts `mode`; `ExportRequest` Pydantic model has `mode` field with default.
- [ ] i18n keys added to all 5 locales; no hardcoded Vietnamese in JSX (only via `t()`).
- [ ] `npx tsc --noEmit` clean.
- [ ] New icons added only if missing; inline SVG, no icon library.

---

## 7. Out of scope (will NOT implement)

- AI-driven format detection on import — the extension already routes via `PARSERS`; user picks the file via the group tab.
- Round-trip parity stress tests (export→import→export) — the per-batch unit tests cover the contract; full round-trip smoke stays in the manual QA checklist.
- PDF export upgrade (currently aliased to TXT). The alias is kept; a real PDF writer would warrant its own batch.
- Re-encoding of EPUB/DOCX bilingual layouts — unchanged.
- Subtitle format additions beyond srt/ass/vtt — ssa already aliased to ass, no new sub formats.
- Bulk/multi-file export (export all source files at once) — separate feature.
- Multi-sheet import (only the first non-empty sheet/table is imported — see §3.6/3.7). Multi-sheet round-trip is out of scope.
- Spreadsheet styling fidelity (merge cells, formulas, number formats, conditional formatting, charts, images). The pipeline handles plain text cells only — see the XLSX/ODS exporter/parser specs.
- Round-trip cell-position fidelity: the bilingual sheet pair is row-aligned by `key`; it is NOT guaranteed to reproduce the exact cell coordinates of the source workbook.

---
## 8. End-state (after all three batches)

```
14 export formats: epub, docx, txt, md, srt, ass, vtt, csv, json, po, html, rtf, xlsx, ods  (pdf aliased to txt)
15 import exts:    epub, docx, pdf, srt, ass, ssa, vtt, txt, md, csv, json, po, html, htm, rtf, xlsx, ods
4 UI groups:      📚 Sách · 🎬 Phụ đề · 🎮 Game · 📄 Tài liệu
1 popup component: ImportExportDialog (modal, tabbed, grouped)
2 new deps (openpyxl, odfpy); one ExportRequest.mode backend field added.
```

Successful regenerate must pass:
```
cd backend && python -m pytest tests/ -q        # offline, < 4s
cd frontend && npx tsc --noEmit                 # clean
# Manual smoke: import CSV via Game tab → translate 1 chunk → export CSV bilingual → 3 columns, count preserved.
# Manual smoke (spreadsheets): import an XLSX with 3 source rows via Game tab → translate → export XLSX bilingual → open in Excel → two sheets (Source/Target), 3 data rows each, count preserved.
```