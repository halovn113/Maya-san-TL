# Translation Quality & Subtitle Roadmap

> ToDo/plan cho cải thiện chất lượng dịch + tính năng "chuyển đổi sub". Viết để session sau
> tiếp tục (usage hiện tại cao nên CHƯA implement). Ưu tiên ở §C.

---

## A. Cải thiện chất lượng dịch — "2 + 3"

### Chẩn đoán (vì sao bản dịch "đúng nghĩa nhưng kỳ")
- **Nguồn đang là TIẾNG ANH** ("Your grace", "Master Weng", "We") → đây là dịch **bắc cầu ZH→EN→VI**.
  Tiếng Anh đã làm phẳng kính ngữ (朕/陛下/殿下/公公 → "We/Your Majesty/Your grace"). Model chỉ có
  tiếng Anh để đoán lại sắc thái → **trần chất lượng**. Có **bản tiếng Trung gốc** thì cải thiện lớn nhất.
- **Không phải lỗi code** — code chuyển trung thực nguồn+context; model tự chọn cách dịch. Đây là vấn đề
  **tri thức + bản địa hóa**.

Ví dụ thật & cách trị:
| Ví dụ | Loại | Trị bằng |
|---|---|---|
| "ngài" mà bộ này phải gọi **"Người"** | quy ước xưng hô riêng của tác phẩm | **(2) chốt quy ước** |
| **"Ông sư phụ"** (Master Weng) — rớt tên, ghép literal | title+name mishandle | glossary `Master Weng → sư phụ Weng` / humanizer |
| "Xin người hãy cất tiếng" — sượng/lên gân | naturalness | **(3) Humanizer** + temp 0.6 (đã làm) |

### (2) Cơ chế chốt quy ước (convention-locking)
- Cho người dùng/Console **chốt quy ước xưng hô của tác phẩm** thành tri thức locked:
  vd "xưng hô với vua = **Người**", "Master Weng = **sư phụ Weng**".
- Lưu vào dictionary (locked, `origin=user_confirmed`) và/hoặc style-lessons (scope theo lang-pair+genre đã có).
- Đường dẫn: Console action mới (vd `set_address_form` / `add_term` locked), hoặc rút từ **Learning** (học từ bản dịch chuẩn).
- KnowledgeCompiler đã bơm glossary + lessons vào prompt → translator sẽ theo.
- **Trị đúng 2/3 ví dụ trên mà không cần humanizer.**

### (3) Humanizer pass (gộp luôn "duyệt lại phần đầu")
- = **lượt biên tập có ngữ cảnh** trên bản nháp VI (không dịch lại từ đầu).
- **Đầu vào:** nguồn + bản nháp VI + knowledge đã chín (glossary, quy ước xưng hô, style-lessons).
- **Việc:** (a) tự nhiên/đỡ sượng, (b) xưng hô nhất quán đúng bộ, (c) mạch giữa các câu.
- **Ràng buộc cứng:** giữ nghĩa, giữ locked terms/tên, KHÔNG thêm bớt nội dung; **phụ đề giữ đúng số dòng/timing**
  (1 dòng→1 dòng); tiểu thuyết được gộp/tách trong đoạn.
- **Cửa sổ ngữ cảnh:** nhìn cả cụm (chunk/đoạn liền kề) để sửa mạch + đại từ nhất quán.
- **Giải luôn gap "phần đầu":** chạy trên TOÀN bộ nháp **sau khi knowledge đầy** → tự xử lại chunk đầu
  (vốn dịch lúc knowledge nghèo) với tri thức cuối.
- **Thứ tự bắt buộc:** quy ước (2) phải đúng TRƯỚC → humanizer mới áp + làm mượt (humanizer không tự bịa "Người").
- **Chi phí:** lượt AI thứ 2 ≈ gấp đôi token → để **toggle**; batch + prompt-cache phần quy ước;
  hoặc chỉ chạy chunk đầu / confidence thấp. Dùng **translator role** (model mạnh).

### Gap đã xác nhận từ code (động cơ cho re-pass)
- `TranslationCache` **version-strict** (version mismatch → stale → dịch lại) — `translation/translation_cache.py`.
- Nhưng **KHÔNG có bước chủ đích duyệt lại phần đầu với knowledge đầy.** Re-translate chỉ xảy ra từ
  Consistency và **chỉ khi có lỗi locked-term**. → chunk đầu thường giữ bản dịch yếu. Humanizer (3) lấp gap này.

---

## B. Tính năng mới: "Chuyển đổi / Khớp timing Sub" (Subtitle Re-timing)

### Vấn đề
- Có **video** đang làm.
- Có **sub tiếng Trung gốc** nhưng **timing SAI** + lời không khớp video đang chọn.
- Có **sub tiếng Anh** **timing ĐÚNG** (khớp video).
- Tìm sub Trung khớp video rất tốn thời gian.

### Mục tiêu
Tạo ra **sub tiếng Trung khớp timing của sub tiếng Anh** (và do đó khớp video).

### Cách hoạt động
- AI đọc **cả 2 sub** (Trung + Anh), **căn nội dung Trung lên khung cue/timing của bản Anh**:
  mỗi cue tiếng Anh (start/end) nhận (các) câu Trung tương ứng, **tách/gộp câu Trung** cho khớp ranh giới cue.
- Xuất ra **`.srt` tiếng Trung dùng timing của bản Anh**.

### Vì sao đáng làm (liên kết với §A)
- Bản Trung khớp timing này trở thành **NGUỒN để dịch ZH→VI** thay vì EN→VI →
  **đúng cái đòn bẩy chất lượng #1** ở §A (lấy lại kính ngữ 朕/陛下/公公…). Tức B nuôi A.

### Ghi chú thiết kế (cho người làm)
- Phần khó = **alignment** giữa 2 segmentation khác ngôn ngữ (số dòng khác nhau, tách câu khác nhau).
- Hướng: timing lấy từ bản Anh; nội dung từ bản Trung; **AI làm bước căn ngữ nghĩa** (ánh xạ câu Trung ↔ cue Anh).
- Tái dùng parser SRT sẵn có (`learning/parser_adapters.py` / parser hiện tại). Thêm 1 service "align" + endpoint + UI.
- Edge cases: lệch số dòng, 1 cue Anh ↔ nhiều câu Trung (và ngược lại), câu Trung dư/thiếu → cần chiến lược gộp/tách + cảnh báo chỗ AI không chắc.
- Vai AI: reasoning/alignment (director role hoặc bước riêng). Có thể batch theo cụm cue.
- Output là 1 source file mới → người dùng import & dịch như bình thường.

---

## C. Ưu tiên ToDo

1. **(2) Chốt quy ước xưng hô** — đòn bẩy cao, rẻ; trị ngay mấy ca "ngài/Người", "Master Weng". *(làm khi có usage)*
2. **(3) Humanizer pass** (gộp re-pass phần đầu) — trị sượng + nhất quán + mạch; toggle, batch, translator role.
3. **(B) Subtitle Re-timing** — tính năng mới; nuôi nguồn ZH cho chất lượng cao. Làm sau, hoặc trước nếu muốn ưu tiên có nguồn Trung chuẩn.
0. *(Lý tưởng, ngoài code)* Lấy **bản tiếng Trung gốc** làm nguồn → cải thiện lớn nhất, gần như free.

> Theme đang do agent/session khác làm (xem `Docs/Theme Update.md`).

---

## D. Học từ đối thủ (MCAI web app + MTLS open-source CLI)

> Khảo sát 2 đối thủ: **MCAI** (web app cộng đồng, rẻ/nhanh, VN) và **MTLS** (CLI open-source Apache-2.0,
> JP→EN "chuẩn Yen Press", Opus 4.6 + Gemini). Nhặt kỹ thuật hợp scope — KHÔNG biến thành CLI nặng / community web.

### D1. ⭐ Voice profile cho nhân vật (từ MTLS) — trị thoại sượng/xưng hô
- MTLS giữ *hồ sơ giọng nói* từng nhân vật (cách nói, tật ngôn ngữ, register, xưng hô) xuyên tập.
- Maya-chan có `speech_pattern` trong wiki nhưng **mỏng**. → Làm dày: thêm trường giọng (tone, verbal tics, cách tự xưng / gọi người khác) cho character; KnowledgeCompiler **inject hồ sơ giọng khi nhân vật xuất hiện trong chunk**.
- Giá trị cao, khớp wiki + conventions sẵn có. **Đòn bẩy thoại nhất quán mạnh nhất.**

### D2. ⭐ Batch API async (-50% chi phí) (từ MTLS)
- MTLS dùng **Anthropic Message Batches** (async, ~1h, **giảm 50% giá**). Maya-chan mới batch *trong-chunk*, chưa dùng batch-API async của provider.
- → Thêm chế độ "dịch nền giá rẻ": gom toàn bộ chunk → gửi qua **Batch API** (Anthropic/OpenAI/Gemini đều có) → poll kết quả. **Dịch nguyên cuốn rẻ một nửa** (HP dày ~$0.8 → ~$0.4).
- Là **toggle** ("dịch nhanh realtime" vs "dịch nền rẻ ~1h"). Mạnh cho góc "hữu dụng cho dân API".

### D3. Pre-resolution / bootstrap mạnh hơn (từ MTLS)
- Nguyên tắc MTLS: *giải hết bất định phi-văn-chương TRƯỚC khi dịch* (tên/thuật ngữ/ai-nói/đại từ). Maya-chan học delta *trong lúc* dịch → chương đầu yếu.
- → Tùy chọn **phân tích trước đầy đủ hơn** (đọc nhiều chương đầu) cho chất lượng đồng đều. (Humanizer re-pass cũng đỡ phần này — xem §A/3.)

### D4. Dual-model: rẻ lo phân tích + xịn lo văn (từ MTLS)
- Maya-chan **đã hỗ trợ** tách model theo role. Bài học = **khuyến nghị cấu hình mặc định**: Director/Assistant = model rẻ; Translator = model xịn. Đưa gợi ý này vào AI Settings / first-run.

### D5. Pronoun-shift auto-detect → nuôi pronoun-timeline
- MTLS detect đại từ đổi tự động. → Gộp vào plan **pronoun-timeline** (`Docs/Pronoun-Timeline Spec`): sau khi dịch, **gợi ý** chỗ xưng hô có thể đổi theo chương để người dùng chốt convention. (Bonus, không bắt buộc.)

### D6. Từ MCAI (đã có spec/plan riêng — chỉ liệt kê để khỏi sót)
- Pronoun-timeline (`Pronoun-Timeline Spec`) · Genre tags + Newsfeed + **genre→KB** (`Project Tags & Newsfeed Spec`) · Chapter view + World-bible/Codex (Theme Phase 4).
- **Ván cược tương lai (chưa làm):** Manga OCR (thị trường kề); **TTS audiobook tiếng Việt** cho Reader (VieNeu-TTS/ONNX, nhẹ, torch-free).

---

## Ưu tiên tổng (cập nhật)
1. **(2) Conventions** ✅ *(đã làm — `feat/conventions` đã merge)* · **(3) Humanizer** ✅ *(đã merge)*.
2. **Pronoun-timeline** (spec sẵn) — khác biệt rõ nhất vs MCAI.
3. **D1 Voice profiles** + **D2 Batch API** — đòn bẩy chất lượng-thoại + chi phí, đúng điểm đau, hợp scope.
4. **B Sub re-timing** (nuôi nguồn ZH) · Tags/Newsfeed (UI).
5. Tương lai: Manga OCR · TTS audiobook.

> Trạng thái D1–D5: CHƯA bắt đầu (mới ghi nhận từ khảo sát đối thủ).
