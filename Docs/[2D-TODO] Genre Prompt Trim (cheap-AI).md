# [2D-TODO] Genre Prompt Trim — chỉ chèn bảng title của đúng genre (cheap-AI)

> **Thuộc [11-PLAN] Phase 2D.** Hiện system prompt của translator nhồi BẢNG title/xưng-hô của **MỌI** thể loại vào MỖI call (~600–900 token tĩnh thừa). Project đã biết genre của cuốn sách → chỉ chèn block của genre đó.
>
> **Owner:** cheap-AI viết · **Claude review.**
> **Giá trị:** cost đã rẻ nên đây chủ yếu là *prompt sạch hơn + bớt chút input token*, KHÔNG phải đòn bẩy lớn. Làm gọn, đừng over-engineer.
>
> **File chính:** `backend/translator/translator_ai.py` (prompt + 4 hàm), `backend/translation/translation_loop.py` (truyền genre vào).

---

## ⛔ LUẬT KHÔNG XÓA CODE LÂN CẬN
Đây là sửa 1 chuỗi prompt lớn + thêm 1 tham số xuyên 4 hàm. **TUYỆT ĐỐI:**
- KHÔNG đổi/xóa các section prompt khác (Naturalness, Pronouns, Glossary tags, Style, v.v.). Chỉ đụng đúng block "Titles, Ranks, and Honorifics".
- KHÔNG đổi chữ ký/logic các hàm ngoài việc THÊM 1 tham số `genre` (có default `""`).
- Sau khi sửa: `git diff translator_ai.py` chỉ được thấy đúng các thay đổi mô tả dưới đây.

---

## Bối cảnh code (đọc trước khi sửa)

- `TRANSLATOR_SYSTEM_PROMPT` ([translator_ai.py:53-142](../backend/translator/translator_ai.py#L53)) chứa block tĩnh **`## Titles, Ranks, and Honorifics`** (dòng ~77–108) liệt kê 5 nhóm genre: Chinese palace/court, wuxia/xianxia, Korean historical, Japanese, Western/fantasy — kèm 3 dòng `RULE:` cuối (genre-agnostic, GIỮ LẠI luôn).
- `BATCH_TRANSLATOR_SYSTEM_PROMPT = TRANSLATOR_SYSTEM_PROMPT + "..."` (dòng 145).
- Prompt được `.format(...)` ở **2 chỗ**: `translate()` (dòng 205) và `_translate_batch_once()` (dòng 326). Còn `_translate_mini_batch()` (dòng 383) — kiểm tra xem nó cũng `.format(...)` prompt không (nhiều khả năng có) và sửa y hệt.
- ⚠️ **`genre` là CHUỖI TỰ DO**, không phải enum. Giá trị thực tế gặp: `chinese_palace`, `palace`, `court`, `wuxia`, `xianxia`, `cultivation`, `korean_historical`, `korean_fantasy`, `japanese`, `isekai`, `western`, `fantasy`, `""`/`unknown`… → phải match bằng **keyword**, không so sánh bằng `==`.
- Nguồn genre: `self.compiler.style.get_style().get("genre", "")` (trong `TranslationLoop`).

---

## Việc cần làm

### 1. Tách block title đa-genre thành dict + helper (`translator_ai.py`)

**a)** Trong `TRANSLATOR_SYSTEM_PROMPT`, thay nguyên khối từ `## Titles, Ranks, and Honorifics` đến hết 3 dòng `RULE:`/`The glossary below takes priority...` (dòng ~77–108) bằng **một placeholder duy nhất**:

```
## Titles, Ranks, and Honorifics
{title_conventions}
```

**b)** Thêm ở module level (gần các prompt khác) một dict + helper. Mỗi value là block của 1 genre (BÊ NGUYÊN VĂN nội dung cũ từng nhóm, không sửa chữ):

```python
# Genre-specific title/honorific conventions. Only the block matching the
# project's genre is injected (saves ~600-900 static tokens per call).
_TITLE_BLOCK_CHINESE_PALACE = """When translating into Vietnamese, titles and ranks MUST follow Chinese palace/court conventions:
- Eunuch/Chamberlain + surname → "surname + công công" (e.g. Chamberlain Li = "Lý công công", NOT "Thái giám Lý")
- Emperor → "Hoàng thượng" or "Bệ hạ"
- Empress → "Hoàng hậu" or "Nương nương"
- Concubine → "Quý tần", "Tần", "Nương nương" depending on rank
- Minister + surname → "surname + đại nhân" (e.g. Minister Wang = "Vương đại nhân")
- General + surname → "surname + tướng quân\""""

_TITLE_BLOCK_WUXIA = """When translating into Vietnamese, use wuxia/xianxia conventions:
- Master/Teacher → "sư phụ", "tiền bối"
- Sect Leader + surname → "surname + chưởng môn"
- Senior disciple → "sư huynh", "sư tỷ\""""

_TITLE_BLOCK_KOREAN = """When translating into Vietnamese, use Korean-Vietnamese conventions:
- Eunuch → "thái giám" or "hoạn quan"
- King → "đại vương" or "vương"
- Queen → "vương hậu\""""

_TITLE_BLOCK_JAPANESE = """When translating into Vietnamese, use Japanese-Vietnamese conventions:
- Sensei → "giáo sư" or keep "sensei"
- Sama/dono → "ngài" or context-appropriate pronoun\""""

_TITLE_BLOCK_WESTERN = """When translating into Vietnamese, use Western-Vietnamese conventions:
- Sir + name → "ngài + name" (e.g. Sir Lancelot → "Ngài Lancelot")
- Lord + name → "chúa tể + name" or "lord + name" depending on context\""""

# Genre-agnostic footer — ALWAYS appended after the chosen block(s).
_TITLE_RULE_FOOTER = """
RULE: Always translate titles ACCORDING TO THE WORK'S GENRE AND SETTING, not literally.
The glossary below takes priority over these defaults if it specifies a translation for a term."""

# keyword (substring of lowercased genre) → block
_GENRE_TITLE_MAP = (
    ("palace", _TITLE_BLOCK_CHINESE_PALACE),
    ("court", _TITLE_BLOCK_CHINESE_PALACE),
    ("cung", _TITLE_BLOCK_CHINESE_PALACE),      # genre VN nếu có
    ("wuxia", _TITLE_BLOCK_WUXIA),
    ("xianxia", _TITLE_BLOCK_WUXIA),
    ("cultivation", _TITLE_BLOCK_WUXIA),
    ("tu tiên", _TITLE_BLOCK_WUXIA),
    ("kiếm hiệp", _TITLE_BLOCK_WUXIA),
    ("korean", _TITLE_BLOCK_KOREAN),
    ("hàn", _TITLE_BLOCK_KOREAN),
    ("japan", _TITLE_BLOCK_JAPANESE),
    ("isekai", _TITLE_BLOCK_JAPANESE),
    ("nhật", _TITLE_BLOCK_JAPANESE),
    ("western", _TITLE_BLOCK_WESTERN),
    ("fantasy", _TITLE_BLOCK_WESTERN),
)


def _title_conventions(genre: str) -> str:
    """Return only the title/honorific block(s) matching the project's genre.

    Free-form genre string → keyword match. Unknown/empty genre falls back to
    ALL blocks (current behaviour) so guidance is never lost — the trim only
    kicks in when we confidently recognise the genre.
    """
    g = (genre or "").lower().strip()
    if g:
        matched = []
        seen = set()
        for kw, block in _GENRE_TITLE_MAP:
            if kw in g and id(block) not in seen:
                matched.append(block)
                seen.add(id(block))
        if matched:
            return "\n\n".join(matched) + _TITLE_RULE_FOOTER
    # Fallback: keep all blocks (safe default = old behaviour)
    all_blocks = [_TITLE_BLOCK_CHINESE_PALACE, _TITLE_BLOCK_WUXIA,
                  _TITLE_BLOCK_KOREAN, _TITLE_BLOCK_JAPANESE, _TITLE_BLOCK_WESTERN]
    return "\n\n".join(all_blocks) + _TITLE_RULE_FOOTER
```

> Nội dung từng block lấy nguyên từ prompt cũ — KHÔNG tự viết lại/diễn giải. Nếu chữ trong code cũ khác chút (vd ký tự lạ `提延前廓`, `татаа` ở dòng 61/80 là lỗi gõ sẵn có) thì **giữ nguyên block tiếng Anh chuẩn như trên**, đừng bê ký tự rác.

### 2. Truyền `genre` qua 4 hàm (`translator_ai.py`)

Thêm tham số `genre: str = ""` vào chữ ký của **cả 4**: `translate`, `translate_batch`, `_translate_batch_once`, `_translate_mini_batch`.

- Trong mỗi hàm có `.format(...)` prompt (`translate` dòng 205, `_translate_batch_once` dòng 326, và `_translate_mini_batch` nếu có), thêm key:
  ```python
  title_conventions=_title_conventions(genre),
  ```
- `translate_batch` chỉ forward `genre=genre` xuống `_translate_batch_once` và `_translate_mini_batch`.
- ⚠️ **Trong `_translate_batch_once`**, đoạn retry gọi lại `self.translate(...)` (dòng ~361) PHẢI truyền thêm `genre=genre` — nếu quên, item retry mất context genre.

### 3. Truyền genre từ loop (`translation/translation_loop.py`)

Trong `_translate_single_chunk`, chỗ gọi `self.translator.translate_batch(...)` ([translation_loop.py:373](../backend/translation/translation_loop.py#L373)), thêm:
```python
genre=self.compiler.style.get_style().get("genre", ""),
```
> Kiểm tra `self.compiler.style` có method `get_style()` (StyleManager). Nếu trong `_translate_single_chunk` lấy `self.compiler.style` bất tiện, có thể đọc 1 lần ở `__init__` lưu `self._genre = ...` rồi dùng lại — nhưng genre có thể đổi sau bootstrap, nên đọc tại chỗ an toàn hơn. Bọc `try/except` trả `""` nếu lỗi.

---

## ✅ Verify (làm đủ)
1. `cd backend && python -c "import ast; ast.parse(open('translator/translator_ai.py',encoding='utf-8').read()); ast.parse(open('translation/translation_loop.py',encoding='utf-8').read()); print('OK')"`
2. Self-test helper:
   ```python
   from translator.translator_ai import _title_conventions
   assert "công công" in _title_conventions("chinese_palace")
   assert "sư phụ" in _title_conventions("xianxia")
   assert "công công" not in _title_conventions("xianxia")        # đã trim
   assert "vương hậu" in _title_conventions("korean_historical")
   # unknown → giữ tất cả (fallback)
   full = _title_conventions("")
   assert "công công" in full and "sư phụ" in full
   print("title-trim OK")
   ```
3. Smoke: build 1 system prompt thật (gọi `TRANSLATOR_SYSTEM_PROMPT.format(..., title_conventions=_title_conventions("wuxia"))`) → KHÔNG còn `KeyError`, KHÔNG còn block palace/korean/japanese/western trong output.
4. Dịch thử 1 chunk wuxia thật → bản dịch vẫn đúng, prompt (log nếu cần) chỉ chứa block wuxia.

> Sau mỗi file: `git diff` xác nhận chỉ đổi đúng phạm vi. Không refactor thêm.
