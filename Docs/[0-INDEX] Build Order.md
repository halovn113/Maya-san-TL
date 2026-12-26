# [0] Build Order — Index cho DeepSeek

> Thứ tự thực hiện + trạng thái. Tên file đã đánh prefix `[N-TODO]` / `[DONE]`. Làm **từng nhánh một** (đừng song song),
> xong cái nào báo để review trước khi merge.

## ✅ ĐÃ XONG (implemented + reviewed + merged vào `main`)
- `[DONE] Humanizer Spec` — pass biên tập làm văn tự nhiên + re-pass phần đầu.
- `[DONE] Convention-Locking Spec` — chốt quy ước xưng hô (style lessons).
- `[DONE] Pronoun-Timeline Spec` — xưng hô đổi theo chương (đã vá 2 bug lúc review).
- `[DONE] Local AI Settings Spec` — sampling per-role (top_p/top_k/…) + whitelist cloud-vs-local + LM Studio-style UI.
- `[1-DONE] Prompt Maker Spec` — Rule/custom-prompt addon (slot an toàn, preview, AI soạn rule). Merged `09cd3ef` (review vá 3 gap wiring + NameError humanizer).
- `[8-DONE] Web Import (Crawl) Spec` — nhập chương từ URL (httpx + selector, tái dùng paste). Merged `4c84c96` (review vá: mount dialog vào UI + Cloudflare false-positive + bare next-selector + mid-crawl abort).
- `[2-DONE] Voice Profiles (D1) + Batch API (D2)` — D1: voice_profile/self_term/address_default mỗi nhân vật, inject translator+humanizer, sửa trong KnowledgePanel (merged `24cce9c`). D2: Batch API async (-50%) Anthropic+OpenAI, job persist restart-safe, toggle UI (Kimi 2.6, merged `7a80051`, review vá `_format_glossary` cụt làm mất glossary/LOCKED).
- `[9-DONE] PDF Import` — import `.pdf` qua PyPDF2 → parse text → chunk pipeline `from_txt()`, export TXT.
- `[3-DONE] Project Tags & Newsfeed` — genre tags + mô tả + cover + gallery feed (genre→KB auto-sync StyleManager). Review vá: mount ProjectFeed (mồ côi), summary đọc nguồn v0.2, cover-filter.
- `[4-DONE] First-Run Onboarding` — 3-tier (API / local GGUF / advanced). Review vá: test-config dùng `connected`, install ép `CudaVariant` (hết 500), `/llamacpp/status` đủ shape, guard gguf_path rỗng.
- `[5-DONE] World-Building` — workspace 4 mục (Nhân vật/Thuật ngữ/Quan hệ/Sổ thế giới) + CRUD. Review vá: `update_entry` nhận source/category (hết 500), hàng wiki read-only trong Thuật ngữ (hết 404), bump version world-notes.
- `[6-DONE] Chapter Workspace` — tab "Chương": list + search + lọc khoảng + find-replace + edit. Review vá: edit/merge dùng toạ độ chunk theo chương (đúng câu), match chunk_index + bounds guard, find-replace sync session checkpoint, word-count CJK.
- `[7-DONE] Usage & Cost` — token + chi phí (tổng + history) cho dân API; local=$0; rate sửa được. Review vá: set_context project_id/role (translator+director), contextvars, generate_with_tools ghi usage, override reload lúc start, longest-key match, **khôi phục `_events`/`_loaded` + `__new__` return (Kimi xoá nhầm)**.

> Tất cả [3]-[9] merged vào `main` qua `feat/project-tags-feed` (merge `775ef20`). Bug review tổng hợp ở `Docs/[BUGFIX] Review Findings [3]-[9] (cheap-AI).md`.

## ⬜ CẦN LÀM (theo thứ tự)
- `[Mini-1-TODO] Cost Estimate on Open` — dự tính tiền API (khoảng $thấp–$cao) + token + số chương trước khi dịch; tái dùng `pricing.py`, badge ở Dashboard. Spec: `Docs/[Mini-1-TODO] Cost Estimate on Open (cheap-AI).md`.
- `[11-PLAN] Token & Cost Optimization` — giảm token/tiền (~$12.5→$4-5/cuốn) + chất lượng + thời gian. 6 phase: bug chunk-echo → prompt-caching → delta-taper+genre-prompt → từ điển offline lookup (Hán-Việt Unihan + gói tải về) → humanize → song song/batch. Plan: `Docs/[11-PLAN] Token & Cost Optimization.md`. **KHÔNG dùng MT neural thô; CÓ lớp từ điển lookup offline.**
- *(Spec lớn [1]-[9] đã xong. Khác: xem roadmap bên dưới hoặc `[10-TODO] Reload & Auto-Reload`.)*

## 🔮 CHƯA CÓ SPEC (ý tưởng trong roadmap — viết spec khi cần)
- **Bảng Hán-Việt** → auto-phiên-âm tên/term nhất quán (ZH→VI, deterministic, rẻ) — *nên ưu tiên trung, trị consistency tên.*
- **Subtitle Re-timing** (căn sub Trung theo timing sub Anh) — `Translation Roadmap.md §B`.
- **Reader: chạm-để-tra-nghĩa** + **TTS audiobook tiếng Việt** (VieNeu/ONNX) — cho Reader.
- **Manga OCR** — ván cược tương lai (lệch lane, cân nhắc).
- *(World-bible & Chapter view giờ đã có spec → xem [5]/[6].)*

## 📄 Doc tham chiếu (không phải spec thực thi — đừng đổi tên, có cross-ref)
- `Theme Update.md` — UI (Phase 1–3 xong; Phase 4 Tier-2 xong, Tier-1 mascot cần art).
- `Translation Roadmap.md` — chất lượng dịch + §D học từ đối thủ (MCAI/MTLS).
- `AI Tuning & Local Settings Plan.md` — plan tổng (Part B đã làm).

## Nguyên tắc cho DeepSeek (mọi spec)
- Nhánh riêng từ `main`; chạy self-test trong spec; **không commit** `*.pyc`/`data/*.db*` (đã gitignore).
- Bám đúng tên file/hàm/shape trong spec; đọc kỹ mục **CẠM BẪY**. Xong → người review rồi mới merge.

### ⛔ LUẬT TÍCH HỢP (BẮT BUỘC — đã bị quên 2 lần liên tiếp ở Prompt Maker & Web Import)
> **Tạo file component KHÔNG phải là xong việc.** Một feature chỉ "done" khi user **bấm nút mở được nó trong app đang chạy** và nó **hoạt động end-to-end**. Component không được mount = code chết.

Mọi spec có UI **PHẢI** làm đủ chuỗi sau, KHÔNG được dừng giữa chừng:
1. **Tạo** component (`.tsx`).
2. **Import** vào nơi dùng (`App.tsx` hoặc panel cha).
3. **MOUNT** trong JSX (render thật: `<MyComponent .../>` — modal thì `show={state}`; view thì thêm `case` trong renderer).
4. **TRIGGER**: có **nút/nav** gọi `setShow(true)` (hoặc `setActiveView(...)`). State khai báo mà không ai gọi setter = **lỗi**.
5. **WIRE dữ liệu 2 chiều**: props `onX`/`value` phải nối tới store/state thật (vd chọn rule → store → lúc dịch gửi `rule_id`). Truyền callback rồi mount chỗ khác mà **không truyền callback** = **lỗi**.
6. **VERIFY bằng tay**: mở app, đi từ nút → thấy UI → thao tác → thấy kết quả. Nếu không tự đi được hết đường đó thì **CHƯA done**.

**Self-check trước khi báo xong (grep nhanh):** mỗi component mới phải xuất hiện **≥2 lần** trong file cha (1 import + ≥1 mount `<Name`); mỗi `useState`/store-field mới phải có **cả** chỗ đọc **và** chỗ set. Mất 1 vế = chưa wire.

**Acceptance của MỌI spec UI ngầm gồm:** `[ ] User mở được feature từ trong app (nút/nav + mount), không chỉ tạo file; chạy end-to-end.`
