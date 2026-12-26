# Implementation Spec — Chapter Workspace (tab "Chương") (cheap-AI)

> ⛔ **TRƯỚC KHI BÁO XONG — LUẬT TÍCH HỢP:** component UI phải được **import + MOUNT trong JSX + có nút/nav mở** và chạy **end-to-end** (KHÔNG chỉ tạo file). `useState`/store mới phải có chỗ **set**; props callback (`onX`) phải được **truyền ở chỗ mount**. Chi tiết: mục "LUẬT TÍCH HỢP" trong `[0-INDEX] Build Order.md`.

> Nhánh `feat/chapter-workspace` (từ `main`). Self-test, review, merge. Không commit `*.pyc`/`data/*.db*`.
> Học từ MCAI tab "Chương": danh sách chương + công cụ quản lý. Maya-chan hiện làm theo **file/chunk** —
> thêm lớp **"chương"** dễ quản cho truyện dài. **Làm MVP trước; chia/gộp/đánh-số là phase sau.**

## 0. Hiện trạng (đã verify)
- Maya-chan KHÔNG có entity "chương". Có: file nguồn (`GET /projects/{id}/files`), chunks (`GET /chunks/{file_id}`), output dịch (`GET /translated/{file_id}`). Chunk novel giữ ranh giới chương (`chunk["context"]["chapter"]` / `item["chapter"]` — xem `parser/chunk_builder.py`).
- Translation theo file_id. Consistency: `POST /consistency/run`. Import: `/import`, `/paste`.

## 1. MVP — view "Chương" (frontend-trọng tâm + vài endpoint nhẹ)
Thêm view `ChapterWorkspace.tsx` (nav "Chương"):
- **Danh sách chương/section**: với mỗi file nguồn, liệt kê các "chương" suy từ chunk metadata (group theo `chapter`); mỗi dòng: tên/số chương, **tiến độ dịch** (đã dịch/tổng item), trạng thái.
- **Search** (tên chương) + **lọc trạng thái** (chưa dịch / đang / xong) + **lọc khoảng** (vd "1-100", "50-").
- **Mở chương** → xem/sửa bản dịch chương đó (đối chiếu nguồn ↔ dịch; sửa tay 1 dòng → lưu).
- **Nút "Quét nhất quán"** → gọi `/consistency/run` (đã có backend), hiện issues.
- **Tìm & Thay thế (toàn bộ bản dịch)**: endpoint `POST /projects/{id}/replace` {file_id, find, replace, scope} → sửa trong `translated/{file_id}_translated.json` (code thuần, không AI), trả số lần thay. (Hữu ích + bounded.)
- Import/Paste: tái dùng nút có sẵn.

### Endpoint nhẹ cần thêm
- `GET /projects/{id}/chapters/{file_id}` → list chương suy từ chunks (number/title, item range, done/total). (Code thuần, group theo chapter metadata.)
- `POST /projects/{id}/replace` {file_id, find, replace} → find-replace trong translated json (+ optional invalidate cache). Trả `{replaced: n}`.
- `PATCH /projects/{id}/chapters/{file_id}/{idx}` sửa 1 item dịch (nếu chưa có cơ chế sửa tay — kiểm `PATCH /chunks/{file_id}` có sẵn không, tái dùng).

## 2. Phase sau (KHÔNG làm trong MVP — cần "chapter model")
- **Chia/Gộp chương · Đánh số lại** — đòi mô hình chương thực thụ (sửa ranh giới chunk). Ghi nhận, làm sau.
- **Nhập từ Web** (scrape URL) — ⚠️ vướng pháp lý/ToS; cân nhắc kỹ, có thể bỏ.

## 3. Self-test
- `import api.router` OK; `GET /chapters/{file_id}` trả list đúng (group theo chapter); `POST /replace` đổi đúng số lần + file vẫn valid JSON (giữ cấu trúc list-chunk).
- `tsc --noEmit` = 0; view render danh sách + search + lọc khoảng; "Quét nhất quán" gọi `/consistency/run`.

## 4. Acceptance
- [ ] View "Chương": list + search + lọc trạng thái + lọc khoảng; mở chương xem/sửa.
- [ ] Find & Replace toàn bộ (code, giữ shape `_translated.json`).
- [ ] Nút Quét nhất quán (reuse backend).
- [ ] Token Warm Literary; `tsc` sạch; không vỡ luồng dịch/translated cũ.

## 5. CẠM BẪY
- ⚠️ `_translated.json` là **list chunk** (mỗi chunk có `items` text+translation) — find-replace phải giữ đúng shape + `ensure_ascii=False, indent=2`.
- ⚠️ Chương suy từ metadata chunk; file không có chương (txt/sub) → coi cả file là 1 "chương" / nhóm theo index. Đừng crash khi thiếu `chapter`.
- ⚠️ Find-replace nên cho **invalidate cache** vùng đổi (để dịch lại không ghi đè), hoặc cảnh báo. Tối thiểu: chỉ sửa output, không đụng cache (ghi rõ).
- ⚠️ KHÔNG làm chia/gộp/đánh-số trong MVP (cần chapter model — dễ vỡ).
