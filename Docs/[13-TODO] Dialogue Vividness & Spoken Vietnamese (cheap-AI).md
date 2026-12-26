# [13-TODO] Dialogue Vividness — văn nói tiếng Việt cho lời thoại (cheap-AI)

> **Mục tiêu:** Lời thoại (text trong dấu ngoặc kép) hiện bị dịch bằng **văn viết cứng**. Thêm một block hướng dẫn translator render thoại bằng **khẩu ngữ tiếng Việt sống động** — tiểu từ cuối câu, đại từ theo quan hệ, sắc thái cảm xúc — **chỉ khi target_lang là `vi`**.
>
> **Owner:** cheap-AI viết · **Claude review.**
> **File DUY NHẤT được sửa:** `backend/translator/translator_ai.py`.
> **Giá trị:** đòn bẩy chất lượng lớn cho mọi bản dịch sang tiếng Việt. Đây là thay đổi prompt tĩnh (project-stable) → tự bust cache qua `prompt_fingerprint`, không cần làm gì thêm.

---

## ⛔ LUẬT KHÔNG XÓA / KHÔNG ĐỘNG CODE LÂN CẬN
- **KHÔNG** sửa/xóa các section prompt hiện có (`_PROMPT_PREFIX`, Naturalness, `_GENRE_BLOCKS`, `_PROMPT_TAIL`, Pronouns, `_SOURCE_LANG_BLOCKS`, `_BATCH_FORMAT`).
- **KHÔNG** đổi chữ ký hàm. Chỉ THÊM 1 hằng số module-level + 1 nhánh `if` trong `_build_system_prompt`.
- **KHÔNG** đụng `prompt_fingerprint()`, cache, hay `translation_loop.py`.
- Sau khi sửa: `git diff translator_ai.py` chỉ thấy đúng (1) hằng số mới và (2) 3-4 dòng inject trong `_build_system_prompt`.

---

## Bối cảnh code (đọc trước)
- `_build_system_prompt(target_lang, genre="", honorific_rule=..., name_rule=..., style_guide="", custom_rule="", batch=False, source_lang="")` ghép prompt theo thứ tự: `_PROMPT_PREFIX.format(...)` → `_genre_block(genre)` → `_PROMPT_TAIL.format(...)` → (nếu có) `_SOURCE_LANG_BLOCKS[source_lang]` → (nếu `batch`) `_BATCH_FORMAT`.
- `_SOURCE_LANG_BLOCKS` là mẫu sẵn cho việc inject-theo-điều-kiện — **làm y hệt pattern đó.**
- Prompt này là **STATIC/cacheable**: `target_lang` ổn định suốt project nên thêm block theo target_lang KHÔNG phá cache (giống `source_lang`). `prompt_fingerprint()` gọi `_build_system_prompt(...)` nên block mới tự động vào fingerprint → cache cũ tự stale, dịch lại áp dụng ngay. **Không cần đụng gì khác.**

---

## Việc cần làm

### 1. Thêm hằng số `_VI_DIALOGUE_BLOCK` (module level)
Đặt **ngay sau** `_SOURCE_LANG_BLOCKS` (gần các block prompt khác). Dùng raw string thường (KHÔNG phải f-string, KHÔNG có `{}`):

```python
# Spoken-register guidance for Vietnamese dialogue. Injected only when the target
# is Vietnamese. Quoted speech in flat written Vietnamese reads robotic; real
# Vietnamese speech carries tone through final particles + relationship pronouns.
_VI_DIALOGUE_BLOCK = """
## Lời thoại — văn nói tiếng Việt tự nhiên (CHỈ cho phần trong dấu ngoặc kép)
Text nằm trong dấu ngoặc kép là LỜI NÓI. Hãy dịch như một người Việt NÓI thật, không phải văn viết:
- Dùng TIỂU TỪ CUỐI CÂU để truyền thái độ/cảm xúc/độ lịch sự: à, ạ, nhé, nhỉ, đấy, chứ, thôi, mà, đi, cơ, đây, vậy, sao, hả… Chọn theo cảm xúc; mỗi câu tối đa 1 tiểu từ, KHÔNG lạm dụng.
- Chọn ĐẠI TỪ theo quan hệ người nói–người nghe (anh/em, tao/mày, tớ/cậu, ông/tôi, con/mẹ…), KHÔNG dùng "tôi/bạn" đều đều. Giữ lựa chọn NHẤT QUÁN cho từng nhân vật (theo glossary/characters/đại từ đã học nếu có).
- Khẩu ngữ hoá: bỏ liên từ cứng, dùng từ đời thường. Tránh cấu trúc dịch sát ("Đừng là một kẻ ngốc" → "Đừng có dại").
- Để cảm xúc NGHE được qua chữ: tức giận, trêu chọc, sợ hãi, mỉa mai phải lộ ra trong cách chọn từ + tiểu từ.
- PHẦN DẪN TRUYỆN (ngoài ngoặc kép): giữ văn viết sạch, mượt — TUYỆT ĐỐI không nhét tiểu từ khẩu ngữ vào tường thuật.
- KHÔNG đổi nghĩa, tên riêng, hay term LOCKED/glossary chỉ để cho "có chất".

Ví dụ:
- "Don't be a fool. You can't win." → "Đừng có dại. Cậu thắng kiểu gì chứ."
- "I'm fine, really." → "Em không sao mà, thật đấy."
"""
```

> Nội dung tiếng Việt copy đúng như trên, đừng tự diễn giải lại. Đây là raw string `"""..."""` thường — KHÔNG escape `{}` (không có dấu ngoặc nhọn nào bên trong nên an toàn).

### 2. Inject trong `_build_system_prompt`
Tìm đoạn cuối hàm (sau khi cộng `_SOURCE_LANG_BLOCKS`, trước `if batch:`):

```python
    if source_lang and source_lang.lower() in _SOURCE_LANG_BLOCKS:
        prompt += "\n" + _SOURCE_LANG_BLOCKS[source_lang.lower()]
    if batch:
        prompt += _BATCH_FORMAT
    return prompt
```

Thêm **một nhánh** ngay trước `if batch:`:

```python
    if target_lang and target_lang.lower() == "vi":
        prompt += _VI_DIALOGUE_BLOCK
```

> Đặt TRƯỚC `_BATCH_FORMAT` để format JSON luôn nằm cuối cùng (model dễ tuân thủ output format hơn khi nó ở cuối).

---

## ✅ Verify (làm đủ)
1. `cd backend && python -c "import ast; ast.parse(open('translator/translator_ai.py',encoding='utf-8').read()); print('parse OK')"`
2. Self-test:
   ```python
   from translator.translator_ai import _build_system_prompt
   vi = _build_system_prompt(target_lang="vi", genre="isekai", source_lang="en")
   en = _build_system_prompt(target_lang="en", genre="isekai", source_lang="ja")
   assert "Lời thoại — văn nói" in vi, "vi phải có block thoại"
   assert "Lời thoại — văn nói" not in en, "target khác vi KHÔNG được có block"
   assert "tiểu từ" in vi.lower()
   print("dialogue-block OK")
   ```
3. Smoke fingerprint (đảm bảo cache tự bust): 
   ```python
   from translator.translator_ai import prompt_fingerprint as fp
   # fingerprint phải KHÁC trước/sau khi có block — vì _build_system_prompt giờ trả prompt dài hơn cho vi.
   print("fp vi:", fp(target_lang="vi", genre="isekai", source_lang="en"))
   print("fp en:", fp(target_lang="en", genre="isekai"))  # 2 cái phải khác nhau
   ```
4. (Tùy chọn) Dịch thử 1 chunk có hội thoại sang vi → thoại có tiểu từ/đại từ tự nhiên; phần tường thuật KHÔNG bị nhét tiểu từ.

> Sau khi sửa: `git diff` xác nhận chỉ đụng `translator_ai.py`, đúng 2 nhóm thay đổi. KHÔNG refactor thêm. KHÔNG đụng file khác.

---

## NGOÀI PHẠM VI (đừng làm)
- KHÔNG thêm toggle UI "bay bổng/flair" (đó là việc riêng; độ phóng khoáng chỉnh bằng **temperature** trong AI Settings, không cần code).
- KHÔNG đổi `humanizer.py` (vi_rules đã có phần thoại riêng).
- KHÔNG đổi temperature mặc định trong code.
