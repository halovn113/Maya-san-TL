# Implementation Spec — First-Run Onboarding (3-tier AI setup) (cheap-AI)

> ⛔ **TRƯỚC KHI BÁO XONG — LUẬT TÍCH HỢP:** component UI phải được **import + MOUNT trong JSX + có nút/nav mở** và chạy **end-to-end** (KHÔNG chỉ tạo file). `useState`/store mới phải có chỗ **set**; props callback (`onX`) phải được **truyền ở chỗ mount**. Chi tiết: mục "LUẬT TÍCH HỢP" trong `[0-INDEX] Build Order.md`.

> Nhánh `feat/first-run-3tier` (từ `main`). Self-test, rồi người review. Bám tên file/endpoint.
> Mục tiêu: người mới chọn nhanh 1 trong **3 con đường** chạy AI. Đây là phần B6 của
> `Docs/AI Tuning & Local Settings Plan.md`, làm rõ thành spec code.

## 0. Bối cảnh & nguyên tắc
3 con đường (ghi rõ trong UI, **gợi ý mặc định = API** vì nhẹ + nhanh nhất cho người phổ thông):
1. **API (Cloud)** — dán key (DeepSeek/Gemini/OpenAI/Claude…). Nhanh, chất lượng cao, ~vài cent/cuốn. **Nút nổi bật nhất.**
2. **Local model (Built-in GGUF)** — chạy in-process, **không cần Ollama**. Engine `llama-cpp-python` (CPU) cài 1 lần (hoặc bundle sẵn khi đóng gói) → tải 1 model nhỏ → chạy offline. **PHẢI ghi cảnh báo: CPU chậm, hợp model nhỏ / chatbot; dịch dài nên dùng API hoặc GPU.**
3. **Advanced (dân tech)** — cài bản **CUDA** (GPU nhanh) / trỏ tới **Ollama / LM Studio** đang chạy / chỉnh GPU offload.

Nguyên tắc: **không bắt buộc Ollama**; engine là `llama-cpp-python` nhúng (đã có). Không block UI khi cài/tải (hiện progress). Lưu lựa chọn (đừng hỏi lại).

## 1. Hiện trạng (đã verify)
- `frontend/src/components/FirstRunWizard.tsx` — đã tồn tại (làm rõ/cấu trúc lại theo 3-tier).
- `backend/orchestration/llamacpp_installer.py`: `CudaVariant` (cpu=default ~30MB, cu121/cu124/cu126/rocm ~80MB), `install(variant)`, `download_model(model_id)` (presets qwen 0.5/1.5/3b), `list`/status helper.
- Endpoints (`api/router.py`): `GET /llamacpp/status`, `POST /llamacpp/install` {variant}, `POST /llamacpp/download-model` {model_id}, `GET /llamacpp/models`.
- `director/ai_provider.py` presets: cloud (openai/anthropic/deepseek/gemini…), **`llamacpp` (Built-in GGUF, type=builtin)**, `ollama`/`lmstudio`/`llama.cpp` (server, type=local). `RoleConfig` có `provider/model/base_url/api_key/gguf_path`.
- Global config: `GET/PUT /config/global` (lưu AiConfig template). `POST /ai/test-config` (test).

## 2. Backend (phần lớn ĐÃ có — chỉ thêm vài tiện ích)
- `GET /llamacpp/status` phải trả: `{installed: bool, variant?: str}` (engine `llama-cpp-python` đã cài chưa). Nếu chưa có, thêm.
- `GET /llamacpp/models` trả model **đã tải** (path + size) + danh sách **preset tải được** (id, label, size). Nếu thiếu, bổ sung.
- `POST /onboarding/complete` (mới, nhỏ) lưu cờ đã onboard vào global config (`{"onboarded": true}`); `GET /config/global` trả cờ để frontend biết có hiện wizard không. (Hoặc lưu cờ ở localStorage frontend — chọn 1; localStorage đơn giản hơn, KHÔNG cần backend.)
- **KHÔNG cần** sửa logic dịch.

## 3. Frontend — `FirstRunWizard.tsx` (3-tier)
Bố cục: tiêu đề ngắn + **3 thẻ lựa chọn** (token Warm Literary: `bg-surface/text-ink/border-line/accent`). Thẻ **API** làm nổi (viền accent + nhãn "Khuyến nghị").

**Thẻ 1 — API (Cloud):**
- Dropdown provider (cloud presets từ `GET /providers`: DeepSeek/Gemini/OpenAI/Claude/OpenRouter…), ô **API key**, (tùy) model.
- Nút **Kiểm tra** (`POST /ai/test-config`) → nếu OK, **Lưu** vào `PUT /config/global` (set shared hoặc cả director+translator+assistant cùng provider/key).
- Copy: "Nhanh, chất lượng cao, ~vài cent cho cả cuốn tiểu thuyết."

**Thẻ 2 — Local model (offline):**
- Bước A: kiểm `GET /llamacpp/status`. Nếu chưa cài engine → nút **"Cài engine (CPU ~30MB)"** → `POST /llamacpp/install {variant:"cpu"}` (hiện progress; KHÔNG block).
- Bước B: model picker (preset qwen **0.5B/1.5B**; gợi ý nhỏ cho CPU) → **"Tải"** → `POST /llamacpp/download-model {model_id}` (progress).
- Bước C: **Lưu** config: `provider:"llamacpp"`, `gguf_path:<model đã tải>` vào `/config/global`.
- ⚠️ Copy cảnh báo: "Chạy offline, miễn phí. **CPU chậm** — hợp model nhỏ / trợ lý; dịch sách dài nên dùng API hoặc bật GPU (Advanced)."

**Thẻ 3 — Advanced:**
- (a) **GPU:** chọn CUDA variant (`cu124` recommended) → `POST /llamacpp/install {variant}` + set `n_gpu_layers` (nếu Part B local-settings đã merge).
- (b) **Ollama / LM Studio đang chạy:** chọn preset `ollama`/`lmstudio` + `base_url` + model → test → lưu.
- Copy: "Cho người có GPU hoặc đã dùng Ollama/LM Studio."

**Điều hướng:** wizard chỉ hiện khi **chưa onboard** (cờ localStorage `mayachan_onboarded` hoặc `/config/global.onboarded`). Có nút "Bỏ qua". Sau khi xong → set cờ, đóng. Cho mở lại từ **AI Settings** ("Chạy lại thiết lập").

## 4. Ghi chú ĐÓNG GÓI (KHÔNG phải task DeepSeek — cho lúc build desktop)
- Khi đóng gói (PyInstaller/Tauri), **bundle `llama-cpp-python` CPU** vào app → user **chỉ cần tải model** (Bước A biến mất). CUDA vẫn tải thêm. Ghi nhận, không làm trong nhánh này.

## 5. Tự kiểm tra
- `import api.router` OK; `GET /llamacpp/status` trả `installed` bool; `GET /providers` có cloud + local; `GET /llamacpp/models` trả presets.
- Frontend `tsc --noEmit` = 0.
- Wizard: 3 thẻ render; chọn API → test→lưu gọi đúng endpoint (mock fetch); chọn Local → status→install→download→save gọi đúng thứ tự; cờ onboarded set sau khi xong (không hiện lại khi reload).
- Không cần test thật việc install/download (mạng/nặng) — chỉ kiểm gọi đúng API + lưu config.

## 6. Acceptance
- [ ] 3 thẻ rõ ràng; API nổi bật + nhãn "Khuyến nghị".
- [ ] API: test + lưu vào /config/global.
- [ ] Local: status→install(cpu)→download(model nhỏ)→lưu provider=llamacpp+gguf_path; có cảnh báo tốc độ.
- [ ] Advanced: CUDA install / Ollama-LM Studio connect.
- [ ] Cờ onboarded; mở lại được từ Settings; nút Bỏ qua.
- [ ] Dùng token Warm Literary; `tsc` sạch; không vỡ luồng cũ.

## 7. CẠM BẪY
- ⚠️ **Đừng để wizard block** khi cài/tải (vài chục MB→GB) — async + progress + cho hủy.
- ⚠️ **Local CPU chậm** — copy phải nói thật, kẻo user tưởng app dở. Gợi ý model **nhỏ** cho CPU.
- ⚠️ Mặc định nhấn mạnh **API** (đường nhẹ+nhanh cho phổ thông), không phải local.
- ⚠️ Lưu cờ onboarded để KHÔNG hỏi lại mỗi lần mở.
- ⚠️ `provider:"llamacpp"` cần `gguf_path` trỏ model đã tải (không phải `model` name kiểu ollama).
- ⚠️ Không commit `*.pyc`/`data/*.db*`.
