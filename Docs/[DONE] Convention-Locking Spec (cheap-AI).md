# Implementation Spec — Convention-Locking (Part 2) (giao cho AI giá rẻ)

> **Spec để 1 AI khác implement.** Làm trên **nhánh riêng** (`feat/conventions`, nhánh từ `main`),
> tự test theo §6, rồi để người review. **Bám đúng tên file/hàm/shape — đừng tự đổi kiến trúc.**
> Đây là phần **(2)** trong `Docs/Translation Roadmap.md §A` (đi đôi với (3) Humanizer đã làm).

## 0. Vấn đề & mục tiêu
Bản dịch đúng nghĩa nhưng sai **quy ước xưng hô riêng của tác phẩm**. Ví dụ thật:
- "ngài" mà bộ này phải gọi **"Người"** (đại từ/cách xưng hô — KHÔNG phải 1 từ nguồn cố định).
- "Master Weng → **sư phụ Weng**" (cái này là **term mapping**, đã làm được bằng `add_term`+`lock_term`).

→ Cần cơ chế cho người dùng (qua **Console** chat) **chốt quy ước xưng hô/đại từ** dạng RULE,
lưu thành tri thức, và **luôn được bơm vào prompt** của Translator + Humanizer.

**Phân biệt quan trọng (ghi vào mô tả action):**
- **Term mapping** ("X → Y") → dùng action có sẵn `add_term` + `lock_term`. KHÔNG làm lại.
- **Rule/quy ước** ("gọi vua là Người", "thái giám tự xưng 'nô tài'") → **việc của spec này**: `set_convention`.

## 1. Quy tắc vàng
- **Reuse tối đa:** quy ước = **style lesson** (đã có `StyleManager.add_lesson` + compiler đã inject).
  Việc chính là: cho Console **thêm/sửa/xóa** lesson loại "convention" + cho prompt **nhấn mạnh** chúng.
- Additive, không phá luồng cũ. Không refactor linh tinh.

## 2. Hạ tầng đang có (đọc trước, PHẢI tái dùng)
- `backend/knowledge/style.py`:
  - `add_lesson(category, content, source="", scope_lang="", scope_genre="")` → append vào `self._style["learned_lessons"]`.
    **Hiện lesson KHÔNG có `id`, và KHÔNG có hàm remove/list.** → §3 sẽ thêm.
  - `get_lessons_for_prompt(max_lessons=10, scope_lang="", scope_genre="")` → format lessons (lọc theo scope) cho prompt.
  - `get_honorific_rule()`, `get_for_prompt()`.
- `backend/knowledge/knowledge_compiler.py` (~dòng 185): **đã** gọi `get_lessons_for_prompt(scope_lang, scope_genre)`
  và nối vào context → Translator + Humanizer đều nhận. (Humanizer dùng `build_for_prompt`.)
- `backend/console/actions.py`: `ActionRegistry` với `ACTION_SCHEMA` (dict) + handler `_a_<name>` + `execute()` + `undo()` + `ChangeLog`.
  Actions hiện có: add_term/edit_term/lock_term/confirm_term/delete_term/set_style/ask_director + read.
  - `undo()` hiện xử lý `target in {"dictionary","style"}`. Sẽ thêm nhánh `"style_lesson"`.
- `backend/console/changelog.py`: `ChangeLog.append(action, target, key, before, after, reversible, summary)` + `get`/`mark_undone`.

## 3. Thay đổi cần làm

### 3a. `knowledge/style.py` — lesson có id + list + remove
- Trong `add_lesson`: gán `lesson["id"] = uuid.uuid4().hex[:12]`; **trả về `lesson`** (hiện đang không trả gì).
- Thêm `get_lessons(category: str | None = None) -> list[dict]`: trả `learned_lessons` (lọc theo category nếu có).
- Thêm `remove_lesson(lesson_id: str) -> dict | None`: xóa khỏi `learned_lessons`, trả lesson đã xóa (None nếu không thấy), rồi `_save()`.
- **Đảm bảo lesson scope rỗng = LUÔN inject:** kiểm tra `get_lessons_for_prompt` — nếu một lesson có
  `scope_lang==""`/`scope_genre==""` thì phải khớp MỌI query (global). Nếu code hiện chưa vậy, sửa điều kiện lọc cho đúng
  (rỗng = match-all). Conventions sẽ lưu scope rỗng để luôn áp.

### 3b. `console/actions.py` — 3 action mới
Thêm vào `ACTION_SCHEMA`:
```
"set_convention":   {"params": ["rule"],        "destructive": False, "desc": "Lock a work-specific address/pronoun RULE (e.g. 'address the emperor as Người, not ngài'). For term X→Y mappings use add_term instead."},
"list_conventions": {"params": [],              "destructive": False, "desc": "List locked address/pronoun conventions"},
"remove_convention":{"params": ["id"],          "destructive": True,  "desc": "Remove a convention by id"},
```
Handlers (`self.style = StyleManager(root)` đã có trong `ActionRegistry.__init__`):
- `_a_set_convention(p)`: `rule=p["rule"].strip()`; nếu rỗng → `{"ok":False,...}`.
  `lesson = self.style.add_lesson(category="convention", content=rule, source="console")` (scope rỗng = global).
  Log: `self.log.append("set_convention", target="style_lesson", key=lesson["id"], before=None, after=lesson, summary=f"Chốt quy ước: {rule[:50]}")`.
  Return `{"ok":True, "message": f"Đã chốt quy ước: {rule}", "action_id": <log id>}`.
- `_a_list_conventions(p)`: `items = self.style.get_lessons(category="convention")`;
  return `{"ok":True, "message": f"{len(items)} quy ước.", "data": [{"id":l["id"],"content":l["content"]} for l in items]}`.
- `_a_remove_convention(p)`: `lesson = self.style.remove_lesson(p["id"])`; nếu None → `{"ok":False,...}`.
  Log `before=lesson, after=None, target="style_lesson", key=p["id"]`. Return ok + action_id.
- **`undo()`**: thêm nhánh `elif target == "style_lesson":`
  - nếu `before is None and after is not None` (was set_convention) → `self.style.remove_lesson(key)`.
  - nếu `after is None and before is not None` (was remove_convention) → `self.style.add_lesson(category=before.get("category","convention"), content=before["content"], source=before.get("source",""))` (chấp nhận id mới).

### 3c. Nhấn mạnh trong prompt (để model THỰC SỰ theo)
- Trong `style.py::get_lessons_for_prompt`: đưa lessons `category=="convention"` **lên đầu** và gắn nhãn rõ:
  ví dụ tiêu đề khối `## Address & Naming Conventions (MUST follow exactly)` cho nhóm convention,
  còn lại giữ nhãn lessons cũ. Conventions phải nổi bật hơn lesson thường.
- **Không cần sửa** translator/humanizer prompt — chúng đã nhận context (gồm lessons) từ compiler.
  Chỉ cần conventions xuất hiện rõ trong chuỗi lessons đó.

### 3d. Frontend — KHÔNG cần đổi gì
Console đã generic (assistant tự chọn action từ schema). Người dùng gõ "luôn gọi vua là Người"
→ assistant chọn `set_convention`. (Tùy chọn nhỏ: cập nhật câu chào trong `ConsolePanel.tsx` thêm ví dụ
"luôn gọi vua là Người" — không bắt buộc.)

## 4. Nhánh & commit
- `git checkout -b feat/conventions` (từ `main`). Commit nhỏ, message rõ. Không commit `*.pyc`, `data/*.db*`.

## 5. Cách hoạt động sau khi xong (để hiểu mục tiêu)
Người dùng (Console): *"từ giờ gọi hoàng đế là Người, đừng dùng ngài"* → `set_convention` → lesson global
→ compiler bơm vào prompt mọi chunk → **Translator** dịch theo + **Humanizer** (3) áp lại nhất quán toàn bộ
(kể cả phần đầu). Term-mapping ("Master Weng → sư phụ Weng") vẫn dùng `add_term`+`lock_term` như cũ.

## 6. Tự kiểm tra TRƯỚC khi báo xong
- `cd backend && python -c "import api.router; print('ok')"` → không lỗi.
- **Smoke test offline** (không gọi API thật):
  ```
  từ knowledge.style import StyleManager
  sm = StyleManager(tmp_root)
  l = sm.add_lesson(category="convention", content="Address the emperor as 'Người', not 'ngài'.", source="console")
  assert l and l.get("id")                          # add_lesson trả lesson có id
  assert sm.get_lessons(category="convention")      # list được
  prompt = sm.get_lessons_for_prompt(scope_lang="zh→vi", scope_genre="palace")
  assert "Người" in prompt and "MUST follow" in prompt   # convention scope rỗng VẪN inject + có nhãn nhấn mạnh
  assert sm.remove_lesson(l["id"]) and not sm.get_lessons(category="convention")  # remove được
  ```
- **Console end-to-end (fake provider):** giống smoke test Console cũ — monkeypatch
  `director.ai_provider.create_provider_from_role`, cho assistant trả
  `{"action":"set_convention","params":{"rule":"gọi vua là Người"},"reply":"ok"}` → `ConsoleService.chat`
  phải execute + trả `action_id`; `list_conventions` thấy 1; `undo(action_id)` → còn 0.
- `cd frontend && npx tsc --noEmit` → exit 0 (nếu có sửa ConsolePanel).

## 7. Acceptance criteria
- [ ] `add_lesson` trả lesson có `id`; có `get_lessons` + `remove_lesson`.
- [ ] Lesson scope rỗng **luôn** xuất hiện trong `get_lessons_for_prompt` (mọi scope query).
- [ ] Convention được gắn nhãn "MUST follow" và đứng đầu khối lessons.
- [ ] Console: `set_convention` / `list_conventions` / `remove_convention` chạy; `undo` hoàn tác đúng (target `style_lesson`).
- [ ] `import api.router` OK; `tsc --noEmit` sạch; smoke tests §6 pass.

## 8. CẠM BẪY (đọc kỹ)
- ⚠️ **Đừng làm lại term-mapping.** "X→Y" đã có `add_term`/`lock_term`. Spec này chỉ lo RULE.
- ⚠️ `add_lesson` hiện **không trả gì** → phải sửa để **trả lesson** (cần id cho log/undo).
- ⚠️ Conventions phải lưu **scope rỗng (global)** để luôn áp — và `get_lessons_for_prompt` phải coi rỗng = match-all.
- ⚠️ `undo()` trong `actions.py` hiện chỉ xử lý `dictionary`/`style` → **thêm nhánh `style_lesson`**, nếu không Undo sẽ báo "không hỗ trợ".
- ⚠️ Không cần sửa prompt của translator/humanizer — chúng đã nhận lessons qua compiler. Chỉ cần nhấn mạnh trong `get_lessons_for_prompt`.
- ⚠️ Không commit `*.pyc` / `data/*.db*`.
