# Maya-san TL

> **Không gian dịch thuật AI trên desktop** dành cho Light Novel, Web Novel, PDF, phụ đề phim/anime, script game và ảnh chụp màn hình.  
> **Nhanh · Bổ rẻ · Nắm rõ ngữ cảnh truyện · Vỏ Tauri v2 (Rust) + React + FastAPI.**

🌐 **Tài liệu / Documentation:** [English (README.md)](./README.md) · **Tiếng Việt** · [Hướng dẫn sử dụng (VI)](./Docs/USER_GUIDE.vi.md) · [User Guide (EN)](./Docs/USER_GUIDE.md)

[![Tauri v2](https://img.shields.io/badge/Tauri-v2%20(Rust)-24C8DB)](https://v2.tauri.app)
[![React](https://img.shields.io/badge/React-18-61DAFB)](https://react.dev)
[![FastAPI](https://img.shields.io/badge/FastAPI-Python%203.11%2B-009688)](https://fastapi.tiangolo.com)
[![Ngôn ngữ UI](https://img.shields.io/badge/UI%20i18n-EN%20%7C%20VI%20%7C%20JA%20%7C%20KO%20%7C%20ZH-orange)](./frontend/src/locales)
[![License](https://img.shields.io/badge/License-Apache--2.0-yellow)](./LICENSE)

---

## ✨ Điểm nổi bật của Maya-san TL

Khác với cách dán văn bản vào chatbot (nhanh quên tên nhân vật, nhảy xưng hô liên tục, tốn token), **Maya-san TL** hoạt động như một bàn biên tập dịch thuật thực thụ:

- **Hiểu và nhớ mạch truyện:** tự trích xuất **nhân vật, thuật ngữ, địa danh, phe phái, quan hệ, ma trận xưng hô & trạng thái cảnh (`DirectorDelta`)** ngay trong lúc dịch.
- **Nhanh và cực tiết kiệm:** số liệu đo thực tế trên **sách 551 trang / 7.312 đoạn** (`Old Dragon's Tale`, `deepseek-flash`):
  - **Đọc & tách PDF:** **`1.75 giây`** (tự bỏ qua OCR trên PDF chữ thường; truyền thẳng đường dẫn file không qua Base64).
  - **Dịch trọn bộ:** `379/379` đoạn sạch (`0` rỗng, `0` lặp, `0` sót câu, `0` lọt mask), học được `264` thuật ngữ & `61` nhân vật, chi phí thực tế **`~$0.44`**.
- **3 chế độ dịch gọn gàng:**
  - **Instant (0đ):** dịch máy offline + từ điển VietPhrase.
  - **Quick AI:** dịch nhanh 1 lượt bằng AI cho bản nháp, đoạn ngắn, UI game.
  - **Story AI:** đủ bộ nhớ ngữ cảnh (khóa thuật ngữ `⟦n⟧`, Ma trận xưng hô, Scene State, kiểm tra nhất quán, trau chuốt chọn lọc).
- **“Miễn có chữ là dịch” — hơn 20 định dạng:** sách (`EPUB`, `PDF`, `DOCX`), phụ đề (`SRT`, `ASS`, `SSA`, `VTT`), game/code (`JSON`, `YAML`, `CSV`, `PO`, `XML`, `INI`, `Ren'Py .rpy`, `XLSX`, `ODS`), tài liệu (`TXT`, `MD`, `HTML`, `RTF`, `PPTX`), kèm **OCR ảnh (`Ctrl+V`)**, **khung OCR trực tiếp trên màn hình (Live Overlay)** và **tách phụ đề SRT từ Video/Audio (Whisper)**.
- **Xuất PDF giữ nguyên bố cục:** giữ nguyên tranh minh họa màu và bố cục trang gốc (cuốn 551 trang nén gọn còn `~11 MB`).
- **Bảo vệ chi phí & QA 0đ:**
  - Quét QA miễn phí 0 token (sót chữ gốc, thiếu mã game/sub, dòng trống, độ dài bất thường).
  - Kiểm tra nhất quán đúng ranh giới từ (không bắt nhầm từ con gây dịch lại oan).
  - Hỗ trợ nhiều API key luân phiên & tự đổi key khi `429`, dừng ngay khi hết số dư (`HTTP 402`), và **Circuit Breaker** tự tạm dừng khi lỗi 5 đoạn liên tiếp.
- **Trải nghiệm desktop mượt mà:**
  - Vỏ **Tauri v2 + Rust** nhẹ, tự bật/tắt backend Python gọn gàng.
  - Bộ chọn **42 thể loại** có tìm kiếm, tự thêm thẻ riêng & cảnh báo khi chưa gắn thẻ.
  - Tự động lấy **ảnh bìa & tóm tắt** từ tệp đầu tiên (EPUB / PDF / ảnh / text).
  - **Xuất file 1-click** vào thư mục mặc định & tên mặc định (không phải bấm Save As liên tục).
  - **Thông báo Windows + âm thanh chime** (có nút chuông bật/tắt ở thanh trên cùng).
  - **Thống kê token & chi phí theo từng Dự án / Tệp**.
  - **Đầy đủ 5 ngôn ngữ giao diện:** `EN`, `VI`, `JA`, `KO`, `ZH` (`933/933` khóa khớp 100%).

---

## 🚀 Bắt đầu nhanh

### Yêu cầu môi trường
- **Python 3.11+**
- **Node.js 20+** và `npm`
- **Rust / Cargo** (để chạy / đóng gói bản Tauri v2)
- **WebView2 Runtime** (có sẵn trên Windows 10/11)

### 1. Cài thư viện Backend
```bash
cd backend
pip install -r requirements.txt
```

### 2. Cài thư viện Frontend
```bash
cd frontend
npm install
```

### 3. Chạy thử bản Desktop (Tauri v2)
```bash
cd frontend
npm run tauri:dev
```
> Tauri sẽ tự khởi động backend Python (`backend/main.py`) ở chế độ nền nếu cổng `8000` chưa mở, và tự tắt sạch khi bạn đóng cửa sổ app.

### 4. Đóng gói file cài đặt Windows (`.msi` / `.exe`)
```bash
cd frontend
npm run tauri:build
```

### 5. Chạy kiểm thử
```bash
# Kiểm thử backend & đánh giá dịch offline
cd backend
pytest tests/ -q
python eval/run_eval.py --offline

# Kiểm tra TypeScript, build Vite & quy chuẩn giao diện
cd frontend
npm run build
npm run check:ui
```

---

## 📂 Cấu trúc thư mục mỗi dự án

```text
<thu-muc-du-an>/
├── config.json          # Thông tin dự án, thể loại, cấu hình AI riêng (nếu có)
├── cover.jpg            # Ảnh bìa tự trích từ file đầu tiên hoặc tự tải lên
├── source/              # Tệp nguồn đã nhập & dữ liệu tách đoạn (chunks)
├── translated/          # Kết quả bản dịch từng tệp
├── knowledge/           # Từ điển, wiki, văn phong, tóm tắt, scene_state, cache
├── memory/              # Ghi nhớ dạng Markdown dễ đọc
├── sessions/            # Điểm lưu phiên dịch (checkpoint) để tiếp tục
└── exports/             # Thư mục xuất file 1-click mặc định
```

---

## 📖 Tài liệu chi tiết
- [Hướng dẫn sử dụng (Tiếng Việt)](./Docs/USER_GUIDE.vi.md)
- [User Guide (English)](./Docs/USER_GUIDE.md)
- [Kế hoạch chuyển vỏ Tauri v2](./Docs/TAURI_MIGRATION_PLAN.md)
- [Lộ trình tính năng](./Docs/COMPETITIVE_ROADMAP.md)
