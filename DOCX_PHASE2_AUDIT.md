# Đối chiếu report DOCX Phase 2 và giới hạn sửa tự động

Ngày kiểm tra: 2026-11-29. Phạm vi: project `Test_Project_From_Session`, mã nguồn hiện tại và report Phase 2 do người dùng cung cấp. Đây là kết quả kiểm tra, không phải xác nhận đã triển khai các sửa đổi bên dưới.

## 1. Kết luận

Các lỗi ngữ nghĩa, ranh giới run và dấu câu nêu trong report có bằng chứng trong bản xuất hiện tại. Tuy nhiên:

- Không đủ cơ sở kết luận pipeline đã hết lỗi 100% từ một tài liệu.
- Tài liệu kiểm tra có **18 bảng XML cấp body**, không phải 11. Có thể report chỉ đếm một nhóm bảng, nhưng không nêu tiêu chí.
- Project vẫn dùng **source mapping v1**, dịch theo từng text run. Bản dịch lại này chưa chứng minh chất lượng của mapping paragraph v2.
- Exporter hiện patch text vào XML gốc, **không ghi đè `paragraph.runs` bằng python-docx** như Task 1 giả định.
- Không nên áp nguyên bộ regex sanitizer hoặc một glossary cố định toàn ứng dụng: chúng có thể làm mất dấu câu, đổi nghĩa, sai ngôn ngữ hoặc sai domain.

## 2. Tài liệu và bằng chứng kiểm tra

Không tìm thấy file có tên `Test Project From Session - Sistem Swiss ORADO_2.docx` trong project test hay file ORADO có hậu tố 2 trong thư mục Downloads. Đã kiểm tra hai bản xuất hiện có; chúng có cùng SHA-256 và chứa các ví dụ đúng như report:

- Nguồn: `backend/data/projects/Test_Project_From_Session/source/e2033100_Sistem Swiss ORADO.docx`.
- Export: `backend/data/projects/Test_Project_From_Session/exports/e2033100_translation_only.docx`.
- Public: `backend/data/projects/Test_Project_From_Session/public/Test Project From Session - Sistem Swiss ORADO.docx`.
- Dữ liệu dịch: `translated/e2033100_translated.json`.
- Mapping: `source/e2033100_chunks.json`, `source_document.version = 1`.

Dấu vân tay phục vụ đối chiếu:

| File | SHA-256 |
|---|---|
| DOCX nguồn | `2cb8061b1390619f470bc75f1719686824afc06866cb510eacc55fb2e6930c52` |
| DOCX export/public hiện tại | `d1b53793a0e611f4e6ce0616d8be06b7a791fc94802e56cd0ee7cc7e18520e5e` |

Kết quả:

- 967 paragraph XML, 18 bảng, 710 ô bảng ở cả nguồn và đích.
- Chỉ ZIP member `word/document.xml` thay đổi.
- XML skeleton nguồn/đích giống nhau khi thay nội dung các `w:t` bằng cùng một giá trị kiểm tra. Các node ngắt dòng, bảng, thuộc tính và thành phần ngoài text vẫn được giữ.
- 947 item dịch; không phát hiện pattern chỉ mục `#<số>.<số>:` trong output kiểm tra.
- Không phát hiện thông báo `No source text ...` trong các item dịch.
- 322 item nguồn thuộc tập số/dải số/dấu câu/mã theo biểu thức kiểm tra: **322/322 giữ nguyên chuỗi**.

Những số liệu này xác nhận tiến bộ so với bản trước, không chứng minh toàn bộ ngữ nghĩa/format đã đúng.

## 3. Đối chiếu từng nhóm lỗi

### 3.1. Ranh giới run: có lỗi thật, nhưng cần phân biệt ký tự và ngắt dòng

#### A. `ĐIỀU 2QUY ĐỊNH...`

Paragraph nguồn có hai text runs:

```text
PASAL 2
KETENTUAN JUMLAH PEMAIN DAN PENGGUNAAN BOT
```

Trong XML, giữa nội dung có `w:br` với `type="textWrapping"`. Bản đích vẫn giữ node này. Phần tiếng Anh tương ứng cũng có ngắt dòng được giữ.

**Kết luận:** khi chỉ nối các `w:t`, chuỗi sẽ trông như `ĐIỀU 2QUY...`, nhưng điều đó không tự chứng minh DOCX bị mất khoảng cách. Có thể lỗi ở preview/app hoặc công cụ trích xuất đã bỏ `w:br`. Cần kiểm tra Word/LibreOffice hoặc renderer trước khi sửa text.

**Không tự làm:** thêm dấu cách giữa hai run bất kể có `w:br`/`w:tab` hay không. Thao tác này không sửa renderer và thay text không cần thiết.

#### B. `Swiss toàn phầnToàn bộ...`

Runs nguồn:

```text
"Format: "
"Full Swiss"
". All rounds are completed, ..."
```

Runs đích:

```text
"Định dạng: "
"Swiss toàn phần"
"Toàn bộ các vòng đấu đều đã hoàn tất, ..."
```

Dấu chấm và dấu cách ở đầu run thứ ba đã mất. Đây là lỗi thực tế tại ranh giới text, không phải một node ngắt dòng có sẵn bị công cụ trích xuất bỏ qua.

**Có thể cải thiện:** giữ/kiểm tra punctuation và whitespace boundary của cả paragraph; model nhìn toàn câu, không dịch ba đoạn độc lập.

#### C. `đượcnâng bàn`

Nguồn có run kết thúc `pemain di-`, tiếp theo run `float`, rồi run ` (digeser)...`.

Bản đích có run kết thúc `sẽ được`, tiếp theo `nâng bàn`, không có dấu cách.

**Kết luận:** khoảng trắng gốc không tồn tại tại vị trí đó vì `di-float` là một từ ghép có dấu nối. Chỉ phục hồi leading/trailing whitespace gốc không đủ sửa bản dịch tiếng Việt. Cần ngữ cảnh paragraph và kiểm tra ranh giới bản đích theo ngôn ngữ; không giả định mọi ranh giới run đều là ranh giới từ.

### 3.2. Dấu câu và lặp: xác nhận được, không nên xóa bằng regex tổng quát

- `AFK Penalty: ` được dịch thành `Hình phạt AFK: `; run sau bắt đầu bằng `If...` nhưng bản dịch tự thêm `: Nếu...`. Dấu hai chấm kép đến từ việc dịch các run riêng lẻ.
- Paragraph Buffer có hai chữ `Nếu`; nguồn chỉ có một `Jika`. Nội dung bị lặp qua ranh giới các run bao quanh `cut-off`.
- Nguồn đã có `dijadwalkan ulang (reschedule)`; cả hai phần bị dịch thành `lên lịch lại`, tạo `lên lịch lại (lên lịch lại)`. Đây là lựa chọn dịch phần chú giải, không nhất thiết là lặp phát sinh vô cớ.

**Có thể cải thiện:** reviewer đọc nguyên paragraph source+draft, đánh dấu lý do rồi đề nghị sửa; giữ nguyên marker/style, validate trước khi ghi. Các sửa dấu câu dựa trên nguồn có thể deterministic nếu chứng minh được ký tự dư/mất, không dùng regex trên text đích đơn độc.

### 3.3. Glossary và đa nghĩa: xác nhận

Ví dụ tìm thấy trong dữ liệu dịch hiện tại:

| Nguồn | Bản dịch đang có | Nhận xét |
|---|---|---|
| `Juru Kunci` | `Juru Kunci` | Chưa Việt hóa; phần tiếng Anh lại dùng `Hạng cuối`. |
| `Juara 1 (P1)` | `Quán quân (P1)` | Có nguy cơ nhầm vô địch giải với đứng đầu bàn. |
| `sisa batu di tangan` | `số đá còn lại trong tay` | Sai domain Domino trong ngữ cảnh này. |
| `di-` + `float` + `... di bawahnya` | `được` + `nâng bàn` + `xuống ... bên dưới` | Bản dịch mâu thuẫn chiều di chuyển. |
| `Table proves why A6 ...` | `Bàn đấu chứng minh vì sao A6 ...` | `Table` ở đây chỉ bảng thống kê, không phải bàn chơi. |
| `final ` + `Full Swiss` + ` standings` | `Swiss toàn phần bảng xếp hạng cuối cùng` | Lỗi sắp xếp cụm từ qua ranh giới run. |

**Có thể làm:** dùng DictionaryManager và locked glossary hiện có cho từng project/ngôn ngữ đích; thêm aliases Indonesia/English cùng target. Không cần tạo một `glossary.json` thứ hai cạnh tranh với kho dictionary hiện tại.

## 4. Những đề xuất KHÔNG áp dụng nguyên trạng và lý do

| Đề xuất report | Quyết định | Lý do / thay thế an toàn |
|---|---|---|
| Tự thêm dấu cách mọi khi hai run giáp nhau đều là `\w` | Không áp dụng toàn cục | Word thường chia một từ thành nhiều run do style/spellcheck. Thêm khoảng trắng làm `turnamen` thành `turn amen`, phá CJK hoặc mã. Cần dựa vào paragraph, source boundaries, ngôn ngữ và control nodes. |
| Khôi phục whitespace biên của run gốc | Chỉ áp dụng có điều kiện | Hữu ích khi nguồn có whitespace bị mất, nhưng không giải quyết `di-float` sang tiếng Việt hoặc đổi trật tự ngữ pháp. Marker contract và `xml:space` phải được xem xét, không chỉ `.strip()`. |
| Xóa mọi dấu `:` đầu dòng | Không áp dụng | Một số run bắt đầu bằng `:` hợp lệ, ví dụ sau nhãn ở run trước. Xóa sẽ mất dấu câu đúng của paragraph. |
| Gộp `:\s*:` mọi nơi | Không áp dụng toàn cục | Có thể phá `::` trong code, C++, path/namespace hoặc ví dụ ký hiệu. Chỉ sửa khi paragraph/source xác nhận đó là dấu nhân đôi sai. |
| Xóa mọi cụm `(X)` nếu trước nó cũng là `X` | Không áp dụng toàn cục | Ngoặc có thể là chú giải/song ngữ/công thức chủ ý của nguồn. Regex có thể nuốt nhầm cụm dài, và bỏ chữ cũng là thay đổi nội dung. Reviewer phải đối chiếu nguồn. |
| Xóa chữ `Nếu` thứ hai trong khoảng 40 ký tự | Không áp dụng | Câu điều kiện lồng nhau có thể hợp lệ: `Nếu A, nếu B xảy ra thì...`. Regex không hiểu cú pháp và có thể đổi logic quy định. |
| Khóa `float` luôn thành một bản dịch | Không áp dụng | Chiều di chuyển phụ thuộc mệnh đề cụ thể. Dùng context rule hoặc khóa cụm đủ rõ như `ke grup ... di bawahnya`; reviewer kiểm tra chiều. |
| Khóa `Table` luôn thành `Bảng` hoặc `Bàn` | Không áp dụng | Tài liệu dùng cả hai nghĩa. Chỉ khóa cụm `Table Winner`, `Scorecard`, hoặc bổ sung rule đa nghĩa theo ngữ cảnh. |
| Áp glossary Domino cho tất cả project | Không áp dụng | `batu` trong tài liệu địa chất có thể thực sự là đá. Glossary cần scope project/domain và target language. |
| Đổi trật tự các run để sửa mọi ngữ pháp | Chưa thể bảo đảm tự động | Đổi thứ tự XML dễ di chuyển hyperlink/bookmark/field/style sang sai nội dung. Cần alignment text và style có validate; không hoán đổi run thô hoặc dồn chữ vào run đầu. |
| Cam kết sửa hết 100% bằng regex/prompt | Không thể cam kết | Không có rule tổng quát chứng minh đúng mọi tài liệu, ngôn ngữ và layout; cần corpus hồi quy + review ngữ nghĩa. |

## 5. Giới hạn hiện tại cần nêu rõ

### Mapping v1 của project test

Project hiện có giữ từng `w:t` làm item riêng. Vì vậy việc dịch lại mà không import lại vẫn có thể gặp thiếu ngữ cảnh và sai ranh giới run.

Không được tự đổi mapping sang v2 rồi áp lại bản dịch v1 theo index: source_ref và đơn vị dịch sẽ khác. Hai đường hợp lệ:

1. **Cải thiện trên v1:** xác minh source hash và từng ref, đối chiếu paragraph lấy từ XML để sửa các run liên quan, vẫn xuất theo mapping v1. Việc mở khóa nút Improve cho trường hợp này là thay đổi riêng; chưa thực hiện trong lần audit này.
2. **Import lại trên bản sao project:** tạo mapping paragraph v2, dịch lại hoặc migrate chỉ khi có alignment kiểm chứng. Không xóa bản cũ hay usage để giả vờ là dự án mới.

### Paragraph v2 không đồng nghĩa ngữ pháp hoàn hảo

Code hiện có nhóm paragraph với marker giữ thứ tự text slots. Nó giúp model thấy cả câu và bảo toàn style, nhưng vẫn ràng buộc thứ tự runs. Cụm tiếng Việt cần đảo trật tự so với nguồn có thể vẫn cần reviewer và text-to-style alignment tốt hơn.

Paragraph phức tạp có field/drawing/tab/break hiện được bảo vệ và giữ nguồn. Đây là giới hạn chủ ý để tránh hỏng cấu trúc; không được mô tả thành đã dịch mọi nội dung DOCX. Đặc biệt paragraph tiêu đề chứa `w:br` có thể rơi vào nhóm này khi import v2.

### Nghĩa chuyên ngành cần quyết định thuật ngữ

Có thể đề xuất `batu/tiles` → `quân` hoặc `quân cờ`, `Juru Kunci` → `Hạng chót`, hạng P1 trong bàn → `Nhất bàn`. Tuy nhiên đây là lựa chọn biên tập/domain. Không tự ghi đè glossary của project thật khi chưa được duyệt.

## 6. Thứ tự cải thiện khuyến nghị

1. Sửa điều kiện Improve: chấp nhận mapping v1 đã xác minh và hiển thị giới hạn rõ bằng locale, không bắt người dùng dịch lại chỉ để mở nút.
2. Renderer/trích xuất phải phản ánh `w:br`, `w:tab`, không tự kết luận mất whitespace từ chuỗi nối `w:t`.
3. Reviewer xử lý **toàn paragraph source+draft**, kể cả bản dịch v1, trả corrections có stable run refs và kiểm tra boundaries trước publish. Chỉ sửa các paragraph lỗi, giữ nguyên phần còn lại.
4. Thêm project glossary đã duyệt, aliases hai ngôn ngữ và context rule cho `float`/`table`; dùng cơ chế locked terms hiện có.
5. Bổ sung hậu kiểm source-aware cho whitespace/punctuation, đưa các trường hợp không chứng minh được thành findings để người dùng duyệt, không silently sanitize.
6. Bổ sung fixtures: ngắt dòng giữa heading, một từ bị chia run, CJK không có space, `di-float`, `. All...`, `AFK: :`, điều kiện lồng `Nếu`, code `A::B`, chú giải song ngữ có chủ ý, đảo trật tự cụm danh từ.

## 7. Trạng thái sau lần kiểm tra

- Đã kiểm tra tài liệu và mã nguồn; ghi báo cáo này.
- Chưa sửa pipeline, chưa mở khóa Improve mapping v1, chưa áp sanitizer, chưa sửa glossary.
- Không thay file nguồn, chunks, bản dịch, memory, cache hoặc usage của project test.
- Không gọi AI/provider hoặc gửi tài liệu ra bên ngoài để kiểm chứng.
- Báo cáo chỉ kết luận trên các file/hash nêu ở mục 2; cần file `_2.docx` nếu muốn xác nhận đó là một bản khác.
