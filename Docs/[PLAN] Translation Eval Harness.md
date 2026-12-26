# [PLAN] Translation Eval Harness

**Status**: Ready for implementation
**Scope**: Tạo mới `backend/eval/` — corpus JSON + runner script độc lập
**Target executor**: DeepSeek. Reviewer: Main.
**Prerequisite**: Batch 1-4 committed. 74-test harness green.

---

## 0. Context — đọc trước khi code

MUST read:

- `backend/tests/test_integration_smoke.py` — pipeline integration pattern (`_seed`, `FakeAiProvider` wiring, `TranslationLoop` setup). Runner script dùng cùng pattern.
- `backend/tests/fake_provider.py` — `FakeAiProvider(responses: list[str])` API.
- `backend/translation/translation_loop.py` — `TranslationLoop.__init__` signature + `translate_chunks(chunks, file_id)`.
- `backend/knowledge/knowledge_compiler.py` — `KnowledgeCompiler(project_root, target_lang, content_type)` + `.dictionary.add_entry(source, target, category, locked)`.

Do NOT read any other file.

---

## 1. Goals (acceptance — all must pass)

1. **`backend/eval/corpus.json`** tồn tại với ≥ 8 test cases (xem §3.1 cho format).
2. **`backend/eval/run_eval.py`** chạy được:
   - `python eval/run_eval.py --offline` — offline mode, dùng `FakeAiProvider`, PASS all corpus entries, in ra report, exit 0.
   - `python eval/run_eval.py --online` — online mode, dùng cấu hình AI thật từ project config (nếu thiếu: in warning + skip), exit 0 nếu ≥ structural checks pass.
3. **Không phải pytest test**: không có `test_` prefix, không nằm trong `tests/`. Runner là CLI tool.
4. **Không chạy mạng** trong offline mode: `--offline` chỉ dùng `FakeAiProvider`, không cần API key, không import AI config thật.
5. **Saves report**: sau mỗi run tạo file `eval/reports/<timestamp>_<mode>.json` (xem §3.3 cho format).
6. **74 hiện tại vẫn green**: `python -m pytest tests/ -q` không bị ảnh hưởng.

---

## 2. Hard prohibitions (FORBIDDEN)

- **DO NOT** đặt file trong `backend/tests/` hay đặt tên bắt đầu `test_`.
- **DO NOT** import AI config (`backend/data/ai_config.json`) trong `--offline` mode. Không import `orchestration/` hay `api/`.
- **DO NOT** gọi LLM thật trong offline mode.
- **DO NOT** sửa bất kỳ file hiện có (`translation_loop.py`, `fake_provider.py`, tests/).
- **DO NOT** hardcode absolute paths — dùng `Path(__file__).parent.parent` để resolve `backend/`.
- **DO NOT** tạo fixtures hay conftest cho eval/ (runner tự setup tmp với `tempfile.mkdtemp`).
- **DO NOT** thêm dependency mới — chỉ stdlib + các module đã có trong `backend/`.
- **DO NOT** dùng `asyncio.run()` nhiều lần trong cùng process — gói toàn bộ trong 1 `asyncio.run(main())`.
- **DO NOT** use `# type: ignore` / `# noqa`.
- **DO NOT** tạo `__init__.py` cho `eval/` (không phải package, chỉ là thư mục chứa scripts + data).

---

## 3. Tasks

### 3.1 `backend/eval/corpus.json` — định nghĩa test cases

Mỗi entry là 1 test case với format:

```json
{
  "id": "string — unique case name",
  "source_lang": "en",
  "target_lang": "vi",
  "genre": "western_fantasy",
  "content_type": "novel",
  "items": [
    {"i": 0, "text": "source sentence 0"},
    {"i": 1, "text": "source sentence 1"}
  ],
  "locked_terms": {"John": "John"},
  "offline_responses": ["<JSON string phản hồi FakeAiProvider>"],
  "checks": {
    "line_count_match": true,
    "no_placeholders": true,
    "locked_terms": ["John"],
    "has_quotes_in_items": [0, 1],
    "prev_lines_in_chunk_b": false
  }
}
```

**Quy tắc `offline_responses`**: list các chuỗi JSON, theo thứ tự FakeAiProvider sẽ pop. Mỗi chuỗi là `[{"i": N, "translation": "..."}]`. Nếu case chỉ có 1 chunk thì 1 response là đủ. Nếu 2 chunks thì 2 responses tối thiểu.

**8 cases tối thiểu cần có** (DeepSeek tự viết nội dung phù hợp):

| # | id | Mục đích |
|---|----|----|
| 1 | `single_item_basic` | 1 item không có locked term — test baseline |
| 2 | `dialogue_with_locked_name` | 4 items, dialogue với `"John"` locked → test mask/unmask |
| 3 | `multi_chunk_prev_lines` | 2 chunks (chunk A → chunk B) → test cross-chunk prev_lines injection |
| 4 | `subtitle_format` | `content_type: "subtitle"` — 3 items ngắn |
| 5 | `no_quotes` | Items không có dấu ngoặc kép → `has_quotes_in_items: []` |
| 6 | `fallback_path` | `offline_responses` ngắn 1 item → force mini-batch/item-by-item fallback |
| 7 | `multiple_locked_terms` | 2 locked terms trong cùng câu |
| 8 | `empty_wiki` | Không có wiki characters — test KnowledgeCompiler với wiki rỗng |

### 3.2 `backend/eval/run_eval.py` — runner script

```
Usage:
  python eval/run_eval.py --offline     # structural + pipeline correctness
  python eval/run_eval.py --online      # real LLM translation + quality checks (future)
  python eval/run_eval.py --case <id>   # run 1 specific case (offline)
  python eval/run_eval.py --help
```

#### Architecture tổng thể

```
main()
  parse_args()
  load_corpus()           ← đọc corpus.json cùng thư mục
  if --offline:
    results = asyncio.run(run_offline(cases))
  elif --online:
    results = asyncio.run(run_online(cases))
  print_report(results)
  save_report(results)    ← eval/reports/<timestamp>_<mode>.json
  sys.exit(0 if all_pass else 1)
```

#### `run_offline(cases)` — core logic

Với mỗi case:
1. Tạo `tempfile.mkdtemp()` → `project_root = Path(tmp_dir) / "p"`.
2. Seed project: gọi `_seed_project(project_root, case)`:
   - Tạo dirs: `source/`, `translated/`, `knowledge/{dictionary,wiki,summary,style,cache/translation,lessons}`.
   - Viết `config.json` theo `source_lang`, `target_lang`, `genre`, `content_type` của case.
   - Viết `knowledge/style/default.json`.
   - Tạo `KnowledgeCompiler(project_root, target_lang, content_type)`.
   - Cho mỗi `(source, target)` trong `locked_terms`: `compiler.dictionary.add_entry(source=source, target=target, category="name", locked=True)`.
3. Tạo `FakeAiProvider(list(case["offline_responses"]))`.
4. Build `ai_config = _make_fake_ai_config()` (dataclass giống `_cfg()` trong smoke test).
5. Tạo `TranslationLoop(project_root, ai_config, target_lang, source_lang, project_id="eval", enable_delta=False, quality_guard_level="off")`.
6. Wire: `loop.translator._provider = provider`.
7. Build chunks từ `case["items"]`:
   - Nếu case không có `chunks` key → 1 chunk: `[{"id":"A","items":case["items"],"text":" ".join(i["text"] for i in case["items"])}]`.
   - Nếu case có `chunks` key (để test multi-chunk): sử dụng trực tiếp (format giống trên).
8. `result = await loop.translate_chunks(chunks, file_id="eval")`.
9. Đọc `translated/eval_translated.json`.
10. Chạy checks (xem §3.2.1).
11. Cleanup `tempfile`: `shutil.rmtree(tmp_dir, ignore_errors=True)`.

#### 3.2.1 Check functions

Mỗi check nhận `(saved_chunks: list, case: dict)` → `(pass: bool, message: str)`.

| Check key | Logic |
|---|---|
| `line_count_match` | Tổng số items trong `saved_chunks` == tổng số items trong `case["items"]` (hoặc tổng `case["chunks"]` nếu có) |
| `no_placeholders` | Không có `⟦` hay `⟧` trong bất kỳ `item["translation"]` nào |
| `locked_terms` | Với mỗi term `t` trong list: ít nhất 1 item.translation chứa `t` (nếu source có `t`) |
| `has_quotes_in_items` | Với mỗi index `i` trong list: `saved_chunks[chunk_idx]["items"][i]["translation"]` chứa `'"'` |
| `prev_lines_in_chunk_b` | Nếu `true`: `provider.calls[1]["user_prompt"]` chứa `"## Previous Translation"` |

**Nếu 1 check raise Exception**: mark FAIL với message `"Check raised: <exception>"`.

#### 3.2.2 `_make_fake_ai_config()` — dataclass helper

Copy chính xác `_cfg()` từ `test_integration_smoke.py` vào `run_eval.py` (đổi tên thành `_make_fake_ai_config`). Không import từ tests.

#### 3.2.3 Output format khi chạy

```
=== Translation Eval Harness (offline) ===
[PASS] single_item_basic          — 5 checks passed
[FAIL] dialogue_with_locked_name  — locked_terms: "John" not found in any translation
[PASS] multi_chunk_prev_lines     — 5 checks passed
...
===========================================
Result: 7/8 PASS (1 FAIL)
Report saved: eval/reports/20260630_offline.json
```

#### 3.2.4 `run_online(cases)` — stub

- In warning: `"Online mode: requires project ai_config.json — not yet implemented, skipping quality scoring."`.
- Trả về list kết quả với tất cả `status: "SKIP"`.
- **KHÔNG** import `backend/data/ai_config.json` hay gọi LLM thật.

### 3.3 Report format (`eval/reports/<timestamp>_<mode>.json`)

```json
{
  "mode": "offline",
  "timestamp": "2026-06-30T10:00:00",
  "total": 8,
  "passed": 8,
  "failed": 0,
  "cases": [
    {
      "id": "single_item_basic",
      "status": "PASS",
      "checks": {
        "line_count_match": {"pass": true, "message": ""},
        "no_placeholders": {"pass": true, "message": ""},
        "locked_terms": {"pass": true, "message": ""}
      },
      "duration_ms": 45
    }
  ]
}
```

`eval/reports/` được tạo nếu chưa có (dùng `Path.mkdir(parents=True, exist_ok=True)`).

Timestamp format: `datetime.datetime.now().strftime("%Y%m%d_%H%M%S")` (Python stdlib, không dùng `time.time()`).

---

## 4. Files sẽ tạo mới

```
backend/eval/
├── corpus.json         ← 8+ test cases
└── run_eval.py         ← CLI runner (~200 lines)

backend/eval/reports/   ← tạo khi chạy, không commit
```

KHÔNG tạo `__init__.py`. KHÔNG tạo file nào khác.

---

## 5. Verify (run before yielding)

```
cd backend

# Chạy offline — phải exit 0, in PASS cho tất cả cases
python eval/run_eval.py --offline

# Verify không broke pytest
python -m pytest tests/ -q

# Verify syntax cả 2 file mới
python -c "import ast; ast.parse(open('eval/run_eval.py',encoding='utf-8').read()); print('runner syntax OK')"
python -c "import json; json.load(open('eval/corpus.json',encoding='utf-8')); print('corpus JSON valid')"

# Verify report được tạo
python -c "import os; files = os.listdir('eval/reports'); print('reports:', files); assert files"
```

Expected:
- `python eval/run_eval.py --offline` → `N/N PASS`, exit 0.
- `74 passed` (không thêm, không bớt).
- `runner syntax OK` + `corpus JSON valid`.
- `eval/reports/` có ít nhất 1 file `.json`.

---

## 6. Reviewer checklist (what Main will verify)

- [ ] `run_eval.py` không nằm trong `tests/`, không có `test_` prefix.
- [ ] `--offline` không import AI config, không gọi LLM thật — chỉ `FakeAiProvider`.
- [ ] Có đủ 8 cases trong `corpus.json`, mỗi case có `offline_responses` hợp lệ.
- [ ] case `multi_chunk_prev_lines`: 2 chunks + `prev_lines_in_chunk_b: true` → check provider.calls[1].
- [ ] case `fallback_path`: `offline_responses` 1 item cho batch 4-item → kiểm tra fallback path chạy không crash.
- [ ] Report được save vào `eval/reports/`.
- [ ] 74 tests vẫn green.
- [ ] Không có import ngoài stdlib + backend modules (không thêm dependency mới).
- [ ] `asyncio.run()` chỉ gọi 1 lần.
- [ ] Cleanup tmp dirs sau mỗi case (không để rác trong system temp).
