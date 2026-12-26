# Implementation Spec — Local AI Settings / Sampling (Part B) (giao cho AI giá rẻ)

> **Spec để 1 AI khác implement.** Nhánh riêng `feat/local-ai-settings` (từ `main`), tự test §6, rồi để người review.
> Bám đúng tên file/field. Bối cảnh: `Docs/AI Tuning & Local Settings Plan.md` (Part B). Mục tiêu: cho người
> dùng chỉnh sampling/engine AI như **LM Studio**. Spec này làm **backend core (B1+B2+B3)** — phần dễ làm vỡ nhất.
> UI (B5) là task SAU, làm khi B1 đã có.

## 0. Quy tắc vàng
- **Default = HÀNH VI CŨ.** Mọi field mới có default trung tính (top_p=1.0, top_k=0, repeat_penalty=1.1, translator temp vẫn 0.6). KHÔNG được làm bản đang chạy tệ đi.
- Additive. Không refactor linh tinh. Không commit `*.pyc` / `data/*.db*` (đã gitignore).

## 1. Hiện trạng (đã verify)
- `backend/director/ai_provider.py`:
  - `RoleConfig` (dataclass) có: `provider, model, base_url, api_key, temperature, max_tokens, gguf_path, api_version, api_format` + `to_dict`/`from_dict`/`from_preset`.
  - 3 provider, mỗi cái `async def generate(self, system_prompt, user_prompt, temperature=None, max_tokens=None)`:
    - `OpenAICompatibleProvider` (~dòng 289): build `payload = {"model","messages","temperature","max_tokens","stream":False}` POST `/chat/completions`. (Có nhánh `api_format=="anthropic"` riêng.)
    - `AnthropicProvider` (~468): `payload={"model","system","messages","temperature","max_tokens"}` POST `/messages`.
    - `LlamaCppProvider` (~561): `Llama(model_path, n_ctx=4096, n_threads=4, verbose=False)` rồi `llm.create_chat_completion(messages, temperature, max_tokens)`.
- `backend/translator/translator_ai.py`: `TRANSLATE_TEMPERATURE = 0.6`; `provider` property build `RoleConfig(..., temperature=TRANSLATE_TEMPERATURE, ...)` → ép cứng, không theo người dùng.

## 2. B1 — Mở rộng `RoleConfig` (ai_provider.py)
Thêm field (default trung tính):
```python
top_p: float = 1.0
top_k: int = 0
repeat_penalty: float = 1.1
min_p: float = 0.0
presence_penalty: float = 0.0
frequency_penalty: float = 0.0
seed: int = -1
stop: list[str] = field(default_factory=list)
n_ctx: int = 4096
n_gpu_layers: int = 0
n_threads: int = 0
```
- Cập nhật `to_dict()` (thêm hết) và `from_dict()` (dùng `data.get("top_p", 1.0)`… ; `stop=data.get("stop", [])`).
- `RoleConfig` đã `import` field? (`from dataclasses import dataclass, field` — thêm `field` nếu thiếu.)
- KHÔNG đổi field cũ. `AiConfig.from_dict`/`to_dict` chuyển tiếp 3 role như cũ (RoleConfig.from_dict lo phần mới).

## 3. B2 — Truyền sampling vào `generate()`  ⚠️ PHẦN DỄ VỠ NHẤT
Mục tiêu: build payload từ `self.config`, nhưng **KHÔNG gửi param llama-only cho cloud strict** (sẽ HTTP 400).

Thêm 1 helper module-level:
```python
# Cloud APIs theo chuẩn OpenAI: KHÔNG nhận top_k/repeat_penalty/min_p.
_OPENAI_STRICT = {"openai","anthropic","deepseek","gemini","mistral","groq","together",
                  "openrouter","azure","xai","perplexity","fireworks","cerebras","moonshot"}
def _is_local_provider(provider: str) -> bool:
    return provider not in _OPENAI_STRICT   # ollama/lmstudio/llama.cpp/vllm/custom/... = local-lenient
```

**`OpenAICompatibleProvider.generate`:** sau khi có `temp/max_tok`, build payload và **chỉ thêm field khi khác default**:
```python
payload = {"model": self.model, "messages": [...], "temperature": temp,
           "max_tokens": max_tok, "stream": False}
c = self.config
if c.top_p != 1.0: payload["top_p"] = c.top_p
if c.frequency_penalty: payload["frequency_penalty"] = c.frequency_penalty
if c.presence_penalty:  payload["presence_penalty"]  = c.presence_penalty
if c.stop:  payload["stop"] = c.stop
if c.seed is not None and c.seed >= 0: payload["seed"] = c.seed
# Local-lenient mới gửi các param ngoài chuẩn OpenAI:
if _is_local_provider(c.provider):
    if c.top_k:                 payload["top_k"] = c.top_k
    if c.repeat_penalty != 1.1: payload["repeat_penalty"] = c.repeat_penalty
    if c.min_p:                 payload["min_p"] = c.min_p
```
(Giữ nguyên nhánh `api_format=="anthropic"` — chỉ thêm `top_p`/`stop` nếu muốn, KHÔNG top_k.)

**`AnthropicProvider.generate`:** chỉ thêm `if c.top_p != 1.0: payload["top_p"]=c.top_p` và `if c.stop: payload["stop_sequences"]=c.stop`. KHÔNG top_k/repeat_penalty.

**`LlamaCppProvider`:**
- `_get_llm()`: `Llama(model_path=self.config.gguf_path, n_ctx=self.config.n_ctx or 4096, n_threads=(self.config.n_threads or None), n_gpu_layers=self.config.n_gpu_layers, verbose=False)`.
- `create_chat_completion(messages=..., temperature=temp, max_tokens=max_tok, top_p=c.top_p, top_k=c.top_k or 40, repeat_penalty=c.repeat_penalty, min_p=c.min_p, seed=c.seed, stop=(c.stop or None))`.

## 4. B3 — Translator theo config (bỏ hardcode)
`translator/translator_ai.py` `provider` property: thay
`temperature=TRANSLATE_TEMPERATURE`
bằng `temperature=(self._role_config.temperature if <user đã set> else TRANSLATE_TEMPERATURE)`.
Đơn giản nhất: **không override nữa** — copy nguyên `self._role_config` (đã gồm temperature + sampling người dùng), và CHỈ fallback `TRANSLATE_TEMPERATURE` khi `temperature` còn ở default cũ (0.3). Tức:
```python
temp = self._role_config.temperature
if temp == 0.3:   # giá trị default chung, coi như "chưa chỉnh cho dịch" → dùng literary 0.6
    temp = TRANSLATE_TEMPERATURE
```
Và build RoleConfig truyền kèm top_p/top_k/repeat_penalty/... từ `self._role_config` (đừng bỏ rơi).

## 5. (Follow-on, KHÔNG bắt buộc trong task này)
- B4: `llamacpp_installer.list_downloaded_models()` + endpoint trả model đã tải.
- B5: UI `AiSettingsDialog.tsx` — slider top_p/top_k/repeat, ô n_ctx/n_gpu_layers/n_threads, model-picker local. (Task riêng, sau khi B1 merge.)
- B6: first-run API-vs-local + GBNF assistant.
Ghi rõ trong PR là "chỉ làm B1+B2+B3".

## 6. Tự kiểm tra TRƯỚC khi báo xong
- `cd backend && python -c "import api.router; print('ok')"` → không lỗi.
- **RoleConfig round-trip:**
  ```python
  from director.ai_provider import RoleConfig
  rc = RoleConfig.from_dict({"provider":"ollama","top_p":0.9,"top_k":40,"n_gpu_layers":-1,"stop":["</s>"]})
  assert rc.top_p==0.9 and rc.top_k==40 and rc.n_gpu_layers==-1 and rc.stop==["</s>"]
  assert RoleConfig.from_dict(rc.to_dict()).top_p==0.9   # to_dict/from_dict round-trips
  ```
- **Payload whitelist (QUAN TRỌNG) — KHÔNG cần network, chỉ kiểm payload build:**
  - Refactor build-payload ra hàm/đoạn kiểm được, hoặc test gián tiếp: với `provider="openai", top_k=40` → payload KHÔNG có key `top_k`. Với `provider="ollama", top_k=40` → payload CÓ `top_k`. (Có thể tạm in payload ra để assert.)
- **Default không đổi:** `RoleConfig()` (mặc định) → payload chỉ có temperature/max_tokens/stream như cũ (không field thừa).
- **Translator:** với role translator chưa chỉnh (temperature default) → vẫn dùng 0.6.
- `cd frontend && npx tsc --noEmit` → 0 (nếu có đụng frontend; task này chủ yếu backend → có thể không cần).

## 7. Acceptance criteria
- [ ] RoleConfig có đủ field mới + to_dict/from_dict round-trip.
- [ ] Cloud strict (openai/anthropic/deepseek…) KHÔNG nhận top_k/repeat_penalty/min_p trong payload.
- [ ] Local (ollama/lmstudio/llama.cpp) CÓ nhận khi user set.
- [ ] LlamaCpp dùng n_ctx/n_threads/n_gpu_layers từ config.
- [ ] Translator vẫn 0.6 khi chưa chỉnh; theo user khi đã chỉnh.
- [ ] `import api.router` OK; default behavior không đổi.

## 8. CẠM BẪY
- ⚠️ **#1: top_k/repeat_penalty/min_p gửi cho OpenAI/Anthropic/DeepSeek/Gemini → 400.** Phải whitelist (`_is_local_provider`).
- ⚠️ Chỉ thêm field khi **khác default** → tránh phá provider khó tính nuốt field thừa.
- ⚠️ `n_threads=0` → truyền `None` cho Llama (auto). `n_gpu_layers=0` = CPU (hợp lệ, giữ).
- ⚠️ Phải sửa `to_dict` + `from_dict` cùng lúc, nếu không settings không lưu/không tải.
- ⚠️ Đừng đổi default `temperature=0.3` chung và `TRANSLATE_TEMPERATURE=0.6`.
