# [12-TODO] AI Settings — Thinking / Effort controls + cảnh báo (cheap-AI)

> **Mục đích:** Hiện trong **AI Settings** (`frontend/src/components/AiSettingsDialog.tsx`) 2 control mới — **Thinking** (bật/tắt suy luận) và **Effort** (độ sâu suy luận) — kèm một **khối cảnh báo** giải thích chỉnh sẽ ảnh hưởng ra sao. Sampling params (temperature/top_p/…) **đã có sẵn** UI; chỉ thêm phần Reasoning + cảnh báo.
>
> **Backend ĐÃ XONG** (Claude): `RoleConfig`/`AiConfig` đã có `enable_thinking` (null|true|false) và `reasoning_effort` ("" |"low"|"medium"|"high"|"max"), round-trip qua `to_dict`/`from_dict`, và chỉ gửi cho **DeepSeek** (provider khác tự bỏ qua). **KHÔNG cần đụng backend.**
>
> **Owner:** cheap-AI dựng UI · **Claude review.** Chỉ sửa **1 file**: `AiSettingsDialog.tsx`.

---

## ⛔ LUẬT KHÔNG XÓA CODE LÂN CẬN
Sửa đúng các điểm dưới đây. KHÔNG đổi `SamplingSlider`, các section Sampling/Advanced/Engine, hay logic provider sẵn có. Sau khi sửa: `git diff AiSettingsDialog.tsx` chỉ thấy đúng phần thêm mới + 2 chỗ map load/save. `cd frontend && npx tsc --noEmit` phải exit 0.

---

## Bối cảnh code (đọc trước)
- `roleConfig` là `Record<string, string>` phẳng (mọi giá trị là **string**). `defaultConfig()` (~dòng 43) khai báo tất cả key mặc định.
- `RoleConfigPanel` (~dòng 90) nhận `roleConfig` + `onChange(field, value)`. Section "Sampling" render ~dòng 290.
- **Load** từ backend → roleConfig: đoạn `str(cfg.temperature, '0.3')`… (~dòng 380–392) map config object (số/bool) sang string cho UI.
- **Save**: tìm chỗ gom `roleConfig` thành payload gửi `updateAiConfig`/`updateGlobalAiConfig` (grep `updateAiConfig(` và `parseFloat`/`parseInt` trong file) — đây là nơi đổi string → kiểu đúng.

⚠️ `enable_thinking` là **tri-state**: backend nhận `null` (auto) / `true` / `false`. Trong UI biểu diễn bằng string `'auto' | 'on' | 'off'`. `reasoning_effort` là string thẳng (`'' | 'low' | 'medium' | 'high' | 'max'`).

---

## Việc cần làm

### 1. Mặc định + load/save mapping

**a) `defaultConfig()`** — thêm 2 key:
```ts
enable_thinking: 'auto',   // 'auto' | 'on' | 'off'
reasoning_effort: '',      // '' | 'low' | 'medium' | 'high' | 'max'
```

**b) Load** (chỗ `str(cfg.temperature, …)`): thêm map từ backend value → string UI:
```ts
enable_thinking: cfg.enable_thinking === true ? 'on' : cfg.enable_thinking === false ? 'off' : 'auto',
reasoning_effort: cfg.reasoning_effort || '',
```
> Làm cho **cả** director và translator (và shared nếu có), giống cách temperature đang được map cho từng role.

**c) Save** (chỗ build payload, nơi `temperature: parseFloat(...)`): thêm:
```ts
enable_thinking: rc.enable_thinking === 'on' ? true : rc.enable_thinking === 'off' ? false : null,
reasoning_effort: rc.reasoning_effort || '',
```
> `rc` = object roleConfig tương ứng đang được serialize. Map `'auto' → null`. KHÔNG gửi string `'auto'` xuống backend.

### 2. UI — thêm section "Suy luận (Reasoning)" trong `RoleConfigPanel`

Đặt **ngay trên** section `{/* ── Sampling Parameters ── */}` (~dòng 290). Hiện **cho mọi provider** (backend tự bỏ qua nếu không hỗ trợ — đừng tự gate ẩn đi, để cảnh báo lo việc giải thích). Dùng 2 `<select>` cho gọn (không cần slider):

```tsx
{/* ── Suy luận (Reasoning) ─────────────────────── */}
<div className="mt-3">
  <h5 className="text-[10px] text-muted uppercase tracking-wider mb-2">Suy luận (Reasoning)</h5>
  <div className="flex flex-wrap gap-3">
    <label className="flex-1 min-w-[120px] text-[10px] text-muted">
      <span className="block mb-1">Thinking</span>
      <select
        value={roleConfig.enable_thinking || 'auto'}
        onChange={(e) => onChange('enable_thinking', e.target.value)}
        className="w-full bg-surface border border-line rounded px-2 py-1 text-xs text-ink"
      >
        <option value="auto">Auto (mặc định của model)</option>
        <option value="on">Bật suy luận</option>
        <option value="off">Tắt suy luận</option>
      </select>
    </label>
    <label className="flex-1 min-w-[120px] text-[10px] text-muted">
      <span className="block mb-1">Effort (độ sâu)</span>
      <select
        value={roleConfig.reasoning_effort || ''}
        onChange={(e) => onChange('reasoning_effort', e.target.value)}
        className="w-full bg-surface border border-line rounded px-2 py-1 text-xs text-ink"
      >
        <option value="">Mặc định</option>
        <option value="low">Thấp</option>
        <option value="medium">Vừa</option>
        <option value="high">Cao</option>
        <option value="max">Tối đa</option>
      </select>
    </label>
  </div>

  {/* Cảnh báo — copy y nguyên, KHÔNG tự diễn đạt lại */}
  <div className="mt-2 text-[10px] leading-relaxed text-amber-700/90 bg-amber-500/10 border border-amber-500/30 rounded-lg px-3 py-2">
    <p className="font-semibold mb-1">⚠️ Lưu ý khi chỉnh</p>
    <ul className="list-disc pl-4 space-y-0.5">
      <li><b>Hiện chỉ áp dụng cho DeepSeek V4</b> (flash/pro). Provider khác sẽ bỏ qua 2 mục này.</li>
      <li><b>Tắt suy luận</b>: rẻ &amp; nhanh hơn (ít token output), NHƯNG khi dịch lô nhiều đoạn dễ <b>bỏ sót / để nguyên tiếng gốc ở các đoạn giữa</b>. Với vai trò <b>Dịch (translator)</b> nên để <b>Auto</b> hoặc <b>Bật</b>.</li>
      <li><b>Effort cao</b> → suy luận kỹ hơn, chất lượng nhỉnh hơn nhưng <b>tốn token &amp; chậm hơn</b>. <b>Thấp</b> → nhanh/rẻ, đủ cho việc đơn giản.</li>
      <li><b>Sampling (Temperature/Top P…)</b>: Temperature cao → văn sáng tạo hơn nhưng dễ <b>lệch thuật ngữ/tên</b>; quá thấp → văn cứng, máy móc.</li>
    </ul>
  </div>
</div>
```

> Class màu: nếu repo có biến màu cảnh báo riêng thì dùng cho khớp theme; nếu không, giữ `amber` như trên (đã hợp tông sáng của app).

---

## ✅ Verify
1. `cd frontend && npx tsc --noEmit` → exit 0.
2. Mở AI Settings: thấy section **Suy luận** với 2 dropdown + khối cảnh báo, ở **cả** Director và Translator (và Shared nếu đang ở chế độ Shared).
3. Đặt Translator: Thinking=Tắt, Effort=Thấp → **Lưu** → mở lại dialog: vẫn giữ đúng lựa chọn (round-trip qua backend OK).
4. Kiểm payload lưu: `enable_thinking` là `true/false/null` (KHÔNG phải `'auto'`), `reasoning_effort` là `''/'low'/...`. (Có thể xem `backend/data/ai_config.json` hoặc config.json của project.)
5. Đổi provider sang non-DeepSeek (vd Ollama) → section vẫn hiện + cảnh báo nói rõ "chỉ DeepSeek" (không cần ẩn).

> Sau khi sửa: `git diff` xác nhận chỉ đụng `AiSettingsDialog.tsx`, đúng 3 nhóm thay đổi (defaultConfig, load, save) + 1 section UI mới. Không refactor thêm.
