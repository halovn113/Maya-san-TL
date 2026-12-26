# Phản hồi kiến trúc pipeline đa đầu sách

Ngày: 2026-12-02.

Đối chiếu: `translation_pipeline_architecture_guardrails.md`.

Mục đích: thống nhất thiết kế và tiêu chí kiểm chứng trước khi triển khai tiếp. Đây không phải thông báo các tính năng đề xuất đã hoàn tất.

## 1. Kết luận cần thống nhất

Đồng ý tách hai nhóm trách nhiệm:

1. **Xử lý kỹ thuật và xuất bản:** kiểm tra glyph/font, mapping heading/mục lục, refs, controls và tính toàn vẹn của file.
2. **Kiến thức và hiệu đính ngữ nghĩa:** nhân vật, alias, thuật ngữ, xưng hô và thông tin xuất hiện muộn, có bằng chứng và phạm vi cảnh.

Không đồng ý coi mọi regex/normalization là thao tác không đổi nghĩa. Khử lặp, chọn nghĩa kính ngữ, nhận diện scene break từ số và hợp nhất tên là các quyết định có thể làm mất hoặc đổi nội dung.

Không cam kết “giải quyết triệt để”, “100% đầu sách” hay “không cần cấu hình thủ công” khi chưa có corpus và kết quả đo. Mục tiêu thực tế là giảm thao tác thường gặp, giữ nguyên dữ liệu khi không chắc và cho phép duyệt các sửa đổi ngữ nghĩa.

## 2. Hiện trạng ứng dụng để thiết kế không bị lệch

### 2.1. Dịch và memory

- Translator stateless; context được dựng lại từ memory/knowledge trên disk.
- Đã có dictionary theo project/ngôn ngữ đích, wiki nhân vật với `name_variants`, style, summary và các quy ước.
- Glossary được lọc theo nội dung chunk; thuật ngữ locked được bảo vệ bằng `⟦n⟧`.
- Đã có context đuôi và xử lý batch. Chạy song song theo wave không đồng nghĩa mỗi chunk thấy ngay kết quả của chunk liền trước.
- Thoại ngắn trong mạch novel đã được điều chỉnh để không bị cắt context giống nhãn bảng/tiêu đề.
- Không nên tạo `story_bible.json` thành kho dữ liệu có quyền ghi riêng, trùng hoặc mâu thuẫn với dictionary/wiki/style hiện tại. Có thể dùng tên “Story Bible” cho một bản tổng hợp/cache được dựng từ các kho đó.

### 2.2. Hiệu đính

Đã có các luồng riêng:

- **Rà ngược:** dùng kiến thức xuất hiện muộn có provenance xác minh được để đề xuất sửa các đoạn trước liên quan; không tự tiết lộ danh tính hoặc áp quan hệ cuối truyện lên cảnh đầu.
- **Chuốt văn chọn lọc:** chọn ứng viên bằng code, gọi AI theo batch nhỏ, nhận changed-only, lưu tiến độ và cho phép tiếp tục.
- **Approval:** nguồn / bản hiện tại / đề xuất / lý do, áp dụng bằng code, lưu revision và kiểm tra snapshot chống stale.
- **Retry:** có thể rà lại riêng ID các đoạn thất bại bằng nguồn/bản dịch hiện tại; không dùng lại patch cũ.

Các cờ như kính ngữ có khoảng trắng, thuật ngữ còn tiếng Anh, chính tả hoặc ngôi kể nghi vấn không phải bằng chứng chắc chắn câu đó sai. Không có auto-replace toàn văn lúc export.

### 2.3. Định dạng và exporter

- LLM không nhận raw Word XML để dựng lại.
- DOCX bảo toàn nguồn dùng mapping và markers `⟪Rn⟫`, patch text vào ZIP/XML gốc, có kiểm tra refs, hash và protected slots.
- Giữ XML không bảo đảm số trang/ngắt dòng không đổi khi bản dịch dài hơn, cũng không tự chứng minh ý nghĩa được gắn đúng vào bold/link.
- PDF hiện được dựng bằng **ReportLab**, không phải HTML/CSS.
- PDF exporter chọn một font khả dụng, chưa có glyph-coverage preflight và fallback theo từng đoạn ký tự. Trên Windows thường chọn Arial trước; điều đó không bảo đảm đủ chữ CJK.
- Lượt ODT được đối chiếu trước đây import từ PDF rồi xuất file dựng lại. Không nên dùng kết quả đó để khẳng định DOCX nguyên bản được bảo toàn layout.

## 3. Quyết định theo từng đề xuất

| Đề xuất | Hướng xử lý đề nghị |
|---|---|
| Kiểm tra glyph/font PDF | Ưu tiên. Kiểm tra ký tự cần render, font hỗ trợ và cảnh báo thiếu glyph. Tích hợp đúng ReportLab. |
| Non-breaking hyphen cho kính ngữ | Thử ở lớp trình bày khi đã xác minh là kính ngữ và policy cho phép; không tự sửa canonical text toàn cục. |
| Chuẩn hóa khoảng trắng trước hậu tố | Có thể đề xuất dựa trên source; không gộp newline/tab/paragraph hoặc vượt style/link boundary mù. |
| Việt hóa kính ngữ | Policy theo project và trường hợp sử dụng, không quyết định chỉ bằng giới tính. |
| Khử lặp ≥90% | Chỉ gắn cờ; không tự xóa. Phải đối chiếu nguồn và ý định lặp. |
| Số `101`, `10`, `010` thành scene break | Không tự áp. Cần bằng chứng cấu trúc/vị trí/style; không nhận diện chỉ bằng chuỗi số. |
| Cảnh báo placeholder `[NAME]` | Có thể lint source-aware: phân biệt placeholder hợp lệ, ví dụ, code, game/system text và lỗi model thêm mới. |
| Heading/mục lục chung bản đồ | Nên làm khi có mapping đáng tin; tách export dựng lại và bảo toàn nguồn. |
| Khôi phục chú thích CJK vào ngoặc rỗng | Chỉ khi có alignment duy nhất và biết text mất ở bước nào; không ghép ngoặc theo index regex. |
| Full-book pre-pass | Tùy chọn, có ngân sách và cache; không bắt buộc chạy lại trước mọi lượt Polish. |
| Gom tên/thuật ngữ gần giống rồi tự khóa | Chỉ tạo đề xuất có bằng chứng; tần suất và độ giống không đủ để tự hợp nhất. |

## 4. Các lỗi an toàn trong quy tắc mẫu

### 4.1. Kính ngữ không hoàn toàn là lỗi hình thức

- `Dragon God-sama → Long Thần‑sama` gồm cả quyết định dịch `Dragon God` và giữ kính ngữ.
- `sensei` có thể là thầy/cô, bác sĩ, tác giả được tôn trọng hoặc cách xưng hô khác. Giới tính không quyết định toàn bộ nghĩa.
- `Chủ nhân` hoặc `cô bé` không phải alias duy nhất cho một người trên toàn sách.
- Global setting nên là mặc định cho project mới; project và quy ước đã xác nhận phải có quyền override với thứ tự ưu tiên rõ.

Regex `\s*-\s*(...)` có thể nuốt newline/tab. Không dùng nó để tự nối những item hoặc physical slots khác nhau. Replacement `$1` cũng không phải backreference nhóm của Python `re.sub`; triển khai phải theo đúng engine.

`U+2011` cần test glyph, khả năng tìm kiếm, copy text, glossary matching và round-trip. Chống xuống dòng ở renderer không nên làm sai snapshot hoặc cách tra cứu canonical translation.

### 4.2. Không xóa câu chỉ vì giống nhau

“Tôi tin anh.” và “Tôi không tin anh.” có thể có độ tương đồng cao nhưng trái nghĩa. Lời thoại lặp cũng có thể biểu đạt hoảng sợ, nhấn mạnh, điệp khúc hoặc nhiều người cùng đáp.

Cần xác định lặp do pipeline sinh thêm so với nguồn; nếu chưa chứng minh được thì chỉ tạo finding. Cosine similarity không chứng minh hai câu có cùng nghĩa, đặc biệt với phủ định, số và tên riêng.

### 4.3. Không đổi số thành phân cảnh theo whitelist

Một dòng `10` có thể là số trang, số chương hoặc nội dung thật. Dòng `***` có thể là scene break, nhưng có thể nằm trong code/ví dụ. Parser có thể ghi nhận “suspected decoration/page number”, không nên thay nguồn hoặc tự tạo `<hr>` trong file cần bảo toàn.

### 4.4. Không ép Title Case cho mọi đầu sách

Tiếng Việt không có quy tắc mặc định viết hoa mọi từ của tên chương. Giữ quy ước biên tập của project. Chương có tên riêng, số La Mã, phụ đề, chương xen kẽ hoặc không đánh số phải được hỗ trợ mà không ép thành một template duy nhất.

## 5. Kiểm tra CJK: chẩn đoán trước, sửa đúng lớp

Ba lỗi cần phân biệt:

1. **Parser mất chữ:** file nguồn có CJK nhưng source items không có.
2. **Dịch/hiệu đính mất chữ:** source item có CJK, translation JSON đã rơi nội dung cần giữ.
3. **Renderer/font mất chữ:** translation JSON còn CJK nhưng PDF hiển thị ô vuông/trắng hoặc trích xuất sai.

Không sửa text cho trường hợp 3; phải sửa font/rendering. Không thể khôi phục chính xác từ source items nếu trường hợp 1 đã làm mất dữ liệu ở đó.

Để xác nhận lỗi `Long Khí ()`, cần cung cấp:
- File nguồn và file xuất cụ thể, số trang hoặc item/paragraph.
- Chuỗi nguồn, chuỗi translation JSON trước export.
- Ảnh hiển thị PDF và kết quả copy/trích xuất text nếu có.
- Font được nhúng/được renderer dùng.

Đề nghị preflight xuất bản:
- Kiểm tra glyph coverage theo text thực sự được export.
- Cảnh báo ký tự thiếu; không silently fallback sang font không đủ.
- Nếu dùng fallback theo từng span, giữ nguyên chuỗi Unicode và thứ tự text.
- Kiểm tra hai chiều: nhìn đúng và copy/trích xuất đúng.
- Hỗ trợ font tương thích ReportLab và kiểm tra license/phân phối trước khi bundle. Tên “Noto CJK” không tự bảo đảm mọi file font/format đều được ReportLab xử lý như nhau.

Khôi phục CJK từ nguồn chỉ được tự động khi có mapping duy nhất, policy giữ chú thích và vị trí có thể kiểm chứng. Các trường hợp nhiều ngoặc, reorder hoặc nhiều slot phải đưa thành đề xuất.

## 6. Heading và TOC: một mapping, hai chế độ export

### Export dựng lại

Có thể xây map gồm ID heading nguồn, số chương nếu có, tiêu đề nguồn/đích, level và anchor. TOC lấy text/anchor từ chính map này thay vì dịch lại độc lập.

Không phụ thuộc chỉ `<h1>/<h2>` vì parser của PDF/TXT không chắc có node đó. Cần bước nhận diện heading có provenance; không coi một danh sách chương trong TOC là nhiều đầu chương thật. TOC với số trang PDF phải tính sau layout hoặc theo cơ chế multi-pass của renderer, không dùng số trang nguồn.

### Export bảo toàn DOCX

TOC có thể là field, hyperlink, bookmark hoặc nội dung phức tạp. Không regenerate bằng cách dựng XML mới ngoài hợp đồng text-slot hiện tại. Nếu chưa có mapping an toàn, giữ cấu trúc gốc và báo giới hạn thay vì khẳng định đã đồng bộ tự động.

## 7. Story Bible: tổng hợp có bằng chứng, không tự khóa toàn sách

### Dữ liệu tối thiểu

Tái sử dụng dictionary/wiki/style và mở rộng khi cần:
- Canonical entity ID, tên và alias đã xác minh; không dùng đại từ/danh xưng chung làm khóa định danh duy nhất.
- Trích dẫn nguồn + file/item/chunk ID cho mỗi nhận định.
- Trạng thái `tentative / confirmed / conflicting` hoặc cơ chế tương đương đang có.
- Quan hệ có chiều speaker → listener và phạm vi cảnh/chương.
- POV/người kể theo segment; hỗ trợ unknown và chuyển người kể.
- Thuật ngữ theo sense, policy hard-lock hoặc soft-hint do người dùng xác nhận khi cần.

Một profile giới tính không đủ để suy đại từ mặc định cho mọi câu. Cần căn cứ người đang được nhắc tới; khi nguồn không rõ thì giữ trạng thái chưa rõ, không suy đoán từ tên/ngoại hình.

### Pre-pass toàn nguồn

Nếu thêm, nên là lựa chọn có thông báo token/thời gian trước khi chạy:
1. Map chunks để thu thập claims kèm evidence.
2. Reduce để phát hiện mâu thuẫn, không tự chọn claim phổ biến nhất làm chân lý.
3. Người dùng duyệt các quyết định ảnh hưởng rộng; claim chưa rõ vẫn tentative.
4. Cache theo hash source, schema/prompt/model policy và phạm vi đã xử lý.
5. Resume phần chưa xong, không quét lại toàn sách trước mỗi lượt Polish.

Phân biệt **vị trí phát hiện thông tin** với **thời điểm thông tin có hiệu lực trong truyện**. Bằng chứng cuối sách có thể giải thích câu đầu nhưng không cho phép thêm spoiler hoặc đổi quan hệ của cảnh đầu.

### Prompt và cache

Chỉ dẫn tĩnh đặt ở prefix ổn định. Hồ sơ/term/quan hệ thay đổi theo chunk nằm trong reference động, được lọc theo scene/chapter và ngân sách.

Không đưa toàn Story Bible vào mọi request. Không ép `ta/ngươi` chỉ từ `book_meta` khi chưa xác định POV hoặc đoạn đó là lời trích dẫn của người khác.

## 8. Thứ tự triển khai đề nghị

### Giai đoạn A — Chẩn đoán export

- Có fixture tiếng Việt + CJK + ngoặc chú thích + `U+2011`.
- Đo nguồn → JSON → PDF để xác định điểm mất chữ.
- Thêm glyph preflight/fallback phù hợp ReportLab và lỗi xuất rõ ràng.
- Không thêm auto-restore/regex semantic trong bước này.

### Giai đoạn B — Mapping heading/TOC

- Bắt đầu với export dựng lại và heading đã xác minh.
- Một map dùng cho body heading, TOC và anchors.
- Giữ riêng giới hạn của source-preserving DOCX.

### Giai đoạn C — Tri thức theo cảnh

- Mở rộng kho hiện có với provenance, conflicts và temporal scope.
- Pre-pass là tùy chọn có ngân sách/cache/resume.
- Sau đó mới thử pairwise rules/sense hints và đo lỗi bị bỏ sót/báo nhầm.

Không triển khai auto-dedup 90%, số thành scene break hoặc tự khóa terminology trước ba bước này.

## 9. Tiêu chí nghiệm thu

### Tính toàn vẹn

- Không xóa/lặp/thêm item ngoài phạm vi được duyệt.
- Không đổi literal numbers, phủ định, names, controls và protected refs.
- Source-preserving export giữ cấu trúc/ZIP assets theo hợp đồng hiện tại; không cam kết pagination bất biến.
- Canonical translation không đổi âm thầm trong export.

### Chất lượng và hình thức

- Glyph tiếng Việt/CJK hiển thị đúng; copy/trích xuất không rơi chữ.
- Heading/TOC mapping cùng title/anchor, không tạo chương giả từ mục lục.
- Quoted terms, intentional repeats, page numbers và scene breaks có negative tests.
- Alias mơ hồ, đổi POV, hồi tưởng và quan hệ thay đổi không bị ép về một profile.

### Chi phí

- Báo measured input uncached/cached, output và reasoning theo định nghĩa provider; không cộng reasoning hai lần nếu đã nằm trong output.
- Ghi riêng pre-pass, translation, retrospective và style; retries/cache/resume rõ ràng.
- Không công bố phần trăm tiết kiệm nếu chưa benchmark cùng corpus/cấu hình.
- Duyệt/apply là code, không có AI token mới; pre-pass và semantic review vẫn có phí khi dùng cloud.

## 10. Những câu cần bên review xác nhận

1. Lỗi CJK cụ thể ở file/trang nào? Translation JSON còn chữ hay đã mất trước export?
2. Mong muốn bản xuất **giữ cấu trúc nguồn** hay **dàn trang lại**? Nếu cả hai, chấp nhận giới hạn khác nhau ra sao?
3. Kính ngữ mặc định cần theo project hay bắt buộc mọi đầu sách giống nhau? Trường hợp glossary/rule mâu thuẫn ưu tiên gì?
4. Có đồng ý chuyển dedup/scene-break inference sang findings có duyệt thay vì tự xóa/thay không?
5. Có fixture heading/TOC với số La Mã, chương không số, chương phụ và TOC gốc để kiểm tra không?
6. Ngân sách/thời gian chấp nhận cho full-book pre-pass là bao nhiêu, và chạy lúc nào? Có đồng ý cache thay vì chạy lại trước mỗi Polish không?
7. Có đồng ý Story Bible là bản tổng hợp từ kho hiện tại, với claims chưa chắc chắn, thay vì một file tự động khóa mọi quyết định không?

## 11. Điểm vào code tham chiếu

- `backend/export/pdf_exporter.py`: ReportLab và font registration hiện tại.
- `backend/parser/source_document.py`: manifest, physical slots và patch original file.
- `backend/knowledge/knowledge_compiler.py`: context chọn lọc.
- `backend/memory/dictionary.py`, `wiki.py`, `style.py`: kho dữ liệu hiện có.
- `backend/translation/translation_loop.py`: glossary masking, continuity và cache.
- `backend/translation/retrospective.py`: evidence-backed review.
- `backend/translation/style_review.py`: candidates, changed-only batches và saved progress.
- `backend/translation/docx_review.py`, `docx_findings.py`: paragraph/slot validation và approval.
- `backend/orchestration/translation_revision.py`: revision và publish chống stale.

**Trạng thái:** chỉ xuất tài liệu brainstorm. Chưa sửa renderer, TOC, memory schema hoặc chạy pre-pass theo spec mới; chưa gọi AI hay thay dữ liệu project.
