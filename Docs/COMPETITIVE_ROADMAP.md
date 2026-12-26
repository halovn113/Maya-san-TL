# Maya-san TL — Competitive Feature Roadmap

Tài liệu tổng hợp lộ trình nâng cấp **Maya-san TL** so với các ứng dụng dịch AI mã nguồn mở phổ biến trên GitHub (*LinguaGacha, AiNiee, GalTransl, Translator++, LunaTranslator, PDFMathTranslate / BabelDOC, BallonsTranslator, VideoCaptioner*).

---

## Lợi thế cốt lõi hiện có của Maya-san TL (cần giữ vững & phát huy)
- **Bộ não ngữ cảnh code-only (v0.2)**: `KnowledgeCompiler` (giới hạn 1500 token, không đốt AI gọi RAG), **Pronoun Matrix** (xưng hô tiếng Việt), **Scene State Card**, và **Selective Humanizer** → văn phong văn học mượt mà, nhất quán, tiết kiệm token.
- **Đa định dạng + bảo toàn mã nguồn**: TXT, DOCX, PDF (PyMuPDF), EPUB, SRT/VTT/ASS, JSON/CSV/PO, YAML, XML, INI/Properties, Ren'Py `.rpy`, PPTX giữ bố cục + tự động mask placeholder game/sub (`{0}`, `%s`, `\N[1]`, `<color=...>`, `{\i1}`) bằng `⟦n⟧`.
- **OCR 3 tầng zero-install**: `RapidOCR → Tesseract → Windows Native WinRT OCR` cho file ảnh và PDF scan.
- **Trải nghiệm tinh gọn**: 3 chế độ dịch rõ ràng (`Instant 0đ`, `Quick AI`, `Story AI`) + bộ Mascot chibi Maya-san 8 trạng thái sống động.

---

## Nhóm 1 — Ưu tiên cao nhất *(tác động lớn, nhẹ, đúng bản chất app)*

### 1.1. Dịch song song đa luồng (Concurrency) + Xoay vòng nhiều API Key (Key Pool)
- **Vấn đề**: Hiện tại `TranslationLoop` chạy tuần tự từng chunk để cập nhật `Scene State Card` và `DirectorDelta` (tốt cho `Story AI`). Nhưng ở chế độ `Quick AI` (dịch file game 5.000 dòng, JSON/YAML/CSV, phụ đề, tài liệu độc lập), chạy tuần tự khá chậm.
- **Giải pháp**:
  - Thêm `asyncio.Semaphore(concurrency)` (mặc định `4`, tùy chỉnh `1..12`) cho `Quick AI` và các file không phụ thuộc mạch truyện.
  - Hỗ trợ `api_keys: list[str]` (Key Pool) với round-robin + exponential backoff khi gặp `HTTP 429` / rate limit.
- **Tác động**: Tăng tốc độ dịch file game/sub/tài liệu gấp **5–8 lần**, giảm nguy cơ nghẽn rate-limit.
- **Độ phức tạp**: Thấp–Trung bình (~1–2 ngày).

### 1.2. Dịch hàng loạt cả thư mục (Batch Folder Queue)
- **Vấn đề**: Dự án game thường có hàng chục file `.rpy`/`.json`/`.yaml`, hoặc bộ anime 24 tập `.srt`, bộ truyện 10 tập `.epub` — hiện phải import từng file một.
- **Giải pháp**:
  - Endpoint `POST /api/projects/{id}/import-folder` quét đệ quy thư mục theo danh sách phần mở rộng hỗ trợ, giữ nguyên `relative_path`.
  - Hàng đợi dịch nối tiếp/song song toàn bộ folder + xuất ra đúng cấu trúc thư mục gốc (`exports/<folder_mirror>/...`).
- **Tác động**: Phủ trọn nhu cầu Việt hóa game và dịch series dài tập.
- **Độ phức tạp**: Trung bình (~2 ngày).

### 1.3. 1-Click Kết nối Local AI (Ollama / LM Studio Auto-Detect)
- **Vấn đề**: Đã có `OpenAICompatibleProvider` và `LlamaCppProvider`, nhưng người dùng phổ thông phải tự gõ URL/model.
- **Giải pháp**:
  - Thêm endpoint `GET /api/providers/discover-local` tự ping `http://localhost:11434/api/tags` (Ollama) và `http://localhost:1234/v1/models` (LM Studio), hiển thị danh sách model sẵn có chỉ với 1 click trong `ProviderHub`.
  - Thêm preset prompt tối giản cho model local 7B–14B (giảm độ phức tạp hướng dẫn để tránh vỡ định dạng `[i]`).
- **Tác động**: Dịch miễn phí 100% offline, bảo mật dữ liệu, dễ tiếp cận với người mới.
- **Độ phức tạp**: Thấp (~1 ngày).

---

## Nhóm 2 — Mở rộng theo ngách chuyên sâu *(làm theo nhu cầu thực tế)*

### 2.1. Xuất PDF giữ nguyên bố cục / hình ảnh / bảng biểu (Layout-Preserving PDF)
- **Tham chiếu**: `PDFMathTranslate` / `BabelDOC`.
- **Giải pháp**: Dùng PyMuPDF (`pymupdf`) lưu bounding-box từng text block khi parse PDF → khi xuất, chèn font tiếng Việt (`Noto Sans` / `Newsreader`) và vẽ đè block đã dịch vào đúng tọa độ (hoặc xuất PDF song ngữ 2 trang kề nhau).
- **Tác động**: Rất mạnh cho sách kỹ thuật, báo cáo, tài liệu học thuật có hình vẽ và bảng.
- **Độ phức tạp**: Cao (~3–4 ngày).

### 2.2. Dịch trực tiếp màn hình game thời gian thực (Live Floating Overlay OCR)
- **Tham chiếu**: `LunaTranslator` / `Translumo`.
- **Giải pháp**: Cửa sổ overlay trong suốt (Electron/Tauri always-on-top) cho phép khoanh vùng khung chữ game → định kỳ chụp vùng màn hình (hash so sánh thay đổi) → gọi `/api/ocr/image` + `Instant` hoặc `Quick AI` → hiển thị phụ đề nổi.
- **Tác động**: Cực kỳ hữu ích cho Visual Novel / JRPG không xuất được text file.
- **Độ phức tạp**: Trung bình–Cao (~2–3 ngày, làm đẹp nhất sau khi lên Tauri v2).

### 2.3. Tách phụ đề từ Video / Audio (Whisper ASR → SRT → Dịch)
- **Tham chiếu**: `VideoCaptioner`.
- **Giải pháp**: Tích hợp tùy chọn `faster-whisper` (hoặc API Whisper) nhận `.mp4`/`.mkv`/`.mp3` → sinh `.srt` gốc → chạy thẳng pipeline dịch phụ đề sẵn có của Maya-san TL.
- **Tác động**: Quy trình 1 chạm cho làm phụ đề video/anime/podcast.
- **Độ phức tạp**: Trung bình (~2 ngày, dependency tùy chọn không ép tải nặng).

---

## Nhóm 3 — Ranh giới phạm vi *(Khuyên KHÔNG ôm trọn để giữ app gọn nhẹ)*

### 3.1. Dịch Manga trọn gói (Bubble Detection + Inpainting + Typesetting)
- **Tham chiếu**: `BallonsTranslator` / `Manga-Image-Translator`.
- **Lý do giữ ranh giới**: Đòi hỏi tải nhiều GB model CV/GPU (YOLO bubble detector, LaMa inpainting, manga-ocr), làm phình bộ cài và tăng RAM/VRAM đột biến — đi ngược tiêu chí *"nhanh, nhẹ, gọn"* của Maya-san TL.
- **Giải pháp thay thế tinh gọn (làm ngay)**: Hỗ trợ **dán ảnh chụp màn hình (`Ctrl+V`) / kéo thả ảnh** ngay trên Home để OCR + dịch tức thì (đủ đọc truyện tranh/game/UI cực nhanh mà không cần cài thêm 1 MB model nặng nào).

---

## Thứ tự triển khai khuyến nghị
1. **Giai đoạn hiện tại (Combo 1 + 2)**: Full 8 biểu cảm Maya-san đúng ngữ cảnh + Dán ảnh (`Ctrl+V`) OCR dịch tức thì.
2. **Giai đoạn kế tiếp (UX kiểm soát chất lượng & chi phí)**: Cost & Token Estimator + QA Soát lỗi sau dịch.
3. **Giai đoạn tăng tốc (Nhóm 1)**: Concurrency + Key Pool → Batch Folder Queue → 1-Click Ollama/LM Studio.
4. **Giai đoạn đóng gói nhẹ**: Chuyển vỏ sang **Tauri v2** (theo `Docs/TAURI_MIGRATION_PLAN.md`), sau đó cân nhắc Nhóm 2 (Overlay OCR / Layout PDF / Whisper).
