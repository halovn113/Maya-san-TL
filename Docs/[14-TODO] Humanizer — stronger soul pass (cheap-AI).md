# [14-TODO] Humanizer "có hồn" — tăng cường prompt pass 2 (cheap-AI)

> **Mục tiêu:** Pass humanize hiện chỉ "sửa cứng → mượt". Làm prompt mạnh hơn để bản dịch tiếng Việt đọc **có hồn**: nhịp điệu, biến hoá thẻ dẫn thoại, cảm xúc nghe được, gợi giác quan — NHƯNG giữ nguyên nghĩa, dòng, term khóa.
>
> **Owner:** cheap-AI sửa · **Claude review.**
> **File DUY NHẤT được sửa:** `backend/humanizer/humanizer.py` (chỉ phần text `vi_rules` trong `_humanize_chunk`).
> **Giá trị:** đây là pass chuyên tạo "hồn" → nâng trực tiếp trải nghiệm đọc.

---

## ⛔ LUẬT KHÔNG XÓA / KHÔNG ĐƯỢC PHÁ (đọc kỹ — nhiều ràng buộc cứng)
Humanize bị ràng buộc nghiêm ngặt vì nó hậu xử lý output đã có. **TUYỆT ĐỐI KHÔNG:**
1. **KHÔNG đổi `_parse_humanize_response`** (parser) hay logic apply trong `humanize_file`. Chỉ sửa **nội dung chuỗi `vi_rules`**.
2. **KHÔNG phá format output**: model vẫn PHẢI trả **JSON array, 1 object/dòng** `[{{"i":0,"translation":"..."}}]`, đúng số dòng, đúng thứ tự. Dòng này đã có trong prompt — KHÔNG được sửa/bỏ.
3. **KHÔNG cho gộp/tách dòng** (subtitle timing phụ thuộc 1:1). Giữ nguyên câu cảnh báo này.
4. **KHÔNG đổi nghĩa, KHÔNG thêm/bớt thông tin.** "Có hồn" = viết lại CÁCH diễn đạt, KHÔNG sáng tác thêm tình tiết/hình ảnh không có trong bản gốc.
5. **KHÔNG đụng term LOCKED/glossary** — giữ verbatim. Câu này đã có — giữ.
6. **KHÔNG sửa chữ ký hàm, import, hay f-string slot** (`{context}`, `{honorific}`, `{locked_str}`, `{custom_rule}`, `{self._target_lang}`). Chỉ thêm chữ vào biến `vi_rules`.
7. **KHÔNG đụng** `translator_ai.py`, `translation_loop.py`, hay file khác.

⚠️ `vi_rules` nằm trong f-string `system_prompt = f"""..."""` → **mọi dấu `{` `}` trong vi_rules phải viết literal an toàn**: vì `vi_rules` được GÁN TRƯỚC rồi mới nội suy vào f-string qua `{vi_rules}`? **KIỂM TRA:** nếu `vi_rules` là chuỗi thường (không phải f-string) thì viết `{` thoải mái; nếu nó nằm TRỰC TIẾP trong f-string thì phải `{{` `}}`. Hiện tại `vi_rules` được build bằng `vi_rules = """..."""` riêng (chuỗi thường) → viết `{` bình thường, KHÔNG escape. Đừng đưa ví dụ có dấu ngoặc nhọn để khỏi nhầm.

---

## Bối cảnh code (đọc trước)
- Trong `_humanize_chunk` (`humanizer.py`), có biến `vi_rules` (chuỗi thường, gán khi `self._target_lang.lower() == "vi"`) chứa "## Vietnamese Polish Rules". Nó được chèn vào `system_prompt` (f-string) qua slot `{vi_rules}`.
- Đây là CHỖ DUY NHẤT cần sửa: **thay nội dung khối `vi_rules`** bằng bản tăng cường dưới đây (giữ các dòng cũ hữu ích, thêm phần "hồn").

## Việc cần làm — thay nội dung `vi_rules`

Thay khối `vi_rules = """..."""` hiện tại bằng (giữ chuỗi thường, target=vi):

```python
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

> Lưu ý: KHÔNG thêm ví dụ chứa dấu `{` `}`. Giữ các câu cảnh báo "giữ nghĩa / 1:1 dòng / locked" đã có ở phần Rules phía trên (đừng xoá chúng).

---

## ✅ Verify (làm đủ)
1. `cd backend && python -c "import ast; ast.parse(open('humanizer/humanizer.py',encoding='utf-8').read()); print('parse OK')"`
2. Import + dựng prompt thử (KHÔNG gọi AI):
   ```python
   import asyncio
   from unittest.mock import MagicMock
   from humanizer.humanizer import Humanizer
   # chỉ kiểm tra _humanize_chunk dựng system_prompt không lỗi f-string:
   # tạo instance tối thiểu — nếu khó, chỉ cần ast.parse + đọc mắt là đủ.
   print("ok")
   ```
   (Nếu khởi tạo Humanizer cần project thật → chỉ cần đảm bảo `ast.parse` OK và đọc lại: `vi_rules` là chuỗi thường, không có `{`/`}` lạ, slot `{vi_rules}` vẫn còn trong `system_prompt`.)
3. `git diff humanizer/humanizer.py` chỉ thấy đúng phần đổi nội dung `vi_rules`. KHÔNG đụng parser/apply/chữ ký.

---

## NGOÀI PHẠM VI (đừng làm)
- KHÔNG đổi parser `_parse_humanize_response`, KHÔNG đổi `humanize_file`, KHÔNG đổi temperature/max_tokens.
- KHÔNG thêm pass thứ 3. KHÔNG đụng translator hay loop.
- KHÔNG để humanize tự ý thêm câu/hình ảnh mới (giữ nghĩa tuyệt đối).
