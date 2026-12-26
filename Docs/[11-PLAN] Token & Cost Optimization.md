# [11-PLAN] Token & Cost Optimization (+ chất lượng, thời gian)

> **Bối cảnh thực đo (DeepSeek) — ĐÃ TÍNH LẠI:** mỗi chunk 2 call: translator (~4.5k vào / 4k ra / ~0.9k cache) + director-delta (~2.6k vào / 0.7k ra) ≈ **$0.0072/chunk → ~$3.6/cuốn 500-chunk** (KHÔNG phải $12.5 — con số đó bị thổi do test chạy lại nhiều lần: 99 call cho ~10 chunk).
> **Cơ cấu cost:** output **~65%** (gần như KHÔNG giảm được — đó là bản dịch) · input ~32% · cache ~3%.
> **Hệ quả quan trọng:** glossary/characters ĐÃ lọc theo chunk → biến thiên → **caching reorder (Phase 1) chỉ tiết kiệm vài cent/cuốn**, KHÔNG phải đòn bẩy lớn. Đòn bẩy thật = **bỏ bớt delta call (Phase 2C)** ~$0.67/cuốn (~19%).
>
> **Mục tiêu thực tế:** ~$3.6 → **~$2.8-3.0/cuốn** (chủ yếu từ delta taper); output là sàn không hạ được. Ưu tiên thật giờ là **chất lượng + tốc độ + consistency**, không phải chém tiền (đã rẻ).
>
> **Đã xác minh trong code (đừng làm lại):** context per-chunk ĐÃ lọc theo entity có mặt (`dictionary.lookup_terms(chunk_text)`, `wiki.find_entity(chunk_text)` — knowledge_compiler.py:94-97). Bloat nằm ở **system prompt tĩnh đa-genre** (translator_ai.py:52-150, ~1.5k tok) + global-learning, KHÔNG phải glossary.
>
> ⚠️ Phần UI: theo **⛔ LUẬT TÍCH HỢP** (`[0-INDEX]`). Phần backend: chạy self-test, không commit `data/*`, `.tmp_*`.

---

## Quyết định kiến trúc đã chốt
- **KHÔNG** đổi sang **MT neural thô** (Google/Marian/Argos *sinh cả câu*): zh/ja→vi quá yếu, "tiết kiệm token" là ảo (editor vẫn đọc source+draft), editor neo vào draft.
- **CÓ** làm **lớp từ điển lookup offline** (≠ MT): tải gói dictionary về để *tra* tên/term/thành ngữ tất định → chốt vào glossary (locked) trước khi gọi LLM. Bổ trợ LLM, không thay. Đây là **Phase 3**. Lợi ích chính: **consistency + cache ổn định**, không phải chém output-token.
- Hạt nhân "draft rẻ + sửa" giữ qua **Phase 5 (draft LLM rẻ + sửa chọn lọc)** — dùng LLM rẻ, KHÔNG dùng MT.

---

## Phase 0 — Bug: chunk ra tiếng Trung (correctness, rẻ)
**Triệu chứng:** 1 chunk hiện nguyên tiếng Trung ở panel dịch dù hàng xóm OK.
**Gốc:** đường `translate_batch` KHÔNG chạy quality-guard `_check_translation_quality` (chỉ path đơn mới có — translator_ai.py:228-243). Model "echo" lại tiếng Trung 1 item → lưu như bản dịch hợp lệ. Phụ: chunk fail không retry trong cùng lượt.
**Việc:**
1. Trong `_translate_batch_once` (translator_ai.py:349-356): sau khi map kết quả, chạy `_check_translation_quality` mỗi item; item fail (output≈source / >80% ASCII / rỗng) → retry qua path đơn `translate()`; vẫn fail → đánh dấu để loop coi là failed (đừng lưu tiếng Trung im lặng).
2. `translate_chunks` (translation_loop.py): cuối lượt, retry 1 lần các chunk `failed` trước `complete_session`.
3. Exporter: ở chế độ `translation_only`, item chưa dịch → xuất `[UNTRANSLATED]` thay vì source (epub/txt/srt/ass/vtt/docx_exporter — dòng `... if translated else item.get("text")`), để lỗi lộ ra thay vì giả làm bản dịch.
**Owner:** cheap-AI. **Impact:** đúng đắn + chất lượng.

---

## Phase 1 — Prompt caching (cost) — ⬇️ HẠ ƯU TIÊN (tính lại: chỉ ~vài cent/cuốn)
> **Cập nhật:** glossary/characters đã lọc theo chunk (biến thiên) → phần cache thêm được chỉ ~600 token → tiết kiệm không đáng kể. Chỉ làm khi đã xong các phase giá trị hơn, HOẶC khi chuyển sang provider tính cache mạnh (Anthropic). 1A (version-freeze) vẫn đáng làm cho **đúng-đắn-resume** (đừng dịch lại sau version bump), không phải vì cost. **Owner: Claude (Opus)** — dễ sai nếu giao cheap-AI.

**1A. Freeze version trong lượt dịch.** Delta đang `versions.increment(dictionary/wiki/summary)` mỗi khi thêm gì (delta_updater.py:163-168) → đổi nội dung context prefix giữa chừng → phá cache + làm stale cache.
- Đọc versions MỘT lần đầu `translate_chunks` (snapshot "epoch"); inject glossary/characters theo snapshot đó suốt lượt. Delta vẫn GHI term mới ra đĩa, nhưng **không bump số version** đến cuối lượt (hoặc tách cache-key khỏi version sống).
- TranslationCache key theo epoch của lượt, không đọc version sống mỗi chunk.

**1B. Reorder prompt cho prefix ổn định + bật cache DeepSeek.**
- Hiện `{context}/{glossary}/{characters}` bị trộn GIỮA system prompt (translator_ai.py:116-139), và "Previous Translation" + chunk JSON cũng nằm trong vùng biến thiên → prefix không bao giờ giống nhau.
- Cấu trúc lại: **system message = phần tĩnh** (rules + glossary snapshot + characters snapshot + style) đặt TRƯỚC; **user message = phần biến thiên** (chunk items JSON + previous-translation lines). DeepSeek tự cache prefix giống nhau byte-to-byte.
- (Nếu sau này dùng Anthropic: thêm `cache_control` breakpoint cuối khối tĩnh — ai_provider.py path Anthropic.)

**Impact (đã tính lại):** chỉ ~600 token tĩnh thêm được cache (style/custom_rule) → ~vài cent/cuốn. KHÔNG phải 40-50%. Glossary/characters biến thiên theo chunk nên không cache được.

---

## Phase 2 — Delta taper + genre-prompt (cost, cheap-AI safe)
**2C. Delta đừng chạy mỗi chunk** — ✅ **ĐÃ LÀM** (commit d014270). Chạy delta `delta_dense_first`=15 chunk đầu, rồi mỗi `delta_every`=4. Cắt director call ~5-10×, bớt 1 call/chunk (nhanh hơn), bớt phá cache. *(Nâng cấp sau nếu cần: skip theo "M delta gần nhất khô" thay vì positional.)*
- **Impact:** director call 500 → ~50-100, giảm ~20-28% tổng token.

**2B. System prompt theo genre.** translator_ai.py:52-150 nhồi BẢNG title/xưng-hô của MỌI thể loại mỗi call. Project đã biết genre (`style.get_style()["genre"]`, vừa có từ [3] genre tags).
- Chỉ chèn block của genre cuốn đó (chinese_palace / wuxia / xianxia / …). Bỏ ~600-900 token tĩnh/call (và làm khối cache ở Phase 1 nhỏ hơn).
- **Impact:** ~10-15% input.

**2C. (nhỏ) Cap `max_tokens` thực tế** (translator_ai.py:344 `max(source_len*4,512)` → `source_len*2`) chặn output lặp vô tận. Không giảm chi phí bình thường, chỉ chặn pathological.

---

## Phase 3 — Downloadable Dictionary Packs + Hán-Việt (offline lookup, CJK gem)
> Giải quyết đúng nỗi đau "tên drift" + gỡ việc quyết-định-tên khỏi LLM. Hiện tên do LLM tự phiên âm qua prompt (bootstrap.py:177, characters.py:21) → không tất định.
> **Đây là lớp TỪ ĐIỂN LOOKUP, KHÔNG phải MT neural.** Chỉ tra & chốt term, không sinh câu → không "neo" bản dịch.
>
> ⏸ **TRẠNG THÁI: HOÃN (2026-06-16).** Đã điều tra nguồn dữ liệu (Claude). **Kết quả đảo giả định cũ:**
> - **Unihan `kVietnamese` KHÔNG dùng được**: chỉ phủ ~8.3k chữ, thiếu hầu hết họ giản thể phổ biến (张/刘/陈/杨/赵/吴…), lẫn âm Nôm (徐→"chờ" thay vì "Từ"). Đo trên 63 họ: chỉ **26/63**.
> - **Pinyin→HV thuần (suy từ Unihan kMandarin) cũng KHÔNG đạt**: pinyin→HV là *nhiều-nhiều* (江/姜 cùng "jiāng" → Giang/Khương). Đo: **~37/63 (~59%)**. Đây là rào ngôn ngữ học, không vá được.
> - **Chỉ TỪ ĐIỂN PER-CHAR mới đạt**: `phienam.txt` (Thiều Chửu, ~11.4k chữ) đo **59/63 (94%)**; + fallback pinyin (phủ ~44k chữ) + bảng override họ đa âm (曾 Tăng, 蒋 Tưởng, 沈 Thẩm, 钱 Tiền…) → **~99%**.
> - **Hệ quả:** giải pháp đạt chất lượng chính là hướng **"vendor từ điển per-char"** (license Thiều Chửu — tác giả mất 1954, nhiều khả năng PD; âm HV là dữ kiện). User chọn **HOÃN** để làm phase khác trước. Khi quay lại: ship bảng char→HV (Thiều Chửu + pinyin fallback + override) kèm `NOTICE` provenance; KHÔNG cần `jieba` (HV là per-char, không cần phân từ).

**3A. Hán-Việt tất định (lõi, làm trước):** *(cập nhật theo điều tra ở trên — bỏ kVietnamese & jieba)*
1. `backend/memory/hanviet.py`: bảng tra chữ Hán → âm Hán-Việt, nguồn **per-char (Thiều Chửu/phienam)** + fallback pinyin→HV từ Unihan kMandarin + override họ đa âm. Hàm `to_hanviet(zh_text) -> str`.
2. ~~Phân từ `jieba`~~ — KHÔNG cần (HV là per-character; ghép âm từng chữ + title-case là đủ cho tên).
3. Khi bootstrap/delta phát hiện **tên người/địa danh** chưa chốt → **auto-điền Hán-Việt (locked)** thay vì để LLM đoán; user override được trong World-Building [5].
4. Translator nhận tên đã **khóa** (Convention-Locking sẵn có) → không đổi.

**3B. Gói từ điển tải về (offline lookup, first-run):**
1. UI ở **[4] Onboarding** / Settings: liệt kê các gói tải được (Hán-Việt Unihan, chengyu/thành ngữ, wordlist zh→vi, gói thuật ngữ wuxia/xianxia). Bắt chước hạ tầng `/llamacpp/download-model` (đã có pattern download + progress).
2. Lưu vào thư mục dùng chung (vd `data/dictionaries/`), nạp vào `DictionaryManager`/compiler lookup.
3. ⚠️ **Trước khi bundle: kiểm license + chất lượng từng nguồn.** ~~Unihan kVietnamese OK~~ → **SAI, xem callout đầu Phase 3** (kVietnamese lẫn Nôm + sparse). Dùng **phienam/Thiều Chửu per-char** cho Hán-Việt; CC-CEDICT (zh→en, CC-BY-SA) làm pivot phụ; wordlist zh→vi & chengyu lấy từ dataset mở GitHub — phải verify. Bắt đầu chỉ với Hán-Việt (đã xác minh 94→99%), gói khác thêm sau.

**Owner:** cheap-AI viết wiring + UI; **Claude review nguồn dữ liệu/license + segmentation** (dễ sai).
**Impact:** consistency tên ~tuyệt đối; giảm delta-sửa-tên; prompt ổn định hơn (bổ trợ Phase 1 cache). Lưu ý: lợi ích là **chất lượng + cache ổn định**, KHÔNG chém output-token. Khớp roadmap "Bảng Hán-Việt".

---

## Phase 4 — Chất lượng: humanize + glossary-locking (trade-off: +token)
> Bản bạn đang xem là **CHƯA humanize** (cờ `enable_humanize` mặc định False, frontend không gửi — models.py:178). Lỗi kiểu "nằm ngang một thi thể nam nhân" là việc của humanizer.

**4A. Nối humanize vào luồng (có toggle).** Thêm `enable_humanize` vào request body frontend + checkbox cạnh nút Dịch (mặc định tùy người). Backend Phase 4 đã sẵn (translation.py:205-218).
**4B. Humanize chọn lọc (L)** để đỡ tốn: 1 pass rẻ gắn cờ câu lủng củng → chỉ polish câu đó, thay vì humanize toàn bộ.
**4C. Glossary placeholder-locking** (hạt nhân đúng của [DISCUSSION-1]): bọc term đã chốt trước khi gọi LLM để model không đổi tên/tổ chức (bổ trợ Phase 3).
**Owner:** cheap-AI (4A), Claude/cheap-AI (4B/4C). **Impact:** ⬆️ chất lượng, ⬆️ token (chấp nhận — "tiêu lại" phần đã tiết kiệm).

---

## Phase 5 — Thời gian (tùy chọn, làm sau)
**5A. Song song theo chương (O):** dịch song song nhiều chunk, chỉ giữ continuity *trong* chương (reset đầu chương) → parallel giữa chương. Cẩn thận rate-limit + thứ tự lưu.
**5B. Batch API (E — ĐÃ có sẵn D2):** submit cả cuốn dạng batch → ~-50% giá + async ~1h. ⚠️ Batch chỉ hỗ trợ **Anthropic/OpenAI**; DeepSeek có thể không có → cân nhắc đổi model cho chế độ batch.
**Owner:** Claude (concurrency dễ sinh race). **Impact:** ⏱️ giảm mạnh + (5B) -50% giá.

---

## Thứ tự khuyến nghị & kỳ vọng (đã tính lại)
1. ✅ **Phase 0** (bug echo, retry) — DONE (eb8fb41).
2. ✅ **Phase 2C** (delta taper) — DONE (d014270). Đòn bẩy cost thật.
3. **Phase 2D** (genre-prompt trim — cheap-AI) — bớt token tĩnh + prompt sạch hơn.
4. **Phase 3** (Hán-Việt/từ điển — **consistency**, ưu tiên cao vì cost đã rẻ).
5. **Phase 4** (humanize — **chất lượng**, đáng tiêu lại token).
6. **Phase 1** (caching) — ⬇️ chỉ làm nếu đổi sang Anthropic / khi rảnh; 1A version-freeze cho đúng-đắn-resume.
7. **Phase 5** (tốc độ — song song/batch).

**Kỳ vọng:** cost ~$3.6 → ~$2.8-3.0/cuốn (chủ yếu Phase 2C, đã làm). Giờ trọng tâm dịch chuyển sang **chất lượng (Phase 3/4)** và **tốc độ (Phase 5)** — vì giá đã rẻ, không còn nhiều để chém.

## Acceptance tổng
- [x] Phase 0: chunk echo-source bị bắt/retry; không còn tiếng Trung lẫn trong bản dịch.
- [x] Phase 2C: delta call/cuốn giảm ~5-10× (positional taper 15 + mỗi 4).
- [ ] Phase 2D: prompt chỉ chứa bảng title của genre đúng.
- [ ] Phase 3: 2 lần dịch cùng tên cho ra cùng Hán-Việt; term name/place locked.
- [ ] Phase 4: humanizer chạy (auto toggle hoặc nút) → văn mượt hơn.
- [ ] `npx tsc --noEmit` 0; self-test backend pass; không commit `data/*`,`.tmp_*`.
