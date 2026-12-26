> ✅ **PDF import đã xong** (parser `PdfParser` dùng PyPDF2, thêm vào `PARSERS`, export qua `TxtExporter`). Các format khác chưa làm.

# Implementation Spec — Multi-Format Support (i18n / Game / Office / Web)

> Nhánh `feat/multi-format` (từ `main`). Self-test, rồi người review. Bám tên file/field. Không commit `*.pyc`/`data/*.db*`.
> Mở rộng Maya-chan từ "truyện/subtitle" sang **software localization, game i18n, office spreadsheet, web page** — vẫn qua cùng pipeline dịch, nhưng parser biết cái gì nên dịch, cái gì nên giữ nguyên.

## 0. Nguyên tắc (BẮT BUỘC)

- **Format-aware, KHÔNG universal text reader.** Mỗi parser biết cấu trúc định dạng của mình: key giữ nguyên, chỉ dịch value/text; tag/code giữ nguyên, chỉ dịch text node. Universal reader = phá structure (JSON key bị dịch → game crash, PO msgid bị dịch → gettext lỗi).
- **Pluggable parser/exporter.** Thêm định dạng mới chỉ bằng cách viết 1 parser class + 1 exporter class + register vào registry. KHÔNG đụng core pipeline.
- **Auto-detect by extension.** User import file → app tự nhận định dạng → dispatch parser. Nếu không nhận được → báo "định dạng chưa hỗ trợ" (không cố đọc raw text).
- **Export giữ nguyên format.** Game JSON cần export JSON gốc giữ structure; PO cần export PO giữ header/comments; XLSX cần export XLSX giữ sheet/cell.
- **Re-use chunk pipeline.** Tất cả parser đều trả về `ChunkData` (list chunk, mỗi chunk có list item với `text`) — đi qua `TranslationLoop` như cũ. Export lấy translated items → ghi đúng format.
- **Text-based trước, binary sau.** Phase 1 chỉ định dạng text-based (JSON, CSV, PO, HTML, .strings, .properties, XLSX qua openpyxl). Phase 2 mới động binary (Unity `.locres`, `.pak`, `.rvdata2`).

## 1. Hiện trạng (đã verify)

- `parser/` hiện có: `epub_parser.py`, `docx_parser.py`, `txt_parser.py`, `srt_parser.py`, `ass_parser.py`, `vtt_parser.py` — trả `ChunkData`.
- `export/` hiện có: `epub_exporter.py`, `docx_exporter.py`, `txt_exporter.py`, `md_exporter.py`, `srt_exporter.py`, `ass_exporter.py`, `vtt_exporter.py` — nhận `ChunkData` + ghi file.
- `orchestration/import_service.py` — `import_file(project, file_path, ...)` hardcode `if ext == '.epub': ...`. Cần mở rộng để dispatch qua registry.
- `orchestration/export_service.py` — tương tự, hardcode format.
- `ChunkData` shape: `{"chunks": [{"id","chunk_index","items":[{"text","index","translation?"}],"metadata?"}]}`.
- `backend/api/translation.py` — `ExportRequest` có `format` (epub|docx|txt|md|srt|ass|vtt). Cần mở rộng.
- `frontend/src/App.tsx` — import dialog chỉ dùng `importFile` (phát hiện tự động qua backend). UI chỉ hiện select file, không chọn định dạng.

## 2. Kiến trúc — Plugin Registry

### 2a. `parser/base.py` — `BaseParser` (mới)

```python
class BaseParser:
    """Interface for all parsers."""
    name: str = ""
    extensions: tuple[str, ...] = ()   # (".json", ".yaml")
    mime_types: tuple[str, ...] = ()     # ("application/json",)

    def can_parse(self, file_path: Path) -> bool:
        # 1. extension match; 2. (optional) sniff content
        return file_path.suffix.lower() in self.extensions

    def parse(self, file_path: Path, **options) -> dict:
        """Return ChunkData-compatible dict.
        Raises: UnsupportedFormatError, ParseError.
        """
        raise NotImplementedError
```

### 2b. `parser/format_registry.py` — `ParserRegistry` (mới)

```python
class ParserRegistry:
    def __init__(self):
        self._parsers: list[BaseParser] = []
    def register(self, parser: BaseParser):
        self._parsers.append(parser)
    def detect(self, file_path: Path) -> BaseParser | None:
        for p in self._parsers:
            if p.can_parse(file_path):
                return p
        return None
    def list_formats(self) -> list[dict]: ...  # UI "Supported formats"
```

- Registry khởi tạo 1 lần ở `main.py` hoặc `import_service.py` — register tất cả parser có sẵn.
- `import_service.py` thay thế hardcode `if ext == '.epub'` bằng `registry.detect(path)` → `parser.parse(path)`.

### 2c. `export/format_registry.py` — `ExporterRegistry` (mới)

Tương tự parser: `BaseExporter` interface với `export(chunk_data, output_path, options) -> Path` + `extensions` + `name`. Registry dispatch theo `format` string (nối với `ExportRequest.format`).

### 2d. Chunk strategy per format

Mỗi format có `chunk_strategy` (mặc định `"auto"`):
- `"auto"` — parser tự quyết (vd JSON mỗi file là 1 chunk, mỗi key-value là 1 item; HTML mỗi `<p>` là 1 item)
- `"by_paragraph"` — TXT/EPUB
- `"by_cell"` — XLSX mỗi cell là 1 item
- `"by_key"` — JSON/CSV mỗi entry là 1 item

Lưu `content_type` vào `ChunkData.metadata["content_type"]` để downstream biết (vd `"i18n_json"`, `"xliff"`, `"html"`).

## 3. Backend — Từng định dạng

### 3a. Đợt 1 — Text-based, dễ parse (làm trước)

#### JSON i18n (`parser/i18n_json_parser.py`)
- **Input:** `.json`, `.jsonc` (JSON with comments — strip trước parse).
- **Parse:** `json.load()` → recursive traverse. Chỉ dịch `str` value; giữ nguyên key, number, bool, null, array (giữ order). Nested dict → flatten key bằng `dot_path` (vd `"dialogue.npc_greeting"`) để lưu `chunk_id` gợi ý.
- **Item:** `{"text": "Hello", "index": 0, "key": "dialogue.npc_greeting", "comment": ""}`
- **Export:** `json.dump()` — ghi đúng structure gốc, thay `str` value bằng translation.
- **Self-check:** round-trip giữ nguyên non-string values.

#### CSV (`parser/i18n_csv_parser.py`)
- **Input:** `.csv`, `.tsv`.
- **Parse:** `csv.DictReader` hoặc `csv.reader`. Heuristic: nếu header có cột `key|id|source|text|original|en|source_text` → cột đó là `source` (dịch); nếu có `target|translation|vi|ja` → cột đó là `target` (ghi đè). Nếu không có header hoặc không nhận được → dịch cột 2 (giữ cột 1 là key).
- **Item:** `{"text": "Hello", "index": 0, "key": "npc_greeting", "source_col": 1, "target_col": 2}`
- **Export:** `csv.DictWriter` — giữ header, cột key giữ nguyên, ghi translation vào cột target.
- **Self-check:** file không có header → dịch cột 2; file có header → nhận đúng key/target.

#### PO / POT (`parser/i18n_po_parser.py`)
- **Input:** `.po`, `.pot`.
- **Parse:** dùng `polib` (nếu có sẵn) hoặc viết regex nhẹ (vì PO format đơn giản). `msgid` = key (giữ nguyên); `msgstr` = text (dịch). `msgctxt` = context (giữ, inject vào metadata). `msgid_plural` + `msgstr[0]`/`msgstr[1]` — dịch tất cả `msgstr[n]`.
- **Item:** `{"text": "Hello", "index": 0, "key": "msgid", "context": "msgctxt", "plural": false}`
- **Export:** ghi PO giữ header, comments, flags, `msgctxt`, `msgid` — chỉ thay `msgstr`.
- **Self-check:** plural form round-trip; header giữ nguyên.

#### TOML (`parser/i18n_toml_parser.py`)
- **Input:** `.toml`.
- **Parse:** `toml` lib (standard) hoặc `tomli`/`tomli_w`. Traverse table → chỉ dịch `str` values giống JSON.
- **Export:** `tomli_w.dump()` — giữ structure, comments (nếu lib hỗ trợ). Nếu không hỗ trợ comments → ghi lại toàn bộ file (bình thường vì TOML dùng cho config, comments ít quan trọng).

#### YAML (`parser/i18n_yaml_parser.py`)
- **Input:** `.yaml`, `.yml`.
- **Parse:** `PyYAML` (nếu có sẵn) hoặc `ruamel.yaml` (giữ comments). Dịch `str` values giống JSON.
- **Export:** `ruamel.yaml` dump giữ comments (nếu dùng ruamel); nếu không → `yaml.dump`.

#### .properties (`parser/i18n_properties_parser.py`)
- **Input:** `.properties`.
- **Parse:** `key=value` (dòng `key=value` hoặc `key: value`). Skip comment `#`, blank line. Escape sequences `\n`, `\uXXXX` giữ nguyên. Dịch value (sau `=`).
- **Export:** ghi `key=value` giữ comment, escape sequences.

### 3b. Đợt 2 — Cần XML / regex hơn (làm sau)

#### iOS .strings (`parser/i18n_strings_parser.py`)
- **Input:** `.strings`.
- **Parse:** `"key" = "value";` — regex `"([^"]+)"\s*=\s*"([^"]+)";`. Dịch value.
- **Export:** giữ format `"key" = "translation";`. Escape `"` trong value.

#### Flutter .arb (`parser/i18n_arb_parser.py`)
- **Input:** `.arb`.
- **Parse:** JSON đặc biệt — `key` là string ID; `value` là text. `@@locale`, `@@last_modified` giữ nguyên. `placeholders` (`{name}`) giữ nguyên (KHÔNG dịch placeholder).
- **Export:** `json.dump()` — giữ `@@locale` và `placeholders`.

#### HTML (`parser/web_html_parser.py`)
- **Input:** `.html`, `.htm`.
- **Parse:** `BeautifulSoup` (đã có bs4). Duyệt text nodes: `soup.find_all(string=True)` — skip `script`, `style`, `code`, `pre` (tùy chọn). Giữ tag HTML.
- **Item:** `{"text": "Hello", "index": 0, "tag_path": "div>p", "attrs": {"class": "content"}}`
- **Export:** thay text nodes trong BS tree → `soup.prettify()` (giữ structure, tag, class).
- **Pitfall:** inline tag (`<b>`, `<a>`) nằm giữa text → cần segment hợp lý (hoặc dịch từng text node con). MVP: dịch text node lẻ, giữ tag con inline.

#### XLIFF (`parser/xliff_parser.py`)
- **Input:** `.xliff`, `.xlf`, `.sdlxliff` (SDL Trados).
- **Parse:** XML. `<file>` → `<unit>` → `<segment>` → `<source>` (dịch) → `<target>` (ghi đè). Giữ `id`, `state`, `note`, `context-group`.
- **Export:** ghi `<target>` mới, giữ `state="final"`.
- **Self-check:** SDLXLIFF có phần tử mở rộng SDL → skip nếu không hiểu, không crash.

#### .lrc (Lyric) (`parser/subtitle_lrc_parser.py`)
- **Input:** `.lrc`.
- **Parse:** `[mm:ss.xx]Lyric text` — regex. Dịch text, giữ timestamp.
- **Export:** `[mm:ss.xx]Translation`.

#### .sub (MicroDVD) (`parser/subtitle_sub_parser.py`)
- **Input:** `.sub`.
- **Parse:** `{0}{100}Hello|World` — split bằng `|`. Dịch từng dòng.
- **Export:** giữ frame timing.

### 3c. Đợt 3 — Office spreadsheet (nếu cần)

#### XLSX (`parser/office_xlsx_parser.py`)
- **Input:** `.xlsx`.
- **Parse:** `openpyxl` (thêm dependency). Duyệt sheet → row → cell. Chỉ dịch cell có `data_type = "s"` (string). Giữ number, formula, date, style.
- **Item:** `{"text": "Hello", "index": 0, "sheet": "Sheet1", "cell": "A1", "formula": "=B1"}`
- **Export:** `openpyxl` — ghi translation vào cell value, giữ formula/style.
- **Pitfall:** Shared string table (`sharedStrings.xml`) — openpyxl xử lý tự động. Nhưng nếu dùng low-level xml thì cần lưu ý.

### 3d. Đợt 4 — Binary (ghi nhận, KHÔNG làm bây giờ)

- Unity `.locres` / `.bundle`
- Unreal `.pak` / `.locres`
- RPG Maker `.rvdata2`
- Telltale `.nut` (Squirrel)
- Minecraft `.lang` (đã có `.properties` tương tự)

## 4. Backend — Import & Export wiring

### 4a. `import_service.py` — mở rộng dispatch

```python
from parser.format_registry import get_registry

class ImportService:
    def __init__(self):
        self._registry = get_registry()
    def import_file(self, project, file_path, ...) -> dict:
        parser = self._registry.detect(file_path)
        if not parser:
            raise UnsupportedFormatError(f"{file_path.suffix}")
        return parser.parse(file_path)
```

### 4b. `export_service.py` — mở rộng dispatch

```python
from export.format_registry import get_exporter_registry

class ExportService:
    def export(self, chunk_data, format: str, output_path, ...) -> Path:
        exporter = get_exporter_registry().get(format)
        if not exporter:
            raise UnsupportedFormatError(format)
        return exporter.export(chunk_data, output_path, options)
```

### 4c. `api/models.py` — mở rộng `ExportRequest`

```python
class ExportRequest(BaseModel):
    format: str = "epub"  # mở rộng: json|csv|po|xliff|html|strings|properties|toml|yaml|lrc|sub|xlsx
```

### 4d. `api/translation.py` — endpoint list formats

- `GET /projects/{id}/formats` → trả danh sách parser + exporter đã register: `[{"name":"JSON i18n","extensions":[".json"],"can_import":true,"can_export":true},...]`

## 5. Frontend

### 5a. `services/api.ts` — thêm

- `listFormats(projectId)` → gọi `/formats`
- `exportFile(projectId, fileId, format, options?)` → gọi export với format mới

### 5b. Import dialog / File picker

- `TranslationView` — khi user chọn file import: backend `detect` tự động, nhưng UI hiện **badge định dạng đã nhận** (vd "JSON i18n") để user xác nhận.
- Nếu backend không nhận được → toast "Định dạng chưa hỗ trợ: .xyz".

### 5c. Export dialog

- Thêm dropdown format mở rộng (grouped: Novel, Subtitle, i18n, Office, Web). Nếu format export không khớp format import → báo "Export khác định dạng gốc có thể mất metadata".

## 6. Self-test

- `import_service.import_file("test.json")` → registry detect `I18nJsonParser` → parse → `ChunkData` có `items` với `key` metadata.
- `export_service.export(chunk_data, "json", "out.json")` → round-trip giữ nguyên structure, non-string values, key names.
- `import_service.import_file("test.csv")` → detect header → key col = 0, source col = 1, target col = 2.
- `import_service.import_file("test.po")` → `msgid` giữ nguyên, `msgstr` là text dịch, plural forms round-trip.
- `import_service.import_file("test.html")` → BS parse → text nodes, tag `<script>` skip, inline `<b>` giữ.
- `listFormats` → trả đúng số lượng format đã register.
- `tsc --noEmit` = 0; UI dropdown export hiện format mới.

## 7. Acceptance

- [ ] User import file `.json` i18n → app parse → hiện chunks → dịch → export `.json` → giữ structure, key nguyên, value đã dịch.
- [ ] User import `.csv` có header → app nhận đúng key/source/target → dịch → export `.csv` giữ header.
- [ ] User import `.po` → app nhận `msgid`/`msgstr` → dịch → export `.po` giữ header + comments.
- [ ] User import `.html` → app dịch text, giữ tag `<b>`, `<a>`, skip `<script>`.
- [ ] User import file chưa hỗ trợ (vd `.xyz`) → app báo rõ, không crash.
- [ ] Frontend hiện badge định dạng khi import; export dropdown có group format mới.

## 8. Pitfalls

- ⚠️ **JSON mà dịch cả key** → game crash. Parser PHẢI dùng key làm metadata, không dịch.
- ⚠️ **PO plural forms** — `msgstr[0]` và `msgstr[1]` phải dịch cả 2 (hoặc nếu ngôn ngữ đích có 1 form thì ghi đủ).
- ⚠️ **HTML inline tags** — `Hello <b>world</b>` có 3 text nodes. Nếu dịch từng node lẻ → "Xin chào <b>thế giới</b>" đúng. Nhưng nếu node con bị tách riêng → cần segment context. MVP: dịch text node lẻ là OK.
- ⚠️ **XLSX shared strings** — đọc qua `openpyxl` thì tự động. Nhưng nếu dùng `zipfile` + XML low-level thì phải cập nhật `sharedStrings.xml`.
- ⚠️ **YAML comments** — `PyYAML` mất comments khi dump. Nếu cần giữ comments → dùng `ruamel.yaml` (thêm dep).
- ⚠️ **TOML comments** — tương tự YAML. TOML thường dùng cho config, comments ít quan trọng → chấp nhận mất.
- ⚠️ **Registry init order** — `get_registry()` phải gọi 1 lần, register tất cả parser trước khi `import_service` dùng. Nếu register sau → parser mới không thấy.
- ⚠️ **Extension clash** — `.json` dùng cho cả i18n, game config, save data. Nếu parser không nhận diện được → dịch nhầm. Thêm `options` để user override content_type (nếu auto-detect không chính xác).

## 9. Thứ tự đề xuất

| Phase | Định dạng | Lý do |
|---|---|---|
| 1 | **JSON i18n**, **CSV**, **PO/POT** | Text-based, phổ biến, dễ parse, high impact (game + software) |
| 2 | **HTML**, **.strings**, **.properties**, **.arb** | App/web localization |
| 3 | **XLIFF**, **TOML**, **YAML** | CAT tool / config |
| 4 | **XLSX**, **.lrc**, **.sub** | Office + subtitle nhẹ |
| 5 | Binary (Unity, Unreal, RPG Maker) | Chỉ khi có nhu cầu cụ thể |

---

> Ghi chú: Không cần làm hết 1 lần. Mỗi phase là 1 nhánh riêng. Phase 1 (JSON+CSV+PO) có thể xong trong 1–2 ngày vì toàn text-based.
