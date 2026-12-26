# Implementation Spec — Pronoun / Convention TIMELINE (cheap-AI)

> Nhánh riêng `feat/pronoun-timeline` (từ `main`). Self-test §6, rồi người review. Bám đúng tên file/field.
> Mở rộng **conventions** (đã có) để xưng hô **đổi theo dòng truyện** (vd ch.1–30 gọi "cô", ch.31+ gọi "em").
> Đây là tính năng đối thủ (MCAI) có, ta chưa.

## 0. Quy tắc vàng
- **Additive.** Convention KHÔNG có chương = global (hành vi cũ giữ nguyên). Default không đổi.
- Không commit `*.pyc`/`data/*.db*`.

## 1. Hiện trạng (đã verify)
- `backend/memory/style.py`:
  - `add_lesson(category, content, source="", scope_lang="", scope_genre="")` → append vào `learned_lessons[]` (mỗi lesson có `id`, `category`, `content`, `scope_lang`, `scope_genre`).
  - `get_lessons_for_prompt(max_lessons=10, scope_lang="", scope_genre="")` → lọc theo scope, conventions (`category=="convention"`) đứng đầu với nhãn "MUST follow".
- `backend/console/actions.py`: `set_convention(rule)` → `add_lesson(category="convention", content=rule)` (scope rỗng = global). Có `validate_params` theo `ACTION_SCHEMA`.
- `backend/knowledge/knowledge_compiler.py`: `build_for_prompt(chunk_text, chunk_id)` gọi `style.get_lessons_for_prompt(scope_lang, scope_genre)` (KHÔNG truyền chương).
- `backend/translation/translation_loop.py`: gọi `compiler.build_for_prompt(chunk_text, chunk_id)` mỗi chunk. Chunk **novel** có chương ở `chunk["context"]["chapter"]` hoặc `item["chapter"]` (xem `parser/chunk_builder.py`); subtitle thì không có chương.

## 2. B1 — Lesson mang phạm vi chương (style.py)
- `add_lesson(...)` thêm param: `scope_chapter_from: int = 0, scope_chapter_to: int = 0` (0 = mở/không giới hạn). Lưu vào lesson dict.
- `get_lessons_for_prompt(...)` thêm param `current_chapter: int = 0`. Trong `matches_scope`, thêm điều kiện chương:
  ```python
  cf = lesson.get("scope_chapter_from", 0)
  ct = lesson.get("scope_chapter_to", 0)
  # current_chapter=0 (không biết) → bỏ qua filter chương (match tất, an toàn)
  chapter_ok = (current_chapter <= 0) or (
      (cf <= 0 or current_chapter >= cf) and (ct <= 0 or current_chapter <= ct)
  )
  return lang_match and genre_match and chapter_ok
  ```
- Khi render convention có phạm vi chương, gắn nhãn rõ: `- {content} (ch.{cf}–{ct or '∞'})` để model hiểu ngữ cảnh.
- `remove_lesson`/`get_lessons` giữ nguyên.

## 3. B2 — Compiler nhận chương hiện tại
- `knowledge_compiler.py`: `build_for_prompt(chunk_text, chunk_id, current_chapter: int = 0)` (thêm param, default 0 = cũ). Truyền `current_chapter` xuống `get_lessons_for_prompt`.
- `build(...)` tương tự nếu cần (nơi gọi get_lessons).

## 4. B3 — Loop truyền chương của chunk
- `translation/translation_loop.py`: khi build context cho chunk, suy ra chương:
  ```python
  ch_no = _chunk_chapter(chunk)   # helper mới
  context, meta = self.compiler.build_for_prompt(chunk_text, cid, current_chapter=ch_no)
  ```
- Helper `_chunk_chapter(chunk) -> int`:
  - Novel: lấy `chunk.get("context",{}).get("chapter")` — nếu là số/parse được → int. Nếu chương là chuỗi tên ("Chương 12", "Chapter 12") → regex lấy số.
  - Nếu không có chương (subtitle / không parse được) → trả **chunk_index+1** làm "vị trí" tạm (để timeline theo tiến độ vẫn dùng được). Nếu không có index → 0.
- Humanizer (`humanizer/humanizer.py`) cũng nên truyền `current_chapter` khi gọi `build_for_prompt` (đã có chunk → suy ra tương tự). Nếu phức tạp, để 0 (vẫn match all) — KHÔNG bắt buộc trong bản đầu, nhưng nên.

## 5. B4 — Console set_convention nhận phạm vi chương
- `console/actions.py` `ACTION_SCHEMA["set_convention"].params` thêm:
  ```
  "from_chapter": {"type":"integer","required":False,"desc":"Apply from this chapter (optional)"},
  "to_chapter":   {"type":"integer","required":False,"desc":"Apply until this chapter (optional)"},
  ```
  desc của action: nêu ví dụ "from chapter 31 onward, MC calls her 'em'".
- `_a_set_convention`: đọc `from_chapter/to_chapter` (mặc định 0), truyền vào `add_lesson(..., scope_chapter_from=..., scope_chapter_to=...)`.
- `_a_list_conventions`: hiển thị kèm phạm vi chương nếu có.
- Undo (`style_lesson`) giữ nguyên — `add_lesson` round-trip cần truyền lại scope_chapter_* khi restore (cập nhật nhánh undo re-add để gồm 2 field này).

## 6. Tự kiểm tra
- `python -c "import api.router; print('ok')"`.
- **StyleManager timeline:**
  ```python
  sm.add_lesson(category="convention", content="A calls B 'cô'", scope_chapter_from=1, scope_chapter_to=30)
  sm.add_lesson(category="convention", content="A calls B 'em'", scope_chapter_from=31)
  p10 = sm.get_lessons_for_prompt(current_chapter=10);  assert "'cô'" in p10 and "'em'" not in p10
  p40 = sm.get_lessons_for_prompt(current_chapter=40);  assert "'em'" in p40 and "'cô'" not in p40
  p0  = sm.get_lessons_for_prompt(current_chapter=0);   assert "'cô'" in p0 and "'em'" in p0   # 0 = match all
  ```
- **Console:** chat giả lập `set_convention {rule, from_chapter:31}` → execute ok; lesson có scope_chapter_from=31; undo → xóa.
- `tsc --noEmit` nếu đụng frontend (UI optional — có thể chỉ backend + Console).

## 7. Acceptance
- [ ] Lesson có scope_chapter_from/to; get_lessons_for_prompt lọc đúng theo current_chapter (0=match all).
- [ ] Compiler + loop truyền đúng chương của chunk (novel parse số chương; fallback chunk_index).
- [ ] set_convention nhận from/to chapter; undo round-trip giữ scope chương.
- [ ] Default (không phạm vi) = hành vi cũ.

## 8. CẠM BẪY
- ⚠️ `current_chapter=0` (không biết) PHẢI = match tất (đừng vô tình ẩn hết convention khi không parse được chương).
- ⚠️ Parse tên chương đa dạng ("Chương 12"/"Chapter 12"/"第12章") → regex lấy số đầu tiên; fail thì fallback index, ĐỪNG crash.
- ⚠️ Cập nhật undo re-add để gồm scope_chapter_* (kẻo undo làm mất phạm vi).
- ⚠️ Giữ convention global (scope chương rỗng) vẫn luôn áp.
