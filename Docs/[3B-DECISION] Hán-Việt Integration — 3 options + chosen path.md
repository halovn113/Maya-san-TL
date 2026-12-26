# [3B-DECISION] Hán-Việt integration — 3 hướng (backup) + hướng đã chọn

> Module `backend/memory/hanviet.py` (Part A) + data `data/dictionaries/hanviet_charmap.json`
> (Part C, 11,411 chữ Thiều Chửu/phienam) đã xong. Đây là quyết định cho **Part B —
> tích hợp `to_hanviet()` vào pipeline**.

## Phát hiện độ chính xác (đo trên tên thật)
Per-char ~**94%**, 2 lỗi hệ thống:
- **Đa âm (polyphone):** 1 chữ nhiều âm, charmap chọn 1 mặc định, đôi khi không phải âm-tên.
  - 永乐 → "Vĩnh **Nhạc**" (sai; tên đúng "Vĩnh Lạc"; 乐 = nhạc/lạc).
  - 朱棣 → "Chu **Lệ**" (sai; "Chu Đệ"; 棣 = lệ/đệ).
  - ⚠️ KHÔNG thể override toàn cục các chữ này: 音乐 = "Âm Nhạc" (đúng) — nếu ép 乐→lạc thì hỏng từ thường.
- **Quy ước i/y:** charmap dùng "i" (李 lí, 美 mĩ, 纪 kỉ) còn tên riêng VN quen "y" (Lý, Mỹ, Kỷ).
  - Cái này override AN TOÀN vì âm "y" cũng là dạng phổ biến chung (mỹ thuật, thế kỷ).

**Hệ quả:** pipeline ĐÃ có "LLM dịch tên 1 lần → lock → mọi chunk dùng lại" (glossary + delta) → đã đạt **nhất quán** bằng reading của LLM (thường ĐÚNG hơn dict cho tên nổi tiếng). Nên auto-lock dict đè LLM là **rủi ro** (ép âm sai cho 6%).

---

## 3 hướng (backup để cân nhắc lại sau)

### Hướng 1 — Suggestion ở World-Building (an toàn nhất)
- Nút "Gợi ý Hán-Việt" trong World-Building [5]: user bấm → xem `to_hanviet(tên)` → **tự duyệt** rồi chốt (locked).
- ✅ Dict đúng vai trò bổ trợ; user là người quyết → 6% sai không bao giờ tự lọt vào.
- ❌ Cần UI; không tự động.

### Hướng 2 — Rescue-only (CHỌN) ⭐
- Trong bootstrap, chỉ dùng `to_hanviet` khi LLM **không cho âm Hán-Việt**: target rỗng HOẶC chỉ là latin/pinyin (vd "Yongle"). KHÔNG bao giờ đè một âm tiếng Việt LLM đã cho.
- Gate **chỉ nguồn tiếng Trung** (source_lang `zh*`, hoặc auto-detect text thuần Hán không kana) — vì tên Nhật/kanji đọc Hán-Việt là SAI (山田 phải "Yamada", không phải "Sơn Điền").
- ✅ Additive, không hạ chất lượng tên LLM vốn đúng; vá đúng ca pinyin-passthrough.
- ⚠️ Ít kích hoạt (LLM thường tự cho âm HV) → giá trị vừa phải nhưng zero-risk.

### Hướng 3 — Refine rồi auto-lock
- Sửa i/y (lí→lý…) + thêm override đa âm theo ngữ cảnh-tên trước, rồi auto-lock đè.
- ⚠️ Tốn công, vẫn không 100% (đa âm phụ thuộc ngữ cảnh), rủi ro đè sai. Để dành.

---

## Đã làm (Hướng 2 + một phần 3)
- **(3-partial)** Thêm override i/y an toàn vào `_OVERRIDE`: 李→Lý, 美→Mỹ, 纪→Kỷ (chuẩn quy ước, an toàn toàn cục). KHÔNG đụng đa âm phụ-thuộc-ngữ-cảnh (乐, 棣 — để LLM/ user xử lý).
- **(2)** Bootstrap rescue-only, gate tiếng Trung: tên CJK có target rỗng/latin → điền `to_hanviet` (origin `hanviet_auto`, KHÔNG locked, để LLM/ user còn sửa được). KHÔNG đè reading tiếng Việt sẵn có.

## Để dành (khi quay lại)
- Hướng 1 (World-Building suggest) — khi làm [5].
- Pinyin fallback từ Unihan kMandarin (phủ thêm chữ hiếm ngoài 11.4k) → ~99%.
- Chuẩn hoá i/y diện rộng (cần bảng âm tiết cẩn thận, dễ sai — chưa làm).
