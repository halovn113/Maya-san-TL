# Implementation Spec — Voice Profiles (D1) + Batch API (D2)

> ⛔ **TRƯỚC KHI BÁO XONG — LUẬT TÍCH HỢP:** component UI phải được **import + MOUNT trong JSX + có nút/nav mở** và chạy **end-to-end** (KHÔNG chỉ tạo file). `useState`/store mới phải có chỗ **set**; props callback (`onX`) phải được **truyền ở chỗ mount**. Chi tiết: mục "LUẬT TÍCH HỢP" trong `[0-INDEX] Build Order.md`.

> Hai mục từ `Translation Roadmap.md §D` (học từ MTLS). **D1 hợp cheap-AI**; **D2 phức tạp/async → cần cẩn thận
> (nên model mạnh implement hoặc review kỹ).** Mỗi mục 1 nhánh riêng, self-test, rồi người review.
> Không commit `*.pyc`/`data/*.db*`.

---

## D1 — Voice Profile cho nhân vật (nhánh `feat/voice-profiles`)

### Mục tiêu
Mỗi nhân vật có **hồ sơ giọng** (cách nói/tự xưng/gọi người khác/register). Khi nhân vật xuất hiện trong chunk,
**inject hồ sơ giọng vào prompt translator + humanizer** → thoại nhất quán, đúng xưng hô. (Trị "sượng/xưng hô".)

### Hiện trạng
- `backend/memory/wiki.py`: `WikiManager.add_entry(category, name, ..., speech_pattern="", extra=None)`; entry character có `speech_pattern` (mỏng) + `extra`. `find_entity(text)` trả character xuất hiện trong text.
- `backend/knowledge/knowledge_compiler.py` `build_for_prompt`: đã lấy `relevant_wiki = wiki.find_entity(chunk_text)` và in mục "Characters" (name/role/speech_pattern) vào context.
- `director/bootstrap.py` + `director/delta_updater.py`: trích character (name/gender/role/description/speech_pattern) bằng AI.

### Việc
1. **Field giọng (wiki.py):** character entry thêm `voice_profile: str` (mô tả giọng: tông, tật ngôn ngữ, độ trang trọng), `self_term: str` (cách tự xưng, vd "ta/tôi/bổn cung"), `address_default: str` (cách gọi người khác mặc định). Lưu qua `extra` hoặc field trực tiếp (thêm vào `add_entry`/`update_entry` + to_dict). Default "" = như cũ.
2. **Trích lúc bootstrap/delta:** prompt trích character thêm yêu cầu trả `voice_profile`/`self_term`/`address_default` (đa ngôn ngữ). Map vào entry. (Nếu model không trả → để trống, KHÔNG crash.)
3. **Inject (knowledge_compiler):** trong mục "Characters" của `build_for_prompt`, với mỗi nhân vật xuất hiện, thêm dòng giọng:
   `- {name} ({role}): {voice_profile}; tự xưng "{self_term}", gọi người khác "{address_default}"` (bỏ phần rỗng).
   → Translator + Humanizer (đều dùng build_for_prompt) tự nhận.
4. **(tùy chọn) Console:** action `set_voice` (source=tên nhân vật, voice/self_term/address) — chỉ làm nếu dễ; không bắt buộc bản đầu.

### Self-test
- Tạo project, `WikiManager.add_entry(category="character", name="X", voice_profile="lạnh lùng, nói trống không", self_term="ta")`; `build_for_prompt(text chứa "X")` → context có chuỗi giọng của X.
- `import api.router` OK; round-trip to_dict/from_dict giữ field mới.

### Pitfalls
- ⚠️ Field giọng rỗng → bỏ qua khi render (đừng in "(): ;"). Default = hành vi cũ.
- ⚠️ Đừng phá `find_entity`/`speech_pattern` cũ.
- ⚠️ Token cap: compiler đã cap ~1500 token cho wiki+dict — voice_profile nên NGẮN (1 câu), giới hạn số nhân vật inject (đã `[:5]`).

---

## D2 — Batch API async (-50% chi phí) (nhánh `feat/batch-api`)  ⚠️ KHÓ

### Mục tiêu
Chế độ "dịch nền giá rẻ": gom toàn bộ item cần dịch → gửi **Batch API** của provider (async, ~1h, **-50%**) →
poll → ghi cache + ráp output. Toggle với "dịch realtime" hiện tại.

### Vì sao KHÓ (đọc trước khi nhận)
- **Provider-specific + bất đồng bộ:** Anthropic **Message Batches API** (`POST /v1/messages/batches`, poll `GET .../{id}`), OpenAI **Batches** (upload file JSONL → `POST /v1/batches`, poll, tải kết quả). Mỗi cái format KHÁC nhau; chỉ vài provider hỗ trợ (Anthropic/OpenAI/Gemini). Local/ollama KHÔNG có batch.
- Phải lưu **trạng thái job** (id batch + mapping item↔custom_id) để poll lại sau khi đóng app.
- → **Không phải task cheap-AI điển hình.** Khuyến nghị: model mạnh dựng khung, hoặc làm từng provider một (Anthropic trước).

### Thiết kế (đề xuất)
1. **Provider thêm khả năng batch** (chỉ provider hỗ trợ): method `supports_batch()` + `submit_batch(requests) -> batch_id` + `poll_batch(batch_id) -> {status, results?}`. Anthropic trước (đơn giản hơn OpenAI vì không cần upload file).
2. **`translation/batch_translate.py`:** gom tất cả item chưa cache (toàn file) thành requests (mỗi item 1 custom_id = chunk_id+idx) với cùng system/context như `_translate_single_chunk` → `submit_batch`. Lưu `batch_jobs.json` (batch_id, file_id, version, mapping).
3. **Endpoint:** `POST /translate/start-batch {file_id}` → submit, trả `batch_id`. `GET /translate/batch-status/{batch_id}` → poll; khi done → ghi vào `TranslationCache` + assemble `_translated.json`.
4. **UI:** toggle "Dịch nền rẻ (~1h, -50%)" ở màn dịch; hiện trạng thái job; cho đóng app rồi quay lại poll.
5. **Fallback:** provider không hỗ trợ batch → disable toggle + giải thích.

### Pitfalls
- ⚠️ Mapping `custom_id ↔ item` phải chắc để ráp đúng thứ tự (giống batch trong-chunk hiện tại nhưng quy mô cả file).
- ⚠️ Lưu job ra đĩa để **poll lại sau khi restart** (batch chạy tới ~24h).
- ⚠️ Tôn trọng cache version (giống realtime): submit với version hiện tại; khi nhận, set cache đúng version.
- ⚠️ Chỉ bật cho provider hỗ trợ; đừng gửi batch cho local/ollama.
- ⚠️ Đây là tính năng lớn — làm Anthropic trước, test với batch nhỏ; đừng ôm hết provider 1 lần.

---

## Ưu tiên
- **D1 trước** (rẻ, cheap-AI, trị thoại) → review nhanh.
- **D2 sau** (lớn, async) — cân nhắc để model mạnh làm/review; bắt đầu chỉ với Anthropic.
