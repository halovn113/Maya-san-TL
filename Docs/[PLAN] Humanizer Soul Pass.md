# [PLAN] Humanizer Soul Pass — vi_rules tăng cường

**Status**: Ready for implementation
**Scope**: 1 file, 1 block thay text — thay nội dung `vi_rules` trong `_humanize_chunk`
**Target executor**: DeepSeek. Reviewer: Main.
**Prerequisite**: Batch 1-4 committed. 74-test harness green.

---

## 0. Context — đọc trước khi sửa

MUST read:

- `backend/humanizer/humanizer.py` — `_humanize_chunk` (line ~154), biến `vi_rules` (lines 175–206).
  - `vi_rules` là **chuỗi thường** (`"""..."""`), KHÔNG phải f-string.
  - Nó được `system_prompt += vi_rules` (line 206) — append sau custom_rule slot.
  - Slot `{vi_rules}` KHÔNG tồn tại trong f-string chính — vi_rules gán xong rồi `+=`, nên viết `{` bình thường trong vi_rules (không cần escape).
- Current vi_rules (lines 177–193): 6 dòng quy tắc cơ bản (bạn→đại từ, bị/được passive, câu ngắn gộp, Hán-Việt, tránh lặp từ đầu câu, flat dialogue tags).

Do NOT edit any other file. Do NOT read any other file.

---

## 1. Goals (acceptance — all must pass)

1. **vi_rules replacement**: Khối `vi_rules = """..."""` cũ (6 dòng) được thay bằng khối soul-pass mới (xem §3). Không thay đổi bất kỳ dòng nào khác trong file.
2. **Syntax clean**: `ast.parse` không lỗi sau khi sửa.
3. **74 tests still green**: `python -m pytest tests/ -q` — vẫn 74 passed (vi_rules là thay đổi prompt text, không ảnh hưởng test harness).
4. **git diff chỉ thấy vi_rules**: không có dòng nào thay đổi ngoài khối vi_rules (lines 175–193 xấp xỉ).

---

## 2. Hard prohibitions (FORBIDDEN)

- **DO NOT** sửa `_parse_humanize_response` (parser), `humanize_file`, `_humanize_chunk` signature, hay bất kỳ logic nào.
- **DO NOT** đổi temperature, max_tokens, hay bất kỳ tham số AI nào.
- **DO NOT** thêm pass thứ 3. Humanizer chỉ có 1 LLM pass.
- **DO NOT** thêm `{` `}` literal (ngoặc nhọn đơn) vào vi_rules — nếu cần ví dụ có ngoặc nhọn, bỏ hoặc dùng dạng khác. (Tuy nhiên `vi_rules` là chuỗi thường nên thực ra an toàn — để tránh nhầm, không đưa ví dụ có ngoặc nhọn vào.)
- **DO NOT** đụng `translator_ai.py`, `translation_loop.py`, hay file khác.
- **DO NOT** xóa các quy tắc "giữ nghĩa / 1:1 dòng / locked" đã có trong phần `Rules:` của `system_prompt` (nằm trên `vi_rules`). vi_rules chỉ là phần APPEND sau.
- **DO NOT** use `# type: ignore` / `# noqa`.

---

## 3. Task — thay nội dung `vi_rules`

**File**: `backend/humanizer/humanizer.py`
**Lines**: 175–193 (khối `vi_rules = ""\nif self._target_lang.lower() == "vi":\n    vi_rules = """..."""`)

### Current (thay thế toàn bộ khối này):

```python
        # Vietnamese polish rules (appended when target is Vietnamese)
        vi_rules = ""
        if self._target_lang.lower() == "vi":
            vi_rules = """
## Vietnamese Polish Rules
- If the translation uses "bạn" more than once per 200 words, replace with context-appropriate pronouns (anh/chị/cậu/ông/bà/em).
- Replace "được/bị" passive with active Vietnamese constructions where the emotion calls for it ("bị phá hủy" → "tan thành tro bụi").
- Merge short choppy sentences into flowing Vietnamese prose using commas and conjunctions.
- Elevate formal English vocabulary to Hán Việt equivalents where the register is literary ("eternal" → "vĩnh hằng", "solitude" → "tịch mịch").
- Ensure rhythm: avoid consecutive sentences starting with the same word.
- Flat dialogue tags ("anh ta nói") → expressive tags ("hắn cất giọng", "nàng buột miệng", "gã gằn từng chữ").
"""
```

### New (thay bằng):

```python
        # Vietnamese polish rules (appended when target is Vietnamese)
        vi_rules = ""
        if self._target_lang.lower() == "vi":
            vi_rules = """
## Vietnamese Polish — viết cho CÓ HỒN (giữ nguyên nghĩa)
Mục tiêu: bản dịch đọc như một nhà văn Việt viết, KHÔNG phải máy dịch. Chỉ đổi
CÁCH diễn đạt — TUYỆT ĐỐI không thêm/bớt tình tiết, hình ảnh, hay thông tin.

NHỊP ĐIỆU & CÂU:
- Biến đổi độ dài câu theo cảm xúc: cảnh hành động/căng → câu ngắn, dồn dập;
  cảnh tả/tình cảm → câu dài hơn, mềm mại. Tránh mọi câu dài đều đều một nhịp.
- KHÔNG để nhiều câu liền nhau mở đầu cùng một từ (vd loạt câu bắt đầu "Hắn…").
- Gộp ý vụn bằng dấu phẩy/liên từ cho trôi — NHƯNG nếu là phụ đề (1 dòng/câu)
  thì GIỮ ranh giới dòng, chỉ làm mượt trong từng dòng.

THẨM TỪ:
- Thay từ nhạt bằng từ Việt đắt hơn khi hợp cảnh ("nhìn" → "đăm đăm/liếc/trừng";
  "đi nhanh" → "lao/sải bước"). Không lạm dụng từ hoa mỹ tới mức sến.
- Bỏ calque dịch máy: "một cái gì đó", "được làm bởi", "bị bao phủ bởi" →
  cách nói Việt tự nhiên.
- Dùng Hán-Việt để nâng register ở cảnh trang trọng/cổ trang khi hợp ("vĩnh hằng",
  "tịch mịch", "cô độc"); KHÔNG nhồi Hán-Việt vào lời nói đời thường.

THẺ DẪN THOẠI (dialogue tags) — biến hoá, đừng lặp "nói":
- Thay "anh ta nói/cô ấy nói" đều đều bằng thẻ biểu cảm hợp cảm xúc: "hắn gằn giọng",
  "nàng buột miệng", "gã cười khẩy", "cô thì thầm", "ông quát". Mỗi cảnh đổi khác nhau.

LỜI THOẠI (trong ngoặc kép) — văn nói có cảm xúc:
- Tiểu từ cuối câu theo thái độ: à, ạ, nhé, nhỉ, đấy, chứ, thôi, mà, đi, cơ, hả…
  (mỗi câu tối đa 1, không lạm dụng).
- Đại từ theo quan hệ (anh/em, tao/mày, tớ/cậu…), nhất quán từng nhân vật.
- Để nghe được cảm xúc: tức giận/mỉa mai/sợ hãi lộ qua chọn từ + tiểu từ.

DẪN TRUYỆN (ngoài ngoặc kép): văn viết sạch, mượt — KHÔNG nhét tiểu từ khẩu ngữ.
"""
```

---

## 4. Out of scope

- KHÔNG thêm pass thứ 3 hay retry loop.
- KHÔNG sửa parser, humanize_file, hay bất kỳ test nào.
- KHÔNG đụng translator_ai.py hay translation_loop.py.

---

## 5. Verify (run before yielding)

```
cd backend
python -c "import ast; ast.parse(open('humanizer/humanizer.py',encoding='utf-8').read()); print('syntax OK')"
python -m pytest tests/ -q
git diff backend/humanizer/humanizer.py
```

Expected:
- `syntax OK`
- `74 passed` (không thêm, không bớt)
- `git diff` chỉ thấy khối vi_rules thay đổi. Không có dòng nào khác.

---

## 6. Reviewer checklist (what Main will verify)

- [ ] vi_rules mới có đủ 5 section: NHỊP ĐIỆU, THẨM TỪ, THẺ DẪN THOẠI, LỜI THOẠI, DẪN TRUYỆN.
- [ ] Các quy tắc "giữ nghĩa / 1:1 dòng / locked" trong `system_prompt` phía trên KHÔNG bị xóa.
- [ ] `vi_rules` vẫn là chuỗi thường (không phải f-string), không có `{` `}` đơn lạ.
- [ ] `system_prompt += vi_rules` (line 206) vẫn còn nguyên.
- [ ] 74 tests green. Không có file nào khác bị đụng.
