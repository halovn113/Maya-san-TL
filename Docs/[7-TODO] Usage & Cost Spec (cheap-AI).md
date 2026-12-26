# Implementation Spec — Usage & Cost Tracking (cheap-AI)

> ⛔ **TRƯỚC KHI BÁO XONG — LUẬT TÍCH HỢP:** component UI phải được **import + MOUNT trong JSX + có nút/nav mở** và chạy **end-to-end** (KHÔNG chỉ tạo file). `useState`/store mới phải có chỗ **set**; props callback (`onX`) phải được **truyền ở chỗ mount**. Chi tiết: mục "LUẬT TÍCH HỢP" trong `[0-INDEX] Build Order.md`.

> Nhánh `feat/usage-cost` (từ `main`). Self-test, review, merge. Không commit `*.pyc`/`data/*.db*`/`data/*.jsonl`.
> Cho người dùng API **thấy token + chi phí** (tổng đang-chạy + bảng history). Local = $0. Số là **ƯỚC TÍNH** (BYO-key).

## 0. Hiện trạng (đã verify)
- `director/ai_provider.py`: mỗi provider `async def generate(system, user, ...) -> str` **chỉ trả text**. Response API **CÓ usage**:
  - OpenAI-compat: `resp.json()["usage"]` → `prompt_tokens`, `completion_tokens` (DeepSeek thêm `prompt_cache_hit_tokens`…).
  - Anthropic: `resp.json()["usage"]` → `input_tokens`, `output_tokens` (+ `cache_*`).
  - LlamaCpp: `create_chat_completion(...)["usage"]` (local → cost 0).
- Mọi lệnh AI đi qua `generate()` (translator, humanizer, bootstrap, delta, consistency, console).

## 1. Backend — capture KHÔNG đổi chữ ký generate()
- `backend/usage/meter.py` → `UsageMeter` singleton:
  - `record(model: str, input_tokens: int, output_tokens: int, cache_tokens: int = 0, role: str = "", project_id: str = "")` → append event {ts, model, role, project_id, in, out, cache, cost} vào bộ nhớ + ghi `backend/data/usage.jsonl` (append).
  - `summary(project_id=None)` → {total_cost, total_in, total_out, by_model:{...}}. `history(limit=100)`. `reset(project_id=None)`.
  - Context (tùy chọn, để gắn project/role mà KHÔNG đổi chữ ký generate): `contextvars.ContextVar` `_usage_ctx` = {project_id, role}; `set_context(project_id, role)`. Caller (translation_loop/console…) gọi `set_context` trước khi dịch. Provider đọc ctx khi record. Không set → để rỗng (không crash).
- **Providers (`ai_provider.py`):** sau khi parse text, **trước khi return**, lấy `usage` từ response → `get_usage_meter().record(model=self.model, input_tokens=..., output_tokens=..., cache_tokens=..., **ctx)`. 
  - Provider không trả usage (local cũ / lỗi) → fallback **ước tính**: `in≈len(system+user)//4`, `out≈len(text)//4`. record với cờ `estimated=True`.
  - **KHÔNG đổi return của generate** (vẫn trả text) — chỉ side-effect record.

## 2. Pricing (editable, "ước tính")
- `backend/usage/pricing.py`: `PRICING` ($/1M tokens) cho model/provider phổ biến:
  ```python
  PRICING = {  # input, output, cache_hit ($/1M)
    "deepseek-chat": {"in":0.27,"out":1.10,"cache":0.07},
    "deepseek-v4-flash": {...}, "gpt-4o-mini": {...}, "claude-...": {...},
    "gemini-2.0-flash": {...}, "_local": {"in":0,"out":0,"cache":0},
  }
  def cost(model, in_, out, cache=0) -> float  # khớp tên model gần đúng; local/không-khớp → 0 hoặc rate user đặt
  ```
- **Cho user sửa rate**: lưu override trong global config (`/config/global` hoặc `data/pricing_overrides.json`). Local provider → 0.
- **Label "ước tính" ở MỌI nơi hiển thị** (giá đổi + cache không chính xác tuyệt đối + BYO-key = tiền trên tài khoản họ).

## 3. Endpoints (`api/usage.py` router mới, mount trong router.py)
- `GET /usage/summary?project_id=` → tổng + by_model.
- `GET /usage/history?limit=100&project_id=` → list event (mới nhất trước).
- `GET /usage/pricing` · `PUT /usage/pricing` (sửa rate).
- `DELETE /usage?project_id=` (reset).

## 4. Frontend
- **Widget header** (như "0%/$" của MCAI): tổng đang chạy `~$0.42 · 1.6M in / 0.5M out` (gọi `/usage/summary`, refresh sau mỗi lần dịch). Local → "Local (free)".
- **Tab/Dialog "Chi phí"**: bảng history (time/model/in/out/cost/role) + breakdown by-model + **ô sửa rate** + nút reset. Token Warm Literary.
- Nhãn nhỏ **"ước tính"** cạnh con số.

## 5. Self-test
- `import api.router` OK.
- `UsageMeter.record(...)` → `summary()`/`history()` đúng; ghi/đọc `usage.jsonl`.
- `pricing.cost("deepseek-chat", 1_000_000, 1_000_000)` ≈ input+output rate; `cost("_local",...)`=0; model lạ → 0 (không crash).
- Provider parse usage: mock response có `usage` → meter record đúng; response KHÔNG usage → fallback ước tính (không crash).
- `tsc --noEmit` = 0; widget hiện tổng; history render.

## 6. Acceptance
- [ ] generate() **vẫn trả text như cũ**; usage được record side-effect (không đổi chữ ký, không vỡ caller).
- [ ] Tổng đang-chạy + bảng history; per-project + global.
- [ ] Pricing editable; local = $0; nhãn "ước tính".
- [ ] Fallback ước tính khi provider không trả usage.
- [ ] `import api.router` OK; `tsc` sạch; không vỡ luồng dịch.

## 7. CẠM BẪY
- ⚠️ **KHÔNG đổi chữ ký `generate()`** (nhiều nơi gọi) — chỉ record side-effect trước khi return.
- ⚠️ Provider/local không trả usage → **fallback ước tính** (chars//4), đừng để 0 hết hoặc crash.
- ⚠️ Tên model khớp pricing "gần đúng" (vd "deepseek-chat" vs "deepseek/deepseek-v4-flash") — chuẩn hóa/substring match; không khớp → rate 0 + cho user thêm.
- ⚠️ **Label "ước tính"** + cho sửa rate (giá đổi liên tục); đừng cam kết con số là hóa đơn thật.
- ⚠️ `usage.jsonl` ghi vào `data/` → **thêm `backend/data/*.jsonl` vào `.gitignore`** (đừng track).
- ⚠️ Async: nhiều generate chạy song song (batch/delta) → record phải an toàn (append, không race ghi file → dùng lock nhỏ hoặc ghi nối dòng).
