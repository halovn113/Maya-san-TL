# AI Tuning & Local Settings — Plan

> Kế hoạch: (A) cải thiện thêm chất lượng dịch + (B) cho người dùng **tự chỉnh AI local như LM Studio**.
> Viết để giao cheap AI / session sau. Làm trên **nhánh riêng**, test, rồi review. Bám đúng tên file/field/shape.

## 0. Hiện trạng (đã verify trong code)
- `director/ai_provider.py` — `RoleConfig` chỉ có: `provider, model, base_url, api_key, temperature, max_tokens, gguf_path, api_version, api_format`. Mode `shared|separate`; 3 role `director/translator/assistant`. Có sẵn `generate()` + `generate_with_tools()`.
- `generate()` các provider chỉ truyền **temperature + max_tokens**. KHÔNG có top_p/top_k/repeat_penalty/min_p/seed/stop.
- `LlamaCppProvider`: `Llama(model_path, n_ctx=4096, n_threads=4, verbose=False)` — **hardcode**, **không** `n_gpu_layers` (không offload GPU → chậm).
- `translator/translator_ai.py`: `TRANSLATE_TEMPERATURE = 0.6` hardcode (translator KHÔNG theo temperature người dùng).
- `orchestration/llamacpp_installer.py`: `install(variant)` + `download_model` presets (qwen 0.5/1.5/3b).
- `frontend/src/components/AiSettingsDialog.tsx`: chỉ có slider **temperature** + ô **max_tokens** mỗi role. Chưa có top_p/top_k/n_ctx/GPU/model-picker local.

---

## PART B — Local AI self-tuning (LM Studio-like)  ← trọng tâm

### B1. Mở rộng `RoleConfig` (director/ai_provider.py)
Thêm field (đều optional, default an toàn = hành vi cũ):
```
top_p: float = 1.0
top_k: int = 0            # 0 = tắt
repeat_penalty: float = 1.1
min_p: float = 0.0
presence_penalty: float = 0.0
frequency_penalty: float = 0.0
seed: int = -1            # -1 = ngẫu nhiên
stop: list[str] = []      # default_factory=list
n_ctx: int = 4096         # context local
n_gpu_layers: int = 0     # -1 = offload hết lên GPU
n_threads: int = 0        # 0 = auto
```
Cập nhật `to_dict`/`from_dict` (dùng `data.get(...)` với default). KHÔNG đổi field cũ.

### B2. Truyền sampling qua `generate()` (chỗ DỄ SAI nhất — đọc kỹ §pitfalls)
- Mỗi provider build payload từ `self.config`.
- **OpenAI-compatible (`OpenAICompatibleProvider`):** chỉ gửi field chuẩn OpenAI → `temperature, max_tokens, top_p, frequency_penalty, presence_penalty, stop, seed`.
  - `top_k/repeat_penalty/min_p` **KHÔNG phải chuẩn OpenAI** → **chỉ gửi cho provider local** (ollama/lmstudio/llama.cpp-server/vllm) qua field mở rộng; **đừng gửi cho openai/anthropic/deepseek/... cloud strict** (sẽ 400).
  - Cách an toàn: whitelist theo `self.config.provider`. Cloud strict (openai, anthropic, deepseek, gemini, mistral, groq...) = chỉ field chuẩn. Local (ollama, lmstudio, llama.cpp, vllm, custom) = thêm top_k/repeat_penalty/min_p. (ollama nhận qua `options`, nhưng OpenAI-compat endpoint của ollama nuốt được top_k ở top-level — test kỹ; nếu lỗi thì bọc trong `extra_body`/bỏ qua.)
  - Chỉ thêm field khi khác default (vd `top_p < 1.0`) để tránh phá hành vi.
- **`LlamaCppProvider` (GGUF built-in):**
  - `Llama(model_path, n_ctx=self.config.n_ctx or 4096, n_threads=self.config.n_threads or None, n_gpu_layers=self.config.n_gpu_layers, verbose=False)`.
  - `create_chat_completion(..., temperature, max_tokens, top_p, top_k, repeat_penalty, min_p, seed, stop)` — llama.cpp nhận hết.
- **`AnthropicProvider`:** chỉ `temperature, max_tokens, top_p, stop_sequences` (Anthropic không có top_k kiểu OpenAI; bỏ phần không hỗ trợ).
- Giữ chữ ký `generate(system, user, **kwargs)` — kwargs override config nếu truyền.

### B3. Translator theo config (bỏ hardcode)
- `translator/translator_ai.py`: `provider` property đang ép `temperature=TRANSLATE_TEMPERATURE`. Đổi: dùng `self._role_config.temperature` nếu người dùng đã set, **else** `TRANSLATE_TEMPERATURE` (0.6) làm default. Truyền luôn top_p/top_k… từ role config. (Giữ 0.6 làm default literary nếu user chưa đụng.)

### B4. Quản lý model local
- `llamacpp_installer.py`: thêm `list_downloaded_models()` (quét thư mục models, trả tên + path + size). Endpoint `GET /llamacpp/models` đã có — đảm bảo trả cả model đã tải + path.
- Endpoint set `gguf_path` cho role = chọn từ model đã tải (hoặc người dùng tự nhập path).
- (tùy chọn) detect GPU để gợi ý `n_gpu_layers`.

### B5. UI — panel chỉnh kiểu LM Studio (`AiSettingsDialog.tsx`)
Mỗi role (director/translator/assistant) một khối, dùng token màu ngữ nghĩa (`bg-surface/text-ink/border-line/accent`):
- **Provider + Model**: dropdown provider; với local → dropdown model đã tải (gọi `/llamacpp/models`) + nút "Tải thêm" (gọi `/llamacpp/download-model`).
- **Sampling**: slider `temperature`, `top_p`, `top_k`, `repeat_penalty`; ô `max_tokens`. Mục "Nâng cao" (gập): `min_p`, `seed`, `stop` (mảng), `presence/frequency_penalty`.
- **Engine local** (chỉ hiện khi provider=llama.cpp/gguf): `n_ctx`, `n_gpu_layers` (slider 0→all), `n_threads`.
- Nút **Test** (đã có `/ai/test-config`) + **Lưu** per role.
- Hiển thị tên field thân thiện + tooltip ngắn (như LM Studio).

### B6. First-run: chọn API vs Local (+ GBNF cho assistant)
- Wizard first-run hỏi 1 lần: **dùng API (dán key)** hay **tải trợ lý local nhỏ** (gợi ý Qwen2.5-3B; tối thiểu 1.5B). Nhớ lựa chọn.
- Nếu chọn local tí hon (≤1B) cho **assistant** → bật **GBNF grammar-constrained decoding** (llama.cpp hỗ trợ `grammar=`) để ép Console xuất đúng action-JSON. Xem `Docs/console-architecture` (thiết kế đã nêu). *(Nếu chưa làm GBNF thì khuyến nghị assistant ≥1.5B.)*

---

## PART A — Cải thiện chất lượng dịch (đi kèm)

### A1. (từ B) Translator sampling tự chỉnh
temperature/top_p/repeat_penalty người dùng vặn được = đòn bẩy chất lượng trực tiếp. Default literary giữ 0.6.

### A2. Liền mạch giữa chunk (cross-chunk continuity)
Bơm **vài dòng dịch cuối của chunk trước** vào context chunk hiện tại (mục "Previous Translation" — kiểm tra `translator_ai.py` system prompt đã có chỗ này chưa, nối dữ liệu thật vào). → giữ giọng/đại từ nhất quán qua ranh giới chunk. Làm ở `translation/translation_loop.py` (truyền tail của chunk trước vào context builder).

### A3. Quality guard + retry 1 lần
Sau khi dịch 1 item, phát hiện hỏng → **retry 1 lần** với prompt nghiêm hơn:
- output vẫn còn nguyên tiếng nguồn / trùng y hệt source / rỗng / lẫn tiếng Anh (khi target≠en).
- Bắt được lỗi "còn sót tiếng Anh". Rẻ, hiệu quả. Làm trong `_translate_single_chunk` (hoặc translate_batch fallback).

### A4. Few-shot từ conventions/learning
Nhồi 1–2 cặp ví dụ (từ lessons/conventions đã chốt) vào prompt translator như demo → model bám style/xưng hô tốt hơn. Lấy từ `StyleManager.get_lessons_for_prompt` (đã có) + có thể thêm ví dụ câu.

### A5. (tham chiếu) Nguồn ZH qua sub re-timing
Đòn bẩy lớn nhất nhưng là feature riêng — xem `Docs/Translation Roadmap.md §B`.

---

## Phân vai khi triển khai
- **Cheap AI làm được:** B1 (thêm field), B5 (UI panel), B4 (list models), A3 (retry guard). Spec rõ field/endpoint.
- **Cần cẩn thận (model mạnh review):** **B2** (whitelist param theo provider — dễ làm vỡ cloud API), B3 (đừng phá default 0.6), A2 (đụng loop), B6 GBNF (cần llama.cpp grammar).
- Mỗi task: nhánh riêng, test offline (provider giả lập) + `import api.router` OK + `tsc --noEmit` sạch.

## ⚠️ CẠM BẪY
- ⚠️ **#1: đừng gửi `top_k/repeat_penalty/min_p` cho OpenAI/Anthropic/DeepSeek cloud** → trả 400. Whitelist theo provider (cloud strict = field chuẩn; local = thêm). Chỉ gửi field khi khác default.
- ⚠️ Giữ **default = hành vi cũ** (top_p=1.0, temp translator=0.6) để không làm tệ đi bản đang chạy.
- ⚠️ `n_threads=0`/`n_gpu_layers=0` phải map đúng sang llama.cpp (0 threads = auto → truyền `None`; n_gpu_layers=0 = CPU).
- ⚠️ Không hardcode lại; đọc từ `RoleConfig`. Cập nhật `to_dict/from_dict` kẻo settings không lưu.
- ⚠️ Không commit `*.pyc`/`data/*.db*` (đã gitignore).

## Trạng thái
- [ ] PART B (settings) — chưa bắt đầu ← ưu tiên (đúng yêu cầu "tự chỉnh như LM Studio")
- [ ] PART A (quality) — chưa bắt đầu
