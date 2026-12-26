# Kế hoạch: Soát – Cải thiện bản dịch

## Mục tiêu

Tách dịch và biên tập thành hai bước rõ ràng. **Dịch** tạo bản nháp từ văn bản gốc sang ngôn ngữ đích. **Soát – Cải thiện** sử dụng bản gốc, bản nháp và memory liên quan để chỉnh xưng hô, tính nhất quán và câu văn, đồng thời giữ nguyên ý và cấu trúc cần thiết.

Đây là kế hoạch thiết kế, chưa phải tính năng đã hoàn thành.

## Hiện trạng cần kế thừa

Dự án đã có `Humanizer` (soát văn theo chunk), chế độ chạy sau dịch hoặc chạy song song, cùng kiểm tra nhất quán. Cần khảo sát và tái sử dụng những phần phù hợp; không tạo một pipeline trùng lặp. Hiện có những đường chạy ghi kết quả đã chỉnh vào output, nên phải thiết kế chuyển đổi và tương thích với phiên cũ cẩn thận.

## Trải nghiệm đề xuất

1. Người dùng dịch và có bản nháp; chọn file, chương hoặc chunk đã dịch để soát.
2. Chọn mục tiêu: xưng hô và quan hệ, thuật ngữ, câu văn tự nhiên, hoặc tất cả; có thể thêm chỉ dẫn. Hiển thị model, phạm vi và ước lượng chi phí khi có dữ liệu.
3. Director/context builder chọn memory phù hợp; AI biên tập so sánh gốc với nháp, chỉ đề xuất sửa; giữ tên và thuật ngữ khóa, placeholder, số, định dạng và mốc thời gian phụ đề.
4. Hiển thị bản gốc, bản nháp và bản đề xuất cạnh nhau; đánh dấu thay đổi và cảnh báo. Người dùng chấp nhận hoặc từ chối từng đoạn, chương hay toàn bộ.
5. Chỉ sau khi áp dụng mới cập nhật bản đang dùng để xuất. Giữ lại bản trước đó để hoàn tác và lịch sử; không ghi đè sửa tay chưa được xác nhận.

## Quy tắc và dữ liệu

- Không tự ý thêm, bỏ hoặc thay đổi ý; không dịch lại hoàn toàn trừ khi cần sửa lỗi, vẫn phải cho người dùng duyệt.
- Theo từng item ổn định: giữ số lượng, thứ tự và mapping; phụ đề giữ thời gian và cấu trúc. Nếu kiểm tra thất bại thì giữ nguyên bản nháp và báo lỗi từng đoạn.
- Lưu đề xuất riêng theo project/file/session/chunk/item: nội dung trước, sau, phiên bản hoặc hash nguồn và nháp, trạng thái duyệt, model, thời điểm, lỗi; không ghi khóa API.
- Khi nháp hoặc memory thay đổi sau khi tạo đề xuất, cảnh báo đề xuất cũ và yêu cầu tạo lại hoặc xác nhận sau khi xem chênh lệch. Xử lý ghi đồng thời để không làm mất sửa tay.
- Tạm dừng/tiếp tục theo checkpoint, thử lại mục lỗi; hiển thị tiến độ, chi phí thực tế hoặc ước tính, và cho phép hủy an toàn.

## Phân kỳ thực hiện

1. Khảo sát Humanizer, đường lưu output/session/export và chỉnh sửa tay; xác định bản nháp chuẩn và hành vi migration, bổ sung bài kiểm tra hồi quy.
2. Xây dựng API tạo/đọc đề xuất, lưu phiên soát và checkpoint độc lập; kết hợp context memory và kiểm tra cấu trúc.
3. Xây dựng giao diện chọn phạm vi, tiến độ và so sánh; hỗ trợ duyệt theo đoạn và hoàn tác.
4. Tích hợp export và các bản dịch cũ; kiểm thử truyện, phụ đề, dự án lớn, mất kết nối, khởi động lại, thay đổi bản nháp trong khi soát và giới hạn chi phí.
5. Sau khi xác minh tương thích, điều chỉnh tùy chọn humanize hiện tại để phân biệt rõ dịch nháp và soát; không tự động bỏ tính năng cũ trước khi có đường nâng cấp.

## Tiêu chí hoàn thành

- Người dùng có thể chỉ dịch, hoặc chủ động soát phần đã dịch mà không cần dịch lại.
- Có thể xem, duyệt và hoàn tác; lỗi và gián đoạn không làm mất bản nháp hoặc sửa tay.
- Kiểm tra tự động phát hiện sai mapping, placeholder và mốc thời gian; kết quả không hợp lệ không được áp dụng.
- Model, tiến độ và lỗi được hiển thị rõ; memory được chọn lọc và thuật ngữ khóa được tôn trọng.

## Quyết định cần chốt trước triển khai

Chọn model mặc định cho bước soát; chính sách lưu phiên bản và giới hạn dung lượng; mức tự động áp dụng (đề xuất mặc định là cần duyệt); có chạy song song với dịch hay chỉ bắt đầu theo yêu cầu.
