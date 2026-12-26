# Implementation Spec — Humanizer Pass (giao cho AI giá rẻ)

> **Đây là spec để 1 AI khác implement.** Làm trên **nhánh riêng** (`feat/humanizer`), tự test theo §7,
> rồi để người review. **Bám đúng tên file/hàm/shape dưới đây — đừng tự đổi kiến trúc.**
> Bối cảnh đầy đủ: xem `Docs/Translation Roadmap.md` §A (mục "2 + 3"). Spec này làm phần **(3) Humanizer**
> (đã gộp luôn việc "duyệt lại phần đầu truyện với knowledge đã đầy").

## 0. Quy tắc vàng
- **KHÔNG đụng logic dịch hiện có.** Chỉ THÊM một pass biên tập chạy SAU khi đã dịch.
- **Additive + optional**: mặc định TẮT (`enable_humanize=False`) → luồng hiện tại không đổi.
- **Không refactor linh tinh.** Chỉ tạo/sửa đúng các file ở §3–§5.

## 1. Humanizer là gì
Một **lượt biên tập có ngữ cảnh** trên bản dịch nháp: làm văn **tự nhiên hơn, đỡ sượng**, **áp quy ước xưng hô**
(từ glossary/locked terms + style lessons), giữ **mạch** giữa các câu — **KHÔNG đổi nghĩa, KHÔNG đổi số dòng**.
Vì chạy SAU khi knowledge đã đầy → tự động "sửa lại phần đầu" (vốn dịch lúc tri thức còn nghèo).

## 2. Dữ liệu & hạ tầng có sẵn (PHẢI tái dùng, không viết lại)
- **File output bản dịch:** `<project_root>/translated/<file_id>_translated.json`
  = **list các chunk**; mỗi chunk: `{ "id", "items": [...], "translated": true, ... }`.
  Mỗi **item**: `{ "text": <nguồn>, "translation": <bản nháp VI>, ... }` (phụ đề còn có `start/end/speaker`).
  → Humanizer **đọc file này, sửa `item["translation"]`, ghi lại CÙNG cấu trúc**.
- **Provider AI:** `from director.ai_provider import create_provider_from_role` →
  `create_provider_from_role(ai_config.get_role_config("translator"))`. Gọi `await provider.generate(system_prompt, user_prompt, temperature=0.6, max_tokens=...)`.
- **Quy ước/knowledge cho prompt:** dùng `KnowledgeCompiler(project_root, target_lang=..., content_type=...)`
  rồi `compiler.build_for_prompt(chunk_text, chunk_id)` → trả `(context, metadata)`. Cũng có
  `compiler.style.get_honorific_rule()` và locked terms qua `compiler.dictionary.get_locked()`.
- **AiConfig:** `from director.ai_provider import AiConfig`; load từ `config.json` `ai` (xem `api/translation.py::_load_ai_config`).
- **Parse JSON từ model:** bắt chước `translator/translator_ai.py::_parse_batch_response` (model hay bọc ```json).

## 3. Tạo module mới `backend/humanizer/`

**`backend/humanizer/__init__.py`**
```python
from .humanizer import Humanizer
__all__ = ["Humanizer"]
```

**`backend/humanizer/humanizer.py`** — class `Humanizer`:
```python
class Humanizer:
    def __init__(self, project_root: Path, ai_config, target_lang: str = "vi", content_type: str = "novel"):
        # import orchestration/knowledge AFTER (giống TranslationLoop) để tránh circular import
        ...
        self.provider = create_provider_from_role(ai_config.get_role_config("translator"))
        self.compiler = KnowledgeCompiler(project_root, target_lang=target_lang, content_type=content_type)

    async def humanize_file(self, file_id: str) -> dict:
        # 1. đọc translated/<file_id>_translated.json (list chunk). Nếu không có → return {"ok": False, ...}
        # 2. với mỗi chunk có translated=True và có items:
        #     - lấy source_items = [it["text"]], draft_items = [it["translation"]]
        #     - chunk_text = " ".join(source_items); context,_ = self.compiler.build_for_prompt(chunk_text, chunk["id"])
        #     - locked = self.compiler.dictionary.get_locked()  # phải giữ nguyên
        #     - gọi self._humanize_chunk(source_items, draft_items, context, locked, honorific)
        #       → trả list VI mới, ĐÚNG số item
        #     - gán lại it["translation"] = new[i]; chunk["humanized"]=True
        # 3. ghi lại file (cùng path, cùng cấu trúc, json indent=2, ensure_ascii=False)
        # 4. return {"ok": True, "chunks": n, "items": m}

    async def _humanize_chunk(self, source_items, draft_items, context, locked, honorific) -> list[str]:
        # build prompt (xem §4), gọi provider.generate, parse JSON array,
        # map theo index; THIẾU item nào thì giữ nguyên draft_items[i] (an toàn).
```

**Bắt buộc — giữ số item 1:1** (phụ đề lệ thuộc timing): output phải có đúng `len(draft_items)` phần tử,
map theo `i`. Item nào model bỏ sót → **giữ nguyên bản nháp** (đừng để rỗng).

## 4. Prompt cho `_humanize_chunk`

**System:**
```
You are a literary editor polishing a draft {target_lang} translation. You do NOT translate from
scratch — you REVISE the given draft to read naturally, like a native {target_lang} novelist wrote it.

Rules:
- Keep the MEANING identical. Do not add or remove information.
- Improve fluency: fix stiff/"translationese" phrasing, awkward word order, unnatural rhythm.
- Apply the address/pronoun conventions and locked glossary below CONSISTENTLY.
- LOCKED terms must appear EXACTLY as given — never change them.
- Return EXACTLY one revised line per input line, same order. Do NOT merge or split lines
  (subtitle timing depends on it).
- Output ONLY a JSON array: [{{"i":0,"translation":"..."}}] — no markdown, no notes.

## Conventions / Glossary / Style
{context}
Honorifics: {honorific}
LOCKED terms (keep verbatim): {locked_terms}
```
**User:** JSON các dòng cần sửa, kèm nguồn để giữ nghĩa:
```
[{"i":0,"source":"<text>","draft":"<translation>"}, ...]
```
`temperature=0.6`, `max_tokens` ≈ `tổng_độ_dài_draft * 4 + 512`.

## 5. Nối vào hệ thống

1. **`backend/api/models.py`** — `TranslationStartRequest`: thêm `enable_humanize: bool = False`.
2. **`backend/api/translation.py`** — trong `run_translation` (sau khối **consistency**, trước khi set
   `status="completed"`): nếu `data.enable_humanize` → set phase `"humanize"`, gọi
   `from humanizer import Humanizer; await Humanizer(root, _load_ai_config(root), target_lang, content_type).humanize_file(data.file_id)`.
   **Bọc try/except** + `logger.warning` (giống khối consistency) — humanize lỗi KHÔNG được làm hỏng cả task.
3. **Endpoint chạy riêng** (để re-run / chạy lại phần đầu): trong `backend/api/translation.py`:
   ```
   @router.post("/projects/{project_id}/humanize/run")   # body: {"file_id": ...}
   ```
   load project (như các endpoint khác), gọi `Humanizer(...).humanize_file(file_id)`, trả kết quả.
4. **Frontend (tối thiểu):**
   - `frontend/src/services/api.ts`: thêm `runHumanize(projectId, fileId)` (POST endpoint trên).
   - 1 nút **"Tinh chỉnh văn (Humanize)"** trong `TranslationView` (chạy sau khi dịch xong) gọi `runHumanize`
     rồi reload bản dịch. *(Toggle trong lúc Translate là tùy chọn; nút riêng là đủ cho bản đầu.)*
   - Dùng **token màu ngữ nghĩa** (`bg-accent`, `text-ink`, `border-line`…) — KHÔNG dùng `zinc/purple`.

## 6. Nhánh & commit
- `git checkout -b feat/humanizer` (nhánh từ `main`).
- Commit nhỏ, message rõ. **Không** commit `*.pyc`, `backend/data/*.db*`.

## 7. Tự kiểm tra TRƯỚC khi báo xong
- **Backend import:** `cd backend && python -c "import api.router; print('ok')"` → không lỗi.
- **Smoke test offline** (provider giả lập — bắt buộc, đừng gọi API thật):
  - Tạo project tạm + file `translated/<fid>_translated.json` mẫu (1 chunk, 2 item có `text`+`translation`).
  - Monkeypatch `director.ai_provider.create_provider_from_role` trả provider giả mà `generate` trả JSON array
    đúng số item (vd thêm tiền tố "★" vào mỗi translation).
  - Gọi `await Humanizer(root, AiConfig()).humanize_file(fid)` → kiểm tra: file vẫn hợp lệ, **đúng số item**,
    `translation` đã đổi, cấu trúc chunk giữ nguyên.
- **Frontend:** `cd frontend && npx tsc --noEmit` → exit 0.

## 8. Acceptance criteria
- [ ] `enable_humanize=False` → luồng dịch cũ KHÔNG đổi hành vi.
- [ ] Humanizer giữ **đúng số item** mỗi chunk; item model bỏ sót → giữ bản nháp.
- [ ] Không đổi **locked terms**.
- [ ] File `_translated.json` sau humanize vẫn đúng cấu trúc (list chunk, item có `text`+`translation`).
- [ ] Endpoint `/humanize/run` chạy độc lập được (re-run).
- [ ] `import api.router` OK; `tsc --noEmit` sạch.

## 9. CẠM BẪY (cheap AI hay sai — đọc kỹ)
- ⚠️ **Đừng đổi số dòng/item** (phụ đề vỡ timing). Map theo `i`, thiếu thì giữ nguyên.
- ⚠️ Dùng **role `"translator"`** (`get_role_config("translator")`), đừng hardcode provider/temperature riêng.
- ⚠️ **Circular import:** trong `__init__`, import `orchestration`/`knowledge` BÊN TRONG hàm hoặc sau cùng
  (xem `translation/translation_loop.py::__init__` làm mẫu).
- ⚠️ Output JSON model **hay bọc ```json** → parse phải bóc fence (xem `_parse_batch_response`).
- ⚠️ File `_translated.json` là **LIST CHUNK**, KHÔNG phải list item phẳng. Mỗi chunk có `items`.
- ⚠️ Ghi file: `json.dumps(..., ensure_ascii=False, indent=2)` (giữ tiếng Việt/Trung).
- ⚠️ Đừng đụng `translation_loop.py` / `consistency` / knowledge managers ngoài việc đọc.
