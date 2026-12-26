# Maya-san TL — Hướng dẫn sử dụng (Tiếng Việt)

> Hướng dẫn chi tiết từng bước để dịch Light Novel, PDF, phụ đề phim/anime, script game và ảnh chụp bằng **Maya-san TL**.  
> Xem bản tiếng Anh tại [User Guide (English)](./USER_GUIDE.md).

---

## 1. Khởi động lần đầu & cấu hình AI

1. Mở app (`npm run tauri:dev` hoặc bản cài đặt **Maya-san TL**). Backend Python sẽ tự động chạy nền.
2. Vào mục **Cấu hình AI (AI Providers)** ở thanh bên trái.
3. Chọn phạm vi cấu hình:
   - **Mặc định Global:** áp dụng tự động cho **mọi dự án** chưa chỉnh riêng.
   - **Riêng cho dự án:** tùy biến riêng cho từng truyện (có nút **↺ Dùng lại mặc định Global** để hoàn nguyên 1 click).
4. Chọn nhà cung cấp AI:
   - **Cloud API** (DeepSeek, OpenAI, Gemini, Anthropic, OpenRouter hoặc endpoint tương thích):
     - Nhập API key. *Mẹo:* có thể nhập **nhiều API key cách nhau bằng dấu phẩy** để tự xoay vòng & đổi key khi gặp lỗi `429`.
     - Bấm **Fetch** cạnh ô **Model** (**hoạt động ngay cả khi chưa tạo/mở dự án!**). Các model lấy về sẽ hiện thành thẻ bấm chọn 1-click (có ô lọc tên nếu > 8 model).
   - **Local AI (0đ / Offline):** bấm **Quét Local AI** để tự nhận diện model **Ollama (`:11434`)** hoặc **LM Studio (`:1234`)** đang chạy trên máy.
5. **Thiết lập gợi ý (nhanh – ngon – rẻ với DeepSeek V4 Flash):**
   - Chọn **Dùng chung** cho gọn, hoặc **Riêng từng vai trò** (Director dùng model mạnh, Translator dùng model nhanh/rẻ).
   - `Thinking`: để **Auto** cho vai trò Dịch (tránh bỏ sót câu khi dịch lô). Các bước *DirectorDelta*, *Humanizer*, và *ConsistencyPass* đã tự khóa tắt suy luận để tiết kiệm token.
   - `Temperature`: `0.3–0.6` (thấp = giữ sát thuật ngữ, cao = văn phong linh hoạt hơn).
6. Bấm **Lưu cấu hình AI**.

---

## 2. Dịch nhanh (không cần tạo dự án)

Ngay tại màn hình **Trang chủ**:
- Chọn 1 trong 3 chế độ: **Instant (0đ)** (dịch máy offline / VietPhrase), **Quick AI** (1 lượt nhanh), hoặc **Story AI**.
- **OCR ảnh chụp:** bấm **`Ctrl+V`** ở bất kỳ đâu trên trang chủ (hoặc bấm **OCR Image**) để đọc chữ trong ảnh và dịch ngay.
- **Live Overlay:** bấm **Live Overlay** để mở khung OCR nổi trong suốt trên màn hình khi chơi game / visual novel.

---

## 3. Tạo dự án & gắn thẻ thể loại

1. Bấm **+ Dự án mới** ở góc trên bên phải.
2. Nhập **Tên dự án** và chọn thư mục cha — app sẽ **nhớ thư mục cha** và tự động tạo tên thư mục con theo tên dự án (vẫn sửa tay được).
3. Chọn **Ngôn ngữ nguồn** (khuyên dùng `AUTO`) và **Ngôn ngữ đích** (hỗ trợ 22 ngôn ngữ).
4. **Gắn ít nhất 1 thẻ thể loại** trong khung cuộn **GenreTagPicker** (42 thể loại chia 6 nhóm, có ô tìm kiếm và gõ thẻ mới + nhấn `Enter`):
   - *Rất quan trọng:* nếu bỏ trống thể loại, app hiện cảnh báo vàng và dùng chế độ trung tính. Gắn đúng thẻ (`Isekai`, `Light Novel`, `Tiên hiệp`, `Kiếm hiệp`, `Game UI`, `Phụ đề`, `Kỹ thuật`…) giúp AI dùng đúng xưng hô, văn phong và đỡ tốn token.
   - Nếu gắn nhiều thẻ (ví dụ `Fantasy` + `Isekai`), app tự ưu tiên thẻ đặc thù (`Isekai`).
5. **Ảnh bìa & Tóm tắt:** có thể để trống — Maya-san TL sẽ **tự trích xuất** từ tệp đầu tiên bạn nhập vào (bìa/mô tả EPUB, ảnh trang 1 PDF, ảnh thường hoặc đoạn mở đầu).

---

## 4. Nhập nguồn tài liệu

Trong tab **Dịch thuật** của dự án, bấm **Nhập nguồn ▾** (hoặc kéo-thả thẳng file vào khung làm việc):
- **Chọn file:** `EPUB`, `PDF`, `DOCX`, `TXT`, `MD`, `SRT`, `ASS/SSA`, `VTT`, `JSON`, `YAML`, `CSV`, `PO`, `XML`, `INI/Properties`, `RPY`, `XLSX`, `ODS`, `HTML`, `RTF`, `PPTX` và ảnh.
  - Trên bản Tauri, file được đọc trực tiếp từ ổ cứng (không qua Base64). PDF chữ thường tự bỏ qua OCR trang tranh/trắng → cuốn 551 trang chỉ mất **`~1.75s`**.
- **Chọn cả thư mục:** quét đệ quy thư mục game, sub, truyện và giữ nguyên cấu trúc khi xuất.
- **Dán văn bản / Lấy từ Web (URL):** dán trực tiếp hoặc tải chương từ đường link.
- **Video / Audio → Phụ đề:** tự tách file `.srt` bằng Whisper.

Trong lúc chờ nhập, tách phụ đề hoặc xuất file, **thẻ nổi Maya-san (Floating Busy Card)** sẽ hiện rõ trạng thái và biểu cảm thay vì chỉ xoay nút.

---

## 5. Dịch thuật & theo dõi tiến độ

1. Chọn tệp cần dịch (có thể lọc theo từng **Chương**).
2. Bấm **Ước lượng** để xem trước số token, khoảng chi phí và thời gian dự kiến của 3 chế độ.
3. Bấm **Dịch thử 1 chunk** để kiểm tra nhanh văn phong trước khi dịch cả cuốn.
4. Bấm **Dịch tất cả** (hoặc **Batch Translate (-50%)** nếu nhà cung cấp hỗ trợ Batch API).
   - Có thể chuyển sang tab khác thoải mái — tác vụ vẫn chạy nền.
   - **Thông báo Windows + âm thanh chime** sẽ báo ngay khi dịch xong hoặc gặp lỗi (bật/tắt nhanh bằng biểu tượng **Chuông** ở thanh trên cùng).
   - **Circuit Breaker:** tự dừng ngay khi gặp lỗi hết tiền (`HTTP 402`) hoặc lỗi liên tiếp **5 đoạn** để không đốt request oan.

---

## 6. Kiểm tra, chỉnh sửa & thao tác nhanh ("Word mini")

- **Sửa trực tiếp:** bấm vào bất kỳ đoạn nào ở khung **Bản dịch** để sửa (tự động lưu).
  - **`Ctrl+I`**: in nghiêng (`*chữ*`) · **`Ctrl+B`**: in đậm (`**chữ**`).
- **Menu nổi khi bôi đen:** bôi đen cụm từ (`2–80` ký tự) ở khung Nguồn hoặc Bản dịch để bấm nhanh **Khóa thuật ngữ** · **Tìm & Thay** · **Copy**.
- **Copy cả đoạn:** bấm nút **Copy** trên thanh tiêu đề khung `BẢN DỊCH` để chép toàn bộ chunk hiện tại.
- **QA (0đ):** tự quét miễn phí các lỗi sót chữ gốc, dòng trống, thiếu mã game/sub, độ dài bất thường — có xem trước Diff trước khi áp dụng câu dịch lại.
- **Phím tắt:** `Alt + ← / →` chuyển đoạn · `Ctrl + F` mở Tìm & Thay.
- **Đọc (Reader View):** chế độ đọc sạch đẹp kèm nút **Trau chuốt thông minh**.
- **Bộ nhớ (Memory):** quản lý nhân vật, quan hệ, cốt truyện và **Nhập/Xuất từ điển CSV/JSON**.

---

## 7. Xuất file 1-click (mặc định không hỏi lại)

1. Bấm **Xuất gốc (.PDF/.EPUB/…)** để xuất ngay đúng định dạng đầu vào, hoặc mở **Nhập & Xuất** để chọn hơn 20 định dạng (đơn ngữ hoặc song ngữ).
2. **Thư mục & tên file mặc định:** mặc định app lưu thẳng vào `<thư-mục-dự-án>/exports/` (hoặc thư mục mặc định bạn chọn 1 lần) với tên `<Tên dự án> - <Tên file>.<định dạng>` — **bấm là xuất luôn, không bật hộp thoại Save As**.
   - Tích chọn **"Hỏi nơi lưu mỗi lần"** nếu muốn tự chọn đường dẫn từng lần.
3. Khi xuất xong, thẻ Maya-san hiện nút **Mở tệp / Mở thư mục** 1 click.
4. Với **PDF**, bật *Giữ bố cục gốc* để giữ nguyên tranh minh họa màu và bố cục sách (551 trang nén gọn còn `~11 MB`).

---

## 8. Xem token, chi phí & đổi ngôn ngữ giao diện

- Mở bảng **Chi phí & Token (UsageCostPanel)**:
  - **Lịch sử (History):** giờ gọi, **Dự án / Tệp**, model, vai trò, token vào/ra/cache và chi phí.
  - **Theo dự án / tệp:** tổng chi phí, số lượt gọi và **% cache hit** cho từng cuốn truyện & từng tệp.
  - **Theo model:** tổng hợp và tùy chỉnh bảng giá riêng.
- **Ngôn ngữ giao diện:** đổi giữa **Tiếng Việt**, **English**, **日本語**, **한국어**, **简体中文** ngay trên thanh trên cùng (đủ **933/933 khóa** cho cả 5 ngôn ngữ).

---

## 9. Xử lý sự cố thường gặp

| Lỗi / Tình huống | Cách xử lý |
|---|---|
| `Chưa kết nối AI Provider` | Kiểm tra API key & Base URL trong **Cấu hình AI**, bấm **Fetch** để kiểm tra kết nối. |
| `HTTP 402` / tự tạm dừng sau 5 lỗi | Nạp thêm số dư hoặc đổi API key/provider rồi bấm **Tiếp tục (Resume)**. |
| Sai xưng hô / lẫn kính ngữ | Kiểm tra đã gắn đúng **thẻ thể loại** (vd `Isekai`, `Tiên hiệp`, `Game UI`) và khóa thuật ngữ quan trọng bằng **Khóa thuật ngữ**. |
| Cổng `8000` đang bận | Chạy `stop-backend.bat` hoặc tắt tiến trình Python cũ rồi mở lại app. |
| Muốn tắt thông báo & âm thanh | Bấm biểu tượng **Chuông** ở góc phải thanh trên cùng. |
