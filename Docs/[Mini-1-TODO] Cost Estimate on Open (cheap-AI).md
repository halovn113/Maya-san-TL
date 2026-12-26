# [Mini-1-TODO] Cost Estimate on Open — dự tính tiền API trước khi dịch (cheap-AI)

> Tính năng nhỏ: khi mở/import file, hiện **ước tính chi phí API** (khoảng `$thấp–$cao`) + số token + số chương, TRƯỚC khi bấm Dịch. Dùng lại hạ tầng [7] Usage (`pricing.py`) — không gọi AI, chỉ đếm.
>
> ⚠️ Đọc **⛔ LUẬT TÍCH HỢP** trong `Docs/[0-INDEX] Build Order.md` trước khi bắt đầu. Component/badge phải MOUNT + hiển thị thật, không chỉ tạo hàm.

---

## Bối cảnh — đã có sẵn 80%
- `backend/usage/pricing.py`:
  - `estimate_tokens(text: str) -> int` — heuristic ~4 ký tự/token, CJK ~2.
  - `cost(model, input_tokens, output_tokens, cache_tokens=0) -> float` — $ theo `PRICING`/override; model lạ → $0; local → $0.
- `backend/orchestration/import_service.py`: `get_import_service().load_chunks(root, file_id) -> dict` → `{"chunks": [{"chunk_index": int, "items": [{"text": str, ...}], ...}], ...}`.
- `backend/knowledge/knowledge_compiler.py`: `KnowledgeCompiler(project_root, target_lang=..., content_type=...).build_for_prompt(chunk_text, chunk_id="", current_chapter=0) -> tuple[str, dict]` — phần tử [0] là **context thật** sẽ nhồi vào prompt (glossary + nhân vật + style + …).
- `backend/api/translation.py`: `_load_ai_config(root)` đã có; lấy model qua `ai_config.get_role_config("translator").model`.

## Vì sao KHÔNG chỉ "đếm chữ × giá"
Chi phí thật bị chi phối bởi **context lặp mỗi chunk** (glossary/nhân vật/style nhồi lại từng chunk), không phải bản thân source. Phải nhân `context_per_chunk × số_chunk`. Và **prompt caching** (Anthropic/DeepSeek/OpenAI) làm phần lặp rẻ đi nhiều → trả về **một khoảng** `[thấp, cao]`.

---

## Backend — endpoint mới

**File:** `backend/api/translation.py` (thêm 1 route; tái dùng helper sẵn có).

```python
@router.get("/projects/{project_id}/estimate")
async def estimate_cost(project_id: str, file_id: str = "", model: str = "", output_ratio: float = 1.3):
    """Ước tính token + chi phí dịch (KHÔNG gọi AI). Trả khoảng [low, high]."""
    from orchestration.project_manager import get_project_manager
    from orchestration.import_service import get_import_service
    from knowledge.knowledge_compiler import KnowledgeCompiler
    from usage.pricing import estimate_tokens, cost

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    root = Path(project["root_path"])
    target_lang = project.get("target_lang", "") or "vi"

    # Model: ưu tiên query param, else config translator role
    if not model:
        ai_config = _load_ai_config(root)
        model = ai_config.get_role_config("translator").model or ""

    # Gom file_id cần ước tính
    if file_id:
        file_ids = [file_id]
    else:
        src = root / "source"
        file_ids = sorted({f.name.replace("_chunks.json", "") for f in src.glob("*_chunks.json")}) if src.exists() else []

    isvc = get_import_service()
    source_tokens = 0
    num_chunks = 0
    num_items = 0
    first_chunk_text = ""

    for fid in file_ids:
        try:
            data = isvc.load_chunks(str(root), fid)
        except FileNotFoundError:
            continue
        for ch in data.get("chunks", []):
            num_chunks += 1
            text = "\n".join(it.get("text", "") for it in ch.get("items", []))
            num_items += len(ch.get("items", []))
            source_tokens += estimate_tokens(text)
            if not first_chunk_text:
                first_chunk_text = text

    # Đo context THẬT 1 chunk (đại diện cho overhead nhồi mỗi chunk)
    ctx_per_chunk = 0
    if first_chunk_text:
        try:
            compiler = KnowledgeCompiler(root, target_lang=target_lang, content_type=project.get("content_type", "novel"))
            ctx_str, _ = compiler.build_for_prompt(first_chunk_text, chunk_id="estimate", current_chapter=0)
            ctx_per_chunk = estimate_tokens(ctx_str) + 150  # +150 ~ system prompt allowance
        except Exception:
            ctx_per_chunk = 300  # fallback an toàn nếu chưa bootstrap

    output_tokens = int(source_tokens * max(0.5, output_ratio))

    # CAO: không cache — mỗi chunk trả full context ở input rate
    input_high = source_tokens + ctx_per_chunk * num_chunks
    cost_high = cost(model, input_high, output_tokens)

    # THẤP: cache phần context lặp — chỉ chunk đầu trả full, còn lại ở cache rate
    repeated = ctx_per_chunk * max(0, num_chunks - 1)
    input_low_full = source_tokens + ctx_per_chunk  # phần tính input rate
    cost_low = cost(model, input_low_full, output_tokens, cache_tokens=repeated)

    return {
        "model": model or "(unknown)",
        "num_chunks": num_chunks,
        "num_items": num_items,
        "source_tokens": source_tokens,
        "context_tokens_per_chunk": ctx_per_chunk,
        "input_tokens": input_high,
        "output_tokens": output_tokens,
        "cost_low": round(min(cost_low, cost_high), 4),
        "cost_high": round(max(cost_low, cost_high), 4),
        "currency": "USD",
        "excludes": ["bootstrap", "delta", "humanizer"],
    }
```

> Endpoint nằm trên `router` đã mount trong `api/router.py` — KHÔNG cần đăng ký router mới. Xác nhận `router` của translation.py có prefix khớp các route `/projects/...` hiện có.

## Frontend

**1. `frontend/src/services/api.ts`** — thêm type + hàm:
```ts
export interface CostEstimate {
  model: string
  num_chunks: number
  num_items: number
  source_tokens: number
  context_tokens_per_chunk: number
  input_tokens: number
  output_tokens: number
  cost_low: number
  cost_high: number
  currency: string
  excludes: string[]
}

export async function getCostEstimate(projectId: string, fileId = '', model = ''): Promise<CostEstimate> {
  const params = new URLSearchParams()
  if (fileId) params.set('file_id', fileId)
  if (model) params.set('model', model)
  const res = await fetch(`${API_BASE}/projects/${projectId}/estimate?${params}`)
  if (!res.ok) throw new Error('estimate failed')
  return res.json()
}
```

**2. `frontend/src/components/ProjectDashboard.tsx`** — MOUNT badge ước tính gần nút Dịch / khu vực stats:
- Trong effect load (cùng chỗ gọi `getProjectSummary`), gọi `getCostEstimate(project.id)` → `setEstimate(...)`.
- Render badge khi có dữ liệu (ẩn nếu `num_chunks === 0` hoặc `cost_high === 0` tức local/free):
```tsx
{estimate && estimate.num_chunks > 0 && (
  <div className="text-xs text-muted flex items-center gap-1.5" title={t('estimate.note')}>
    <Icons.BarChart size={12} />
    {estimate.cost_high === 0
      ? t('estimate.free')
      : `≈ $${estimate.cost_low}–$${estimate.cost_high}`}
    <span className="text-muted/60">· {(estimate.input_tokens/1000).toFixed(0)}k tok · {estimate.num_chunks} {t('estimate.chunks')}</span>
  </div>
)}
```

**3. i18n** — thêm key vào CẢ 5 file `frontend/src/locales/*.json`:
- `estimate.note`: "Ước tính ±20%, chưa gồm bootstrap/delta/humanizer" (vi); dịch tương ứng en/ja/ko/zh.
- `estimate.free`: "Miễn phí (local)" / "Free (local)".
- `estimate.chunks`: "đoạn" / "chunks" / …

## CẠM BẪY
1. **`model` rỗng** (project chưa cấu hình) → `cost()` trả $0 → badge sẽ hiện "free" nhầm. Khi `model` rỗng, hiện `t('estimate.unknownModel')` ("Chưa chọn model") thay vì $0.
2. **Chưa bootstrap** → `build_for_prompt` có thể context rỗng/nhỏ → ước thấp. Đã có fallback `ctx_per_chunk = 300`. Đừng để exception làm vỡ endpoint.
3. **Local provider** (`_local`/gguf) → `cost_high === 0`: hiện "free", ĐỪNG hiện "$0–$0".
4. KHÔNG gọi AI, KHÔNG ghi UsageMeter ở đây — đây là dry-run, chỉ đếm.
5. `output_ratio` mặc định 1.3 (CJK→VI). Không hardcode chỗ khác.
6. File-id lấy từ tên `{file_id}_chunks.json` — `file_id` là uuid 8 ký tự không có `_`, nên `replace("_chunks.json","")` an toàn.

## Self-test
`backend/scripts/test_estimate.py`:
1. Tạo project tạm + 1 file chunks (2 chunk, vài item CJK) → gọi logic estimate → assert `num_chunks==2`, `source_tokens>0`, `cost_high >= cost_low >= 0`.
2. Model = `"claude-3-haiku"` → `cost_high > 0`; model = `""` → trả về có `model=="(unknown)"`.
3. Model local (`"_local"` / `"qwen2.5:3b"`) → `cost_high == 0`.
4. Endpoint wiring: `from api.translation import router` có route chứa `"estimate"`.

## Acceptance
- [ ] `GET /projects/{id}/estimate` trả JSON đúng shape, không gọi AI, không 500 khi chưa bootstrap.
- [ ] Mở Dashboard 1 project đã import → **thấy badge `≈ $low–$high · Nk tok · N đoạn`** (hoặc "free" nếu local), không phải chỉ tạo hàm.
- [ ] Project chưa chọn model → hiện "Chưa chọn model", không hiện $0.
- [ ] `npx tsc --noEmit` exit 0; `python scripts/test_estimate.py` pass.
- [ ] i18n đủ 5 ngôn ngữ; không commit `.tmp_*`, `data/*.db*`, `*.pyc`.
