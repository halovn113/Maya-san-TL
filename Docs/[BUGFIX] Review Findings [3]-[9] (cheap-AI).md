# [BUGFIX] Review Findings — các phần [3]–[9] (cheap-AI: Kimi 2.6)

> **Mục đích:** Tổng hợp toàn bộ bug + cách fix sau khi review code DeepSeek đã làm cho [3] Tags/Feed, [4] Onboarding, [5] World-Building, [6] Chapter Workspace, [7] Usage & Cost, [9] PDF Import.
> Giao cho **Kimi 2.6** sửa. Mỗi mục có `File:line`, `Problem`, `Fix` (chỉ dẫn cấp-code). Làm theo **độ ưu tiên** bên dưới.
>
> ⚠️ Các bug đánh dấu **✅ (Opus verified)** đã được người review xác minh trực tiếp bằng code — fix chắc đúng. Các bug còn lại do agent review báo, độ tin cao nhưng **Kimi hãy đọc lại file:line tương ứng trước khi sửa** (1 phút grep).

---

## ⛔ NHẮC LẠI LUẬT TÍCH HỢP (đã bị vi phạm 3 lần: Prompt Maker, Web Import, ProjectFeed)
Tạo file component KHÔNG phải là xong. Một feature chỉ "done" khi: **import → MOUNT trong JSX → có nút/nav TRIGGER → wire dữ liệu 2 chiều → chạy end-to-end bằng tay.** Sau khi sửa mỗi feature, grep: component mới phải xuất hiện ≥2 lần (import + mount); mỗi `useState`/state mới phải có cả chỗ đọc lẫn chỗ set; mỗi hàm API client phải khớp route backend (path + method).

---

## 🔴 ƯU TIÊN 1 — CRITICAL (feature đang HỎNG, sửa trước)

| ID | Feature | Tóm tắt | File chính |
|----|---------|---------|-----------|
| UC-1 ✅ | [7] Usage | Panel **luôn rỗng** — event ghi với `project_id=""` nhưng panel query theo project id thật | ai_provider.py / meter.py |
| WB-1 ✅ | [5] World | Sửa thuật ngữ **crash 500** — `update_entry` thiếu kwarg `source`/`category` | dictionary.py |
| WB-2 | [5] World | Hàng location/faction trong tab Thuật ngữ → sửa/xoá/khoá **404** (ID giả `loc_`/`faction_`) | WorldBuilding.tsx |
| ONB-2 ✅ | [4] Onboard | Nút "Cài engine" (Local + Advanced) **500** — truyền `str` thay vì enum `CudaVariant` | router.py |
| CW-1 | [6] Chapter | Sửa bản dịch inline **lưu nhầm câu** (mọi chương trừ chương 1) — index chương bị coi là index toàn file | ChapterWorkspace.tsx |
| CW-2 | [6] Chapter | Ghép bản dịch trong chi tiết chương **đè item sai** với chương nhiều chunk | ChapterWorkspace.tsx |
| PDF-1 ✅ | [9] PDF | File picker Electron **không có `.pdf`** → không chọn được PDF cho luồng import chính | electron/main.cjs |

---

## [7] Usage & Cost

> Kết luận tổng: usage **CÓ được ghi** trong luồng dịch thật (translator gọi `generate()` → `_record_usage`), parse token đúng từng provider. NHƯNG panel rỗng vì UC-1.

### UC-1 ✅ (Opus verified) — CRITICAL
- **File:** `backend/director/ai_provider.py:39-57` (ghi) + `backend/usage/meter.py:142,170` (query) + `frontend/src/App.tsx:599,1372`
- **Problem:** `_record_usage` → `UsageMeter.record(...)` không bao giờ set `project_id`, và `UsageMeter.set_context(project_id=...)` **không được gọi ở bất kỳ đâu trong code live** (chỉ xuất hiện trong docstring ví dụ tại meter.py:40). Nên mọi event lưu với `project_id=""`. Panel/widget mount với `projectId={currentProject.id}`; `summary()`/`history()` lọc `e.project_id == project_id` → loại sạch mọi event. Data nằm trong `backend/data/usage.jsonl` nhưng không bao giờ lên UI.
- **Fix:** Gọi `UsageMeter.set_context(...)` ngay trước mỗi lần gọi provider trong luồng có project id. Cụ thể trong `backend/translator/translator_ai.py` (trước các `self.provider.generate(...)`), thêm `from usage.meter import UsageMeter; UsageMeter.set_context(project_id=<project_id>, role="translator")`; và `role="director"` trong các module director. Cần truyền/biết được `project_id` ở tầng đó (thêm tham số nếu thiếu). **Đồng thời sửa UC-2 (contextvars) cùng lúc.**

### UC-2 — MAJOR
- **File:** `backend/usage/meter.py:28,56-65`
- **Problem:** `_context = threading.local()`. Backend async chạy 1 thread event loop → mọi task dịch song song dùng chung 1 `threading.local`, context project A rò sang project B. Không cô lập theo task.
- **Fix:** Thay bằng `contextvars`: `import contextvars; _ctx_var = contextvars.ContextVar("usage_ctx", default={})`. `set_context` → `_ctx_var.set({**_ctx_var.get(), ...})`; `get_context` → `return _ctx_var.get()`. ContextVar copy theo từng asyncio task, cô lập đúng.

### UC-3 — MAJOR
- **File:** `backend/director/ai_provider.py:472, 751, 948` (các `generate_with_tools`)
- **Problem:** Chỉ `generate()` gọi `_record_usage`. Các `generate_with_tools()` tự `client.post` và **không ghi usage** → flow tool-calling của director không được tính.
- **Fix:** Sau khi parse `data` trong mỗi `generate_with_tools`, gọi `_record_usage(self.model, data, system_prompt, user_prompt, <assistant_text|"">)`. Vòng tool nhiều lượt → ghi 1 lần mỗi round-trip có `usage`.

### UC-4 — MAJOR
- **File:** `backend/api/usage.py:91-102` (ghi) + `backend/main.py` (thiếu đọc lại)
- **Problem:** `update_pricing` lưu override vào global config key `pricing_overrides`, nhưng **không có ai gọi `set_user_overrides(...)` lúc khởi động** → restart là mất override (rate sửa không bền).
- **Fix:** Trong startup/lifespan của `backend/main.py`: `from orchestration.global_config import load_global_config; from usage.pricing import set_user_overrides; cfg = load_global_config(); d = cfg.to_dict() if hasattr(cfg,'to_dict') else (cfg or {}); set_user_overrides(d.get("pricing_overrides", {}))`.

### UC-5 — MAJOR
- **File:** `backend/usage/pricing.py:64-68` (`_lookup_model`)
- **Problem:** Khớp substring chọn key ĐẦU TIÊN; override `gpt-4o` sẽ che `gpt-4o-mini` (`"gpt-4o" in "gpt-4o-mini"` = true, override check trước). Sửa rate 1 model làm đổi cost model khác.
- **Fix:** Ở nhánh fallback substring, ưu tiên key DÀI NHẤT: `for key in sorted(set(list(_user_overrides)+list(PRICING)), key=len, reverse=True):`. (Giữ exact-match trước đó.)

### UC-6 — MINOR
- **File:** `backend/usage/pricing.py:86-89`
- **Problem:** `cost = in_cost + out_cost - cache_cost`. Anthropic `input_tokens` đã LOẠI token cache → trừ thêm là under-count; DeepSeek `prompt_tokens` đã GỒM cache → double-discount. Dấu sai.
- **Fix:** Coi cache token là dòng cộng theo cache rate, không cho chạy ở input rate. Anthropic: `cost = in_cost + out_cost + cache_cost`. DeepSeek: `in_cost = ((input-cache)/1e6)*in_rate; cost = in_cost + (cache/1e6)*cache_rate + out_cost`. Chọn 1 quy ước, `_record_usage` truyền cache_tokens nhất quán. (Số là "ước tính" nên minor.)

### UC-7 — MINOR
- **File:** `frontend/src/components/UsageCostPanel.tsx:70` + `backend/usage/pricing.py:53-72`
- **Problem:** `isLocal` chỉ true khi model key là `_local`/chứa `gguf`. Ollama ghi tên thật (`qwen2.5:3b`) → không nhận là local; cost = $0 do `_lookup_model` trả None (đúng tình cờ) nhưng nhãn "Local (Free)" không hiện.
- **Fix:** Đánh dấu local lúc ghi: trong `_record_usage` cho LlamaCpp + Ollama, set `model="_local"` hoặc prefix `_local:`; HOẶC frontend coi `total_cost===0 && event_count>0` là local/free thay vì dựa key name.

### UC-8 — MINOR
- **File:** `frontend/src/components/UsageCostPanel.tsx:165-175`
- **Problem:** `UsageEvent.estimated` được parse nhưng bảng history không hiển thị → user không phân biệt dòng đo thật vs ước tính heuristic.
- **Fix:** Trong row history, khi `e.estimated` thêm dấu `~`/badge nhỏ + `title="estimated"`.

---

## [5] World-Building

> **Tab Nhân vật & Quan hệ: chạy tốt. Tab Thuật ngữ: HỎNG (WB-1, WB-2). Sổ thế giới: chạy nhưng thiếu bump version (WB-5).**

### WB-1 ✅ (Opus verified) — CRITICAL
- **File:** `backend/api/knowledge.py:168` + `backend/memory/dictionary.py:154`
- **Problem:** `update_dictionary_entry` gọi `dm.update_entry(entry_id=..., source=..., target=..., category=..., context=..., locked=...)` nhưng `DictionaryManager.update_entry(self, entry_id, target=None, context=None, locked=None, origin=None, confidence=None)` **không có `source` và `category`**. Mọi lần sửa → `TypeError` → 500. (Cả sửa Target/Context cũng crash vì truyền kèm `source=None, category=None`.)
- **Fix:** Trong `dictionary.py` `update_entry`, thêm tham số `source: str | None = None` và `category: str | None = None`, áp dụng: `if source is not None: entry["source"] = source`; `if category is not None: entry["category"] = category`. (KHÔNG bỏ kwarg ở endpoint — cột Source/Category sửa được trong UI và phải lưu.)

### WB-2 — CRITICAL
- **File:** `frontend/src/components/WorldBuilding.tsx:102-120` (load) + `168-188` (handlers)
- **Problem:** `load()` nhét entry location dạng `{id: \`loc_${e.id}\`}` và faction `{id: \`faction_${e.id}\`}` vào chung mảng `terms` với dictionary thật. Bảng render đồng nhất với nút edit/delete/lock gọi endpoint **dictionary** bằng ID giả `loc_*`/`faction_*` → backend 404. Setter optimistic còn hiện thay đổi ảo (mất khi reload).
- **Fix (khuyến nghị a):** Khi `t.origin === 'wiki'` (các hàng giả set `origin:'wiki'`), render row **read-only** — bỏ EditableField/lock/delete. Hoặc (b) route CRUD sang wiki endpoints: strip prefix `loc_`/`faction_`, gọi `updateWikiEntry/deleteWikiEntry(project.id, 'location'|'faction', realId, ...)`.

### WB-3 — MAJOR
- **File:** `frontend/src/components/WorldBuilding.tsx:340`
- **Problem:** Editor `name_variants` dùng `v.split(',').map(trim)`; input rỗng → `['']` (một variant rỗng). `find_entity` coi `'' in text` → khớp mọi thứ, đầu độc matching.
- **Fix:** Lọc rỗng tại onChange: `v.split(',').map(s=>s.trim()).filter(Boolean)`. (Tuỳ chọn: `WikiManager.update_entry` cũng drop chuỗi rỗng khỏi `name_variants`.)

### WB-4 — MAJOR (thực chất layout)
- **File:** `frontend/src/components/WorldBuilding.tsx:477-486`
- **Problem:** Tab Quan hệ CRUD đúng, nhưng `{r.note && <span>}` đặt SAU nút xoá (`ml-auto`) → khi có note nó render bên phải dấu ✕, vỡ layout.
- **Fix:** Chuyển phần tử `{r.note && <span...>}` lên TRƯỚC `<button>` xoá (trên dòng 484).

### WB-5 — MINOR
- **File:** `backend/api/knowledge.py:479-491` (`update_world_notes`)
- **Problem:** Ghi `world_notes.md` nhưng không `VersionTracker.increment(...)`. World notes được inject vào context dịch → cache context không invalidate, notes cũ bị inject.
- **Fix:** Sau khi ghi file, `from memory import VersionTracker; VersionTracker(Path(project["root_path"])).increment("style")` (hoặc thêm key `"world_notes"` vào VersionTracker + `KnowledgeVersions`). Chọn key mà context builder thực sự đọc.

### WB-6 — MINOR
- Gộp xử lý chung với WB-2 (tách hàng wiki khỏi tab Thuật ngữ hoặc gắn badge read-only).

---

## [4] First-Run Onboarding

> Wizard đã mount + trigger đúng (localStorage `mayachan_onboarded`). Cloud/Advanced **save** đúng. Nhưng: Test connection báo ngược (ONB-1), cài engine hỏng hoàn toàn (ONB-2), `/llamacpp/status` sai shape (ONB-3).

### ONB-1 ✅ (Opus verified) — MAJOR
- **File:** `frontend/src/components/FirstRunWizard.tsx:112-114, 245-247`
- **Problem:** `handleTestCloud`/`handleAdvTest` check `r.status === 'connected' || r.status === 'online'`. Nhưng `POST /ai/test-config` (director.py:307-312) chỉ trả `status: "ready"|"disconnected"` + field bool `connected`. Test thành công luôn rơi vào nhánh lỗi (hiện `cloudError="ready"`).
- **Fix:** Dùng field bool `connected`: `const ok = r.connected === true; setCloudStatus(ok ? 'ok' : 'error'); if(!ok) setCloudError(r.status || 'Connection failed')`. Làm tương tự cho advanced (`advStatus`/`advError`).

### ONB-2 ✅ (Opus verified) — CRITICAL
- **File:** `backend/api/router.py:309-316` (dùng bởi FirstRunWizard handleInstall/handleAdvInstall)
- **Problem:** `LlamaCppInstallRequest.variant` là `str` (models.py:227). Endpoint `variant = data.variant` (vd `"cpu"`) rồi `install_llama(variant)`; nhưng `llamacpp_installer.install()` kỳ vọng enum `CudaVariant` và gọi `variant.value` → `str` không có `.value` → `AttributeError` (không bị `try/except ValueError` bắt — đó là dead code) → mọi click cài = HTTP 500.
- **Fix:** Ép enum trước khi gọi:
```python
from orchestration.llamacpp_installer import install as install_llama, CudaVariant
try:
    variant = CudaVariant(data.variant)
except ValueError:
    raise HTTPException(status_code=400, detail=f"Invalid variant: {data.variant}. Use: cpu, cu121, cu124, cu126, rocm")
result = await install_llama(variant)
```
Giữ nguyên xử lý `if not result["success"]` phía dưới.

### ONB-3 — MAJOR
- **File:** `backend/api/router.py:322-329` (vs type `LlamaCppStatus` api.ts:645-649)
- **Problem:** Endpoint trả `{"installed", "package"}` nhưng frontend kỳ vọng `{installed, version, variants}`. `AiSettingsDialog.tsx:221` chạy `Object.entries(llamaStatus.variants)` khi chưa cài → `variants` undefined → TypeError (vỡ panel). Thêm nữa import `from llama_cpp import llm` (line 326) sai symbol → false-negative.
- **Fix:** Trả đúng shape:
```python
@api_router.get("/llamacpp/status")
async def llamacpp_status():
    from orchestration.llamacpp_installer import is_installed, get_version, CUDA_LABELS
    return {"installed": is_installed(), "version": get_version(),
            "variants": {v.value: lbl for v, lbl in CUDA_LABELS.items()}}
```

### ONB-4 — MINOR
- **File:** `frontend/src/components/FirstRunWizard.tsx:194`
- **Problem:** `handleSaveLocal` fallback `modelName = ... || 'qwen2.5-0.5b'` và `ggufPath` fallback `''`. Nếu chưa chọn/chưa tải model, lưu config `provider:'llamacpp'` với `gguf_path` rỗng → provider raise `ValueError("gguf_path required")` lúc dùng, mà onboarding vẫn gọi `onComplete()` như thành công.
- **Fix:** Guard: nếu `!ggufPath` → `setLocalError('Download or select a GGUF model first'); return;` trước khi `updateGlobalAiConfig`/`onComplete`.

### ONB-5 — INFO
- Variant `cu121` hợp lệ nhưng không có nút (Local liệt kê `cpu/cu124/cu126/rocm`). Chỉ là gap UX; bổ sung nếu muốn.

---

## [6] Chapter Workspace

> ChapterWorkspace mount + nav + router đúng. Nhưng sửa/ghép bản dịch sai index (CW-1, CW-2 — critical), backend index theo vị trí (CW-3), find-replace không ghi source/bump version (CW-4).

### CW-1 — CRITICAL
- **File:** `frontend/src/components/ChapterWorkspace.tsx:152-178` (`handleEdit`)
- **Problem:** `itemIndex` là vị trí dòng trong mảng phẳng của **chương hiện tại**, nhưng logic save duyệt mọi chunk của **toàn file** từ `globalIdx=0` rồi dừng khi `globalIdx === itemIndex`. Với mọi chương không bắt đầu từ chunk đầu file (tức mọi chương trừ chương 1), edit ghi vào câu khác hoàn toàn.
- **Fix:** Dựng map global từ chunk list của chính chương: khi build `chunkItems` trong `loadChapterDetail`, push song song `itemCoords` `{chunk_index: chunk.chunk_index, item_index: ii}`. Trong `handleEdit`: `const coord = itemCoords[itemIndex]; updateChunkItems(project.id, activeFileId, [{chunk_index: coord.chunk_index, item_index: coord.item_index, translation: value}])`. Bỏ hẳn `getChunks` re-fetch + vòng globalIdx.

### CW-2 — CRITICAL
- **File:** `frontend/src/components/ChapterWorkspace.tsx:132-141`
- **Problem:** `items` là mảng phẳng nối từ mọi chunk của chương, nhưng vòng merge ghi `tItems` (index `i` reset về 0 mỗi chunk) vào `items[i]` → bản dịch chunk 2,3,… đè lên dòng 0..n của chunk đầu; các dòng sau không có bản dịch. Hiển thị song ngữ lệch với chương nhiều chunk.
- **Fix:** Dùng offset: duyệt `chapter.chunk_indices` đúng thứ tự dựng `items`, `let offset=0`; mỗi `chunkIdx` lấy `srcLen` (số item chunk nguồn), ghi `items[offset+i] = {...items[offset+i], translation: tItems[i].translation}`, rồi `offset += srcLen`. (Tốt hơn: merge theo `item_index` ngay khi dựng `items`.)

### CW-3 — MAJOR
- **File:** `backend/api/translation.py:435-440` (`update_chunk_items`)
- **Problem:** `chunks_list[ci]` với `ci` = `chunk_index` của caller → chỉ đúng nếu chunk lưu dày & đúng thứ tự. Nếu lệch/có gap → sửa nhầm chunk. Phần sync `_translated.json` (451-471) lại match đúng `chunk_index` → 2 file phân kỳ.
- **Fix:** Tra theo chunk_index: `target = next((c for c in chunks_list if c.get("chunk_index")==ci), None); if target is None: continue; items = target.get("items", [])`.

### CW-4 — MAJOR
- **File:** `backend/api/chapter.py:108-168` (`replace_in_translation`)
- **Problem:** Find&Replace chỉ ghi `{file_id}_translated.json`, không đụng `source/{file_id}_chunks.json` (dù `scope:"source"/"both"`) và không bump session/version. → `scope:source/both` không sửa source thật; export đọc checkpoint có thể không thấy thay đổi.
- **Fix:** Với `scope` ∈ (`source`,`both`): load `source/{file_id}_chunks.json`, áp `.replace(find, replace)` lên mỗi `item["text"]` (match theo `chunk_index` như CW-3), ghi lại. Sau mọi ghi: đánh dấu session dirty/bump version (dùng path invalidate của consistency-apply) hoặc đảm bảo export đọc `_translated.json`.

### CW-5 — MAJOR
- **File:** `frontend/src/App.tsx:1119-1128` (commit 9cc2825 — word count khi dịch)
- **Problem:** Chỉ báo "words" cộng `item.text` (NGUỒN) chứ không phải `item.translation`; lại dùng `split(/\s+/)` → CJK (JA/KO/ZH) trả 1 cho cả câu → vô nghĩa.
- **Fix:** Đếm `item.translation`: `if(item.translation) count += ...`. Với target CJK nên đếm ký tự `[...item.translation].length`. Tối thiểu: đổi `item.text` → `item.translation`.

### CW-6 — MINOR
- **File:** `frontend/src/components/ChapterWorkspace.tsx:210-216`
- **Problem:** `fileSessions[0].id` sau filter không sort → lấy session cũ nhất, consistency chạy trên session cũ.
- **Fix:** Sort giảm dần theo timestamp trước khi lấy `[0]`: `fileSessions.sort((a,b)=>(b.created_at||0)-(a.created_at||0))` (đúng tên field `listSessions` trả về).

### CW-7 — MINOR
- **File:** `backend/api/chapter.py:148-160`
- **Problem:** `res.count` = số ITEM đổi, không phải số lần thay → toast "N occurrence(s) replaced" gây hiểu nhầm. `replace` mặc định `""` = xoá ngầm không xác nhận.
- **Fix:** Đếm số lần thật (`old.count(find)` cộng dồn) hoặc đổi nhãn "N segment(s) updated". (Tuỳ chọn: confirm khi replace rỗng.)

---

## [9] PDF Import

> Routing backend đúng (`.pdf` trong `PARSERS`, dispatch `from_txt`, base64 tới backend OK, `PyPDF2==3.0.1` khai báo). Vấn đề: picker thiếu pdf (PDF-1), heuristic độ dài cắt nội dung CJK (PDF-2).

### PDF-1 ✅ (Opus verified) — CRITICAL
- **File:** `frontend/electron/main.cjs:49`
- **Problem:** Nút Import chính (`handleImport`) → dialog Electron filter `['epub','docx','txt','srt','ass','ssa','vtt','md']`, **không có `pdf`** → PDF bị xám, không chọn được. Toàn bộ pipeline PDF không tới được từ luồng chính.
- **Fix:** Thêm `'pdf'`: `{ name: 'Supported Files', extensions: ['epub','docx','pdf','txt','srt','ass','ssa','vtt','md'] },`

### PDF-2 — MAJOR
- **File:** `backend/parser/pdf_parser.py:52,59`
- **Problem:** (1) Line 59 bỏ mọi đoạn `< 15` ký tự → câu/thoại tiếng Nhật ngắn bị xoá ngầm. (2) Merge wrap (line 52) dựa dấu câu Latin; tuple `endswith` có `"」"` lặp và thiếu `"。""！""？"` → ranh giới đoạn CJK sai. TxtParser dùng ngưỡng `>=10` không merge → PDF mất nội dung mà TXT giữ.
- **Fix:** (a) Hạ ngưỡng line 59 còn `>= 5` (hoặc bỏ filter global). (b) Line 52 thêm terminator CJK & bỏ trùng: `not para.rstrip().endswith((".","!","?",'"',"」","。","！","？",")","]"))`. Cân nhắc chỉ chạy merge khi đoạn KHÔNG chứa ký tự CJK.

### PDF-3 — MINOR
- **File:** `backend/parser/pdf_parser.py:10` + `requirements.txt`
- **Problem:** PyPDF2 3.0.x là bản cuối (đã đổi tên thành `pypdf`), deprecated. Chạy được nhưng tech-debt.
- **Fix (tuỳ chọn):** Đổi sang `pypdf==4.x`, `import pypdf`, `pypdf.PdfReader(...)`. Giữ PyPDF2 cũng được — không bắt buộc.

### PDF-4 — MINOR
- **File:** `backend/parser/pdf_parser.py:41-70`
- **Problem:** PDF scan/ảnh → `extract_text()` rỗng mọi trang → `paragraphs=[]` → import "thành công" với 0 chunk, không báo cần OCR.
- **Fix:** Sau line 59: `if not paragraphs: logger.warning("No extractable text in PDF (possibly scanned): %s", file_path)`; tuỳ chọn trả `"warning":"no_text_extracted"` để frontend toast.

---

## [3] Project Tags & Newsfeed

> **TAG-1 đã được người review (Opus) sửa rồi — KHÔNG cần Kimi làm.** Còn TAG-2, TAG-3.

### TAG-1 — ✅ ĐÃ FIX (Opus), để tham khảo
- `ProjectFeed.tsx` từng mồ côi (không mount). Đã: thêm `'feed'` vào `ViewId`; import + mount `<ProjectFeed/>` trong App.tsx (view `feed` + thay màn welcome khi chưa có project); thêm nav "Trang chủ" (`t('feed.title')`); đổi icon Dashboard → `FolderOpen`. tsc exit 0.

### TAG-2 — MAJOR
- **File:** `backend/orchestration/project_manager.py` (`get_project_summary`)
- **Problem:** Đếm glossary từ `memory/glossary.md` (`content.count("- **")`) và characters từ `memory/characters.md` (header `## `). Hệ v0.2 đã chuyển dữ liệu sang `knowledge/dictionary` + `knowledge/wiki` → số "thuật ngữ/nhân vật" trên card feed **gần như luôn = 0** dù có dữ liệu.
- **Fix:** Đọc từ nguồn v0.2: đếm entry trong `knowledge/dictionary/*.json` (dùng `DictionaryManager` hoặc đọc file count) và `knowledge/wiki/character*` (dùng `WikiManager.list_entries('character')`). Fallback về memory/*.md nếu knowledge chưa có. Trả `glossary_terms`/`characters` đúng nguồn.

### TAG-3 — MINOR
- **File:** `frontend/src/components/ProjectDialog.tsx:135` (`handlePickCover`) + `frontend/electron/main.cjs:48-50`
- **Problem:** Cover picker dùng chung `openFileDialog` (filter mặc định epub/docx/…); chọn ảnh phải đổi sang "All Files".
- **Fix:** Tách filter ảnh cho cover. Đơn giản: thêm tham số `filters` tuỳ chọn cho `openFileDialog` (adapter + electron `dialog:selectFile` + web input `accept`), khi pick cover truyền `[{name:'Images', extensions:['jpg','jpeg','png','webp','gif']}]`. Hoặc tối thiểu thêm nhóm filter "Images" vào danh sách dialog chung.

---

## ✅ Self-check bắt buộc trước khi Kimi báo xong
1. Backend chạy `python scripts/test_batch_api.py` (và các test khác nếu thêm) không lỗi import.
2. Frontend `npx tsc --noEmit` exit 0.
3. Với mỗi feature đã sửa: grep xác nhận component mount + state có reader/setter + API client khớp route.
4. Đi tay đúng đường: Onboarding → cài engine không 500; World/Thuật ngữ → sửa term lưu được; Chapter → sửa câu chương 2+ lưu đúng câu; Usage → panel hiện số sau 1 lần dịch; PDF → chọn được file .pdf.
5. **KHÔNG commit** file rác `.tmp_sb.py`/`.tmp_ts.py`/`.tmp_vi.py`, `*.pyc`, `data/*.db*`, `data/usage.jsonl`.
