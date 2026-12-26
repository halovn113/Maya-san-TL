# Phản hồi đặc tả tối ưu văn phong và mô tả pipeline hiện tại

Ngày đối chiếu: 2026-11-30.
Đối tượng đọc: bên tư vấn chất lượng dịch và bên đề xuất tối ưu token.
Phạm vi: dịch truyện dài, đặc biệt English → Vietnamese / Light Novel; không phải tài liệu quy chế ORADO.
Trạng thái: đối chiếu code và dữ liệu cục bộ, chưa thử nghiệm chất lượng bằng lượt gọi AI mới. Tài liệu này không thay đổi code hoặc memory dự án.

## 1. Kết luận

Có thể phát triển tiếp ba hướng: prompt Pass 1 gọn và trung thành hơn; biên tập chọn lọc; cắt context thừa theo ngân sách. Không nên áp nguyên toàn bộ spec.

Các tỷ lệ ~120 token/request, giảm 60–70%, 40–50% và 20–30% hiện là giả thuyết, không phải kết quả đo trên ứng dụng. Không thể cộng các tỷ lệ giảm này: chúng tác động lên những phần khác nhau và có phần chồng lấn.

Đề nghị thiết kế dựa trên pipeline đang có, thay vì giả định ứng dụng gửi raw XML, chưa có glossary, chưa có context hoặc chưa có bước biên tập.

## 2. Đúng bài toán đang cần giải

Người dùng muốn bản dịch truyện:
- Đúng nghĩa, không thêm hình ảnh/hành động/cảm xúc ngoài nguồn.
- Tên riêng, thế giới quan và danh hiệu nhất quán nhưng vẫn phân biệt từ đa nghĩa.
- Xưng hô đúng người nói, người nghe và quan hệ tại thời điểm của cảnh.
- Có thể rà lại các đoạn đầu khi thông tin rõ hơn xuất hiện ở đoạn sau, không tiết lộ trước nội dung truyện.
- Văn phong Việt tự nhiên, không phải đồng loạt thay từ bằng từ mạnh hoặc hoa mỹ hơn.
- Chi phí hậu kỳ thấp hơn việc đọc và viết lại toàn truyện bằng AI.
- Giữ nguồn, bản dịch hiện có, lịch sử khôi phục và khả năng duyệt từng đề xuất.

Đây là hai bài toán hậu kỳ khác nhau:
1. **Rà ngược nội dung:** sửa hiểu sai nhờ thông tin xuất hiện muộn.
2. **Biên tập văn phong:** làm cách diễn đạt tự nhiên hơn sau khi nghĩa đã ổn định.

Không đánh đồng chúng thành một bộ regex hay một lượt Humanize không giới hạn.

## 3. File thử nghiệm thực tế và giới hạn đối chiếu

Lượt ODT v2 đã kiểm tra được import từ **PDF tiếng Anh**, rồi xuất DOCX bằng exporter dựng lại. Manifest ghi `format=pdf`, `preserves_source=false`.

Hai file DOCX nguồn/đích bên review cung cấp không chứng minh đây là lượt dịch DOCX bảo toàn nguồn. Đối chiếu XML cho thấy nguồn DOCX có 13.845 paragraph, đích có 6.623 paragraph; khác số paragraph không tự chứng minh mất nội dung vì PDF đã được parser phân đoạn lại. Nhưng cũng không thể dùng cặp này để khẳng định XML/layout được bảo toàn nguyên vẹn.

Trong dữ liệu chunk hiện tại có lỗi thật:
- Tên nhân vật `Crystal` có lúc thành `Pha Lê`, nhiều chỗ khác vẫn là `Crystal`.
- `magic crystal` → `pha lê ma pháp` lại đúng theo nghĩa vật chất. Không được thay toàn cục.
- `The Steel Dragon King, Crystal` chứa cả danh hiệu lẫn tên riêng; `Thép Long Vương, Crystal` không phải bằng chứng tên Crystal bị đổi thành danh hiệu.
- Các chuỗi `€kQpter`, `TQble Of €Ohtehts` có trong DOCX tiếng Anh riêng, nhưng không tìm thấy hai chuỗi đó trong nguồn PDF đã parse và bản dịch VI_v1 được đối chiếu. Chưa xác nhận lỗi rò OCR này ở lượt dịch thực tế.
- Memory có các mô tả/alias nhân vật rời rạc và xưng hô khác nhau; cần xác minh danh tính/cảnh, không tự gộp bằng tên gần giống.

## 4. Kiến trúc hiện tại: những gì đã có

### 4.1. Dịch stateless nhưng không bỏ memory

Translator không giữ lịch sử hội thoại. Context được dựng lại từ file memory/knowledge trên disk. Đây là thiết kế chủ ý; đổi thành cuộc hội thoại dài không tự giải quyết drift và làm token tăng.

`backend/knowledge/knowledge_compiler.py`:
- Chọn dictionary liên quan đến chunk, hiện giới hạn 15 entry trước các bước cắt ngân sách.
- Chọn nhân vật/thực thể, summary, style và các kiến thức liên quan.
- Có giới hạn dictionary/wiki, nhưng chưa phải phép đo token chính xác cho toàn request.

`backend/translation/translation_loop.py`:
- Glossary đã là text ngắn từng dòng, không phải toàn bộ JSON database gửi vào model.
- Thông tin nhân vật gồm voice, self_term và address_default.
- Thuật ngữ **locked** được mask thành `⟦n⟧`, rồi unmask bằng code.
- Đã có tail bản dịch trước. Chế độ Cân bằng mặc định hai item tail, ba chunk song song theo wave; hai item không đồng nghĩa hai câu.
- Các chunk trong cùng wave cùng thấy tail từ wave trước, không phải kết quả tức thời của chunk liền trước.

### 4.2. Khoảng trống liên quan câu ngắn

`backend/translator/text_guards.py:minimal_context` hiện chọn tuyến tối giản cho table/heading hoặc text dài tối đa 80 ký tự.

`backend/translator/translator_ai.py`:
- Tuyến ngắn bỏ context/characters/style/genre để tránh nhãn ngắn bị model mở rộng.
- Điều này phù hợp nhãn bảng nhưng có thể làm mất ngữ cảnh cho lời thoại ngắn trong truyện.
- Batch hiện tách nhóm ngắn/dài; cũng có thể làm mất sự liền kề giữa câu dẫn và lời thoại.

Nên sửa routing theo content type và nhu cầu hội thoại trước khi mặc định thêm Pass 2 để bù cho context bị bỏ ở Pass 1. Không bỏ safeguards dành cho tài liệu cấu trúc.

### 4.3. Prompt văn phong không phải đang trống

`backend/translator/translator_ai.py` đã có naturalness rules, tránh passive calques, genre block và quy tắc English → Vietnamese.

Một số chỉ dẫn hiện tại cũng cần sửa vì có thể khuyến khích thêm nghĩa:
- English block khuyến khích thêm hình ảnh/âm thanh/chất liệu được cho là hàm ý.
- Genre block có ví dụ tăng cường độ từ “rather cold” sang các cách diễn đạt mạnh hơn.
- Humanizer có ví dụ đổi “nhìn” thành “trừng”, “nói” thành “gằn giọng”, v.v.

Đây là các lựa chọn phụ thuộc nguồn/cảnh, không phải phép cải thiện luôn đúng. Chỉ dẫn “giữ nguyên nghĩa” chung chưa đủ để hóa giải các ví dụ khuyến khích cường điệu cụ thể.

### 4.4. Hai bước hậu kỳ hiện có

**Consistency:** có kiểm tra thuật ngữ và một phần xưng hô/quan hệ; coverage chủ yếu dirty chunks, không phải kiểm toán toàn truyện. Term consistency chủ yếu kiểm tra locked terms.

**Humanize:** đã có bước biên tập AI tùy chọn, JSON theo item, có source/draft và safeguards. Không mặc định chỉ chọn thoại. Standalone Humanize hiện bỏ qua chunk có `node_kind` để tránh làm hỏng tài liệu cấu trúc; không được hứa mọi DOCX sẽ được chuốt toàn bộ như prose PDF/TXT.

**Retrospective review mới:** chế độ opt-in trong Improve, dùng dictionary/wiki có provenance xác minh được trong file, người dùng chọn căn cứ, chọn các đoạn trước liên quan, AI tạo đề xuất và người dùng duyệt trước publish. Không tự động chạy sau dịch, không tự khóa glossary/gộp alias, không biên tập phong cách.

Quan trọng: provenance xác minh rằng đoạn nguồn có nhắc keyword, không chứng minh toàn bộ nhận định AI về nhân vật/quan hệ là đúng. Xác nhận của người dùng vẫn cần thiết. Kiểm soát spoiler hiện dựa trên prompt và duyệt source/draft/proposed; không có bảo đảm ngữ nghĩa tuyệt đối bằng code.

### 4.5. Giao thức và bảo toàn nguồn

- Batch dịch đã dùng JSON `[{"i":0,"text":"..."}]` và nhận `[{"i":0,"translation":"..."}]`; không gửi raw Word XML để model dựng lại.
- DOCX mapping v2 có segment paragraph và text-slot markers `⟪R0⟫…⟪/R0⟫`; mapping v1 cũ vẫn được hỗ trợ.
- Physical text slots không đồng nghĩa nguyên một `w:r`.
- Export bảo toàn patch original ZIP/XML, không dựng lại DOCX bằng `python-docx`.
- Ref/marker/order, original hash, protected slots và các guard được kiểm tra. Reviewer DOCX có full paragraph context và patch refs.
- Giữ XML không đồng nghĩa giữ nguyên số trang hoặc đảm bảo từng ý nghĩa vẫn nằm đúng chỗ bold/link; phần ngữ nghĩa còn cần duyệt.

## 5. Đánh giá từng chiến lược của spec

| Chiến lược | Quyết định | Điều chỉnh cần thiết |
|---|---|---|
| Few-shot anti-translationese trong Pass 1 | Nên thử | Thay prompt trùng/mâu thuẫn, không chỉ nối thêm; ví dụ phải cùng nghĩa và có source. Đo tokenizer thực tế, không mặc định 120 token hoặc thay thế hoàn toàn Pass 2. |
| Selective Pass 2 | Hướng phù hợp nhất | Thoại là một tín hiệu chọn, không phải bằng chứng 80% lỗi nằm ở thoại. Cho phép chọn thêm narration có vấn đề, giữ vài câu lân cận chỉ để đọc. |
| Compact glossary/context | Thử sau khi đo | Glossary hiện đã chọn lọc và dạng text. Giữ nghĩa, target scope, case/sense và ưu tiên locked; không hứa giảm 40–50% toàn request. |
| Đổi JSON/run markers sang `<pN>` | Không nên ở giai đoạn này | Không giải quyết khoảng trống văn phong. Chỉ map paragraph không bảo toàn phân bố bold/italic/link/controls; không dựng lại source-preserving DOCX từ Paragraph. |
| Regex ép glossary và chuốt toàn văn | Không áp tự động | Không giải nghĩa đa nghĩa hoặc người nói. Chỉ dùng lint/đề xuất có duyệt; normalization kỹ thuật phải có phạm vi và tests riêng. |

### 5.1. Few-shot: giữ nghĩa trước “đắt chữ”

Ví dụ spec đổi “thanh kiếm được rút ra bởi anh ấy” thành “tay rút phăng thanh kiếm”. Từ “phăng” bổ sung tốc độ/sắc thái mà câu đầu không chứng minh. “Anh ấy” thành “hắn” cũng đổi register.

Mẫu an toàn hơn cần **source + draft + revision**. Chỉ sửa cú pháp dư thừa; giữ cường độ, thì/aspect, phủ định, chủ thể, mức lịch sự. Câu bị động có thể là lựa chọn chủ ý để giữ tác thể chưa rõ; không cấm mọi “bị/được”. Đại từ chỉ được lược khi người đọc vẫn xác định rõ chủ thể.

Hai ví dụ không thể bảo đảm phần tự sự đã đủ tốt để bỏ toàn bộ rà soát.

### 5.2. Chọn thoại: đo coverage được, chưa suy ra chất lượng

Đã chạy đúng heuristic mẫu lên text nguồn PDF đã parse của ODT, không gọi AI:

| Đại lượng | Kết quả |
|---|---:|
| Tổng item | 7.294 |
| Item heuristic nhận là thoại | 2.912 |
| Tỷ lệ theo item | 39,9% |
| Tổng ký tự nguồn | 826.499 |
| Ký tự nguồn trong nhóm được chọn | 248.662 |
| Tỷ lệ theo ký tự | 30,1% |

Như vậy lượng ký tự nguồn cần đưa vào biên tập có thể giảm khoảng 69,9% trước khi thêm context. **Không phải số token hoặc số tiền giảm 69,9%.** Batch nhỏ, prompt lặp, source+draft, context lân cận và retries có thể làm tiết kiệm thực thấp hơn.

Heuristic có false positives: tên thuật ngữ trong ngoặc kép, dấu gạch liệt kê, dấu gạch diễn giải. Có false negatives: thoại kéo dài qua nhiều paragraph, kiểu dấu địa phương, thoại không ngoặc kép. Phải phân biệt “candidate biên tập” và “xác định speaker”. Không tự suy xưng hô từ dấu ngoặc kép.

### 5.3. Nén context: giữ đúng thông tin chứ không đếm số câu cố định

Một câu cuối có thể không chứa tên người nói hoặc lượt thoại liên quan. Một câu cũng có thể rất dài. Cần giới hạn ngân sách, ưu tiên cảnh/đối thoại gần nhất và cặp nguồn–đích khi cần đối chiếu.

Nguồn không ghi tên người nói ở đoạn hiện tại vẫn có thể cần thông tin từ đoạn trước. “Chỉ lọc theo tên xuất hiện” không đủ.

`Key=Value | Key=Value` chưa chắc ít token hơn bullet lines đáng kể; cũng cần escape dấu `|`, `=`, newline trong dữ liệu. Không bỏ qualifiers quan trọng chỉ để ngắn.

Không dùng `Crystal=Pha Lê` làm glossary chung. Tên riêng cần policy theo sense; `Demon`, `Beast` cũng không có một target duy nhất đúng cho mọi ngữ cảnh.

### 5.4. Regex không phải semantic editor

- Thay target toàn cục có thể đổi crystal vật chất thành tên người và ngược lại.
- “Tất cả mọi thứ” có thể là nhấn mạnh chủ ý; không phải lúc nào cũng cần xóa.
- `\s+([,.!?;:])` khớp cả newline/tab. Chạy trên toàn văn có thể xóa ranh giới dòng hoặc control semantics.
- Các dấu trong code/URL/thời gian/subtitle markup không được chuẩn hóa mù.
- Patch qua nhiều run có thể làm dấu câu hoặc nghĩa rơi vào sai style/link.

Mức an toàn: code phát hiện pattern, hiển thị candidate; chỉ tự sửa quy tắc kỹ thuật thật sự không đổi nghĩa, trong text slot phù hợp, không chạm immutable controls và đã có regression tests.

## 6. Hướng triển khai đề nghị để bên tư vấn phản biện

### A. Làm Pass 1 đúng hơn trước

1. Rút prompt mâu thuẫn, bỏ chỉ dẫn thêm imagery/cường độ khi nguồn không có.
2. Bổ sung vài ví dụ ngắn có source, trung thành nghĩa, scope novel/VI; không áp văn phong truyện lên phụ đề hay tài liệu kỹ thuật.
3. Giữ character/scene context tối thiểu cho thoại ngắn, tách khỏi minimal routing dành cho labels.
4. Giữ prompt ổn định; glossary/tail động ở phần user/reference để tái sử dụng prefix cache khi provider hỗ trợ.

### B. Rà ngược đúng nghĩa

Giữ luồng hiện có: xem căn cứ → xác nhận → xem phạm vi → review → duyệt. Không thay bằng regex glossary. Cần cải thiện nguồn bằng chứng/alias về sau nếu memory cũ không đủ; không giả định feature đã tự khám phá mọi identity reveal.

### C. Selective style review sau rà ngược

- Các chế độ đề nghị: “Thoại”, “Đoạn có dấu hiệu sượng”, “Phạm vi người dùng chọn”; full review vẫn tùy chọn.
- Bộ lọc code chỉ chọn nghi vấn, không tự sửa nghĩa/xưng hô.
- Batch các item tương thích, có stable IDs và vài đoạn context chỉ đọc; không merge/split item output.
- Model trả [] nếu không cần sửa hoặc chỉ trả changed items với reason. Không yêu cầu viết lại mọi item được chọn.
- Giữ source/draft/đề xuất và duyệt; CAS/revision, protected slots, số/mã, glossary và usage/time dùng cơ chế sẵn có.
- Sửa nội dung theo evidence và chuốt văn phải phân loại riêng để người dùng biết đang trả phí cho việc gì.

Đây là **đề nghị tiếp theo**, chưa phải tính năng selective style đã được triển khai.

## 7. Cách đo token và nghiệm thu

Không lấy các khoảng ước lượng từng trao đổi làm benchmark. Cần so cùng corpus, model, cấu hình, budget output, cache và policy retry.

Ghi riêng cho từng phase:
- Input uncached/cached theo usage provider.
- Output, reasoning nếu provider có báo và định nghĩa đếm rõ.
- Số item/ký tự/tokens thực sự review, số output changed/unchanged.
- Retry/fallback/error, tỷ lệ safe-apply, thời gian xử lý.
- Cost theo model/rate snapshot, không gộp số token thành tiền bằng một hệ số chung.

**Duyệt và áp dụng hiện bằng code, 0 AI token.** Retrospective đã tạo bản sửa trong lượt review, không có bước “duyệt sửa bằng AI” độc lập bắt buộc.

So ít nhất các cấu hình:
1. Baseline Pass 1 hiện tại.
2. Pass 1 prompt/routing đã sửa, không Pass 2.
3. Cấu hình 2 + selective style.
4. Cấu hình 2 + full Humanize làm mốc đối chiếu, chỉ chạy khi người dùng duyệt ngân sách.

Bộ mẫu cần có thoại, narration, chuyển cảnh, hồi tưởng, speaker không rõ, thuật ngữ đa nghĩa, names, punctuation/controls, DOCX mixed-style và đoạn ngắn. Có mẫu ngoài dialogue để đo lỗi bị bỏ sót. Giữ tập đánh giá riêng, không chỉ chấm những ví dụ dùng để chỉnh prompt.

Tiêu chí chất lượng: không thêm/bớt nghĩa, không tăng cường cảm xúc vô căn cứ, speaker/xưng hô đúng cảnh, không lộ spoiler, tên/sense đúng, style tự nhiên hơn, refs/controls/export nguyên vẹn. Tiết kiệm token nhưng làm sai nghĩa không được coi là đạt.

## 8. Những điều cần bên tư vấn trả lời trong bản đặc tả sửa lại

1. Các tỷ lệ tiết kiệm dựa trên corpus, tokenizer, model và phép đo nào? Có tính prompt/context/retry và output không?
2. Làm sao phân biệt tên riêng với từ thường mà không khóa sai `Crystal` và các thuật ngữ đa nghĩa?
3. Làm sao giữ người nói/người nghe và quan hệ theo cảnh, không ép đại từ từ giai đoạn sau?
4. Detector thoại xử lý quoted terms, lists, multiline dialogue và cảnh không có tên riêng ra sao?
5. Few-shot có source để chứng minh không thêm nghĩa không? Đã loại chỉ dẫn sáng tác thêm khỏi prompt hiện tại chưa?
6. Cơ chế changed-only có ổn định IDs/markers, validation và giữ nguyên khi model thất bại không?
7. Có thể reuse approval/revisions và original-XML patch hiện có thay vì thiết kế lại file protocol không?

## 9. Điểm vào code để tránh đề xuất trùng

- `backend/translator/translator_ai.py`: prompts, short/full routing, batch JSON, quality guards.
- `backend/translator/text_guards.py`: bypass, minimal context, markers, content validation.
- `backend/translation/translation_loop.py`: glossary masking, cache, character context, wave/tail, checkpoint.
- `backend/knowledge/knowledge_compiler.py`: relevant memory và context budgeting.
- `backend/humanizer/humanizer.py`: optional polish và giới hạn document handling.
- `backend/consistency/consistency_pass.py`: dirty-chunk consistency.
- `backend/translation/retrospective.py`: source-backed late-knowledge review.
- `backend/translation/docx_review.py`, `docx_findings.py`: physical-slot review và approval.
- `backend/parser/source_document.py`: source manifest và original-document patching.
- `backend/translation/file_actions.py`, `backend/orchestration/translation_revision.py`: staging, publish, CAS, revisions.

Tóm lại: ưu tiên **đúng nghĩa ở Pass 1 + context thoại phù hợp + changed-only selective polish**. Không cần đổi sang raw paragraph tags, blanket regex hoặc dựng lại hệ memory để đạt mục tiêu này.
