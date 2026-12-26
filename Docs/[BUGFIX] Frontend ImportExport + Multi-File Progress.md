# [BUGFIX] Frontend — ImportExport Dialog + Multi-File Progress

**Status**: Ready to implement
**Scope**: 2 BUGs, 6 MISSING items, 1 IMPROVEMENT in `App.tsx`, `ImportExportDialog.tsx`, and `translation.py`. All are isolated changes — no architecture change.
**Target executor**: DeepSeek. Reviewer: Main.
**Phasing**: 2 batches. A: Dialog bugs (BUG-01, BUG-02, M-01). B: Multi-file progress (M-02 through M-06) + WS events.
**Test gate**: `npx tsc --noEmit` clean after each batch. `python -m pytest tests/ -q` unaffected.

---

## BUG-01 — `App.tsx:1488` Dialog closed before export completes

**Symptom**: User clicks an export button in the dialog. The dialog closes immediately; if export fails, the error is shown as a toast but the user can't see *which* format caused it. Progress spinner inside the dialog never shows.

**Root cause**: `App.tsx` `handleExport` (line 1484) calls `setShowImportExport(false)` at line 1488 — *before* `await exportTranslation(...)` at line 1490.

```js
// Current (broken):
const handleExport = useCallback(async (format, mode) => {
  setExporting(true)
  setShowExportMenu(false)
  setShowImportExport(false)          // ← closes dialog here, before export runs
  try {
    const result = await exportTranslation(...)
```

**Fix**: Remove `setShowImportExport(false)` from `handleExport` in `App.tsx`. `ImportExportDialog.tsx:77` already calls `onClose()` after `await onExport(...)` resolves — that is the correct close point.

```js
// After fix:
const handleExport = useCallback(async (format, mode) => {
  setExporting(true)
  setShowExportMenu(false)
  // removed: setShowImportExport(false)
  try {
    const result = await exportTranslation(...)
```

No change needed in `ImportExportDialog.tsx` — its `onClose()` call on line 77 is already correct.

---

## BUG-02 — `ImportExportDialog.tsx:65` `exportMode` leaks across tabs

**Symptom**: User opens game tab, sets mode to "Song ngữ" (bilingual), then clicks the Sách (books) tab and exports EPUB. Export runs as bilingual even though the mode picker is hidden on the books tab.

**Root cause**: `exportMode` is a single component-level state (`useState` line 65). Switching tabs doesn't reset it. Books/Subs tabs don't show the mode picker, so the user has no way to know it's still "bilingual".

**Fix**: In `ImportExportDialog.tsx`, replace the direct `setActiveTab` calls with a handler that resets `exportMode` when switching to a tab that has no mode picker.

```ts
// Replace:
onClick={() => setActiveTab(g.id)}

// With:
onClick={() => {
  setActiveTab(g.id)
  if (g.id !== 'game' && g.id !== 'docs') setExportMode('translation_only')
}}
```

One-line change. Only resets when moving TO a no-picker tab; game↔docs preserves the user's choice.

---

## M-01 — `ImportExportDialog.tsx` ESC key does not close the dialog

**Symptom**: Pressing Escape does nothing. User must click the X button or the backdrop.

**Fix**: Add `useEffect` that registers/deregisters an `Escape` keydown listener when the dialog is open.

```ts
useEffect(() => {
  if (!open) return
  const handler = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
  window.addEventListener('keydown', handler)
  return () => window.removeEventListener('keydown', handler)
}, [open, onClose])
```

Place after the existing `useEffect` at line 69.

---

## M-02 — `App.tsx:1909` Multi-file button text hardcoded

**Symptom**: Button reads `"Translate selected (3)"` — not translatable.

**Fix**: Use `t()`:
```tsx
// Before:
>Translate selected ({selectedFileIds.length})<

// After:
>{t('translate.selected', 'Translate selected')} ({selectedFileIds.length})<
```

Add to all 5 locale files (`en.json`, `vi.json`, `ja.json`, `zh.json`, `ko.json`):
```json
"translate.selected": "Translate selected"   // en
"translate.selected": "Dịch đã chọn"        // vi
"translate.selected": "選択を翻訳"            // ja
"translate.selected": "翻译选中"              // zh
"translate.selected": "선택 번역"             // ko
```

---

## M-03 — `App.tsx:1401-1402` `file_results` stored as raw array, display uses wrong keys

**Symptom**: Multi-file progress block shows `"0✓"`, `"1…"` instead of file ID prefixes. The backend `multi.file_results` is a JSON array, but frontend state type is `Record<string, {status, progress}>` — `Object.entries(array)` returns numeric string keys.

**Fix**: In the poll effect (`App.tsx` ~line 1401), normalize the array to a Record keyed by `file_id`. Also capture `current_file_id` for M-04.

```ts
// Add a separate state for the current file being translated:
const [multiCurrentFileId, setMultiCurrentFileId] = useState<string | null>(null)

// In the poll useEffect, replace line 1401-1402:
if (multi && Array.isArray(multi.file_results)) {
  const rec: Record<string, { status: string; progress: number }> = {}
  for (const r of multi.file_results as Array<{file_id: string; status: string; chunks: number}>) {
    rec[r.file_id] = { status: r.status, progress: r.chunks ?? 0 }
  }
  setMultiFileResults(rec)
  setMultiCurrentFileId(multi.current_file_id ?? null)
}
```

---

## M-04 — `App.tsx:1922` Current file name not shown during multi-file progress

**Symptom**: Progress block only shows `"2/5 files"`. User doesn't know which file is being translated.

**Fix**: Display `multiCurrentFileId` (from M-03) alongside the count. Replace the text at lines 1922-1923:

```tsx
// Before:
<span className="text-[10px] text-muted">
  {Object.values(multiFileResults).filter(r => r.status === 'completed').length}/
  {Object.keys(multiFileResults).length} files
</span>

// After:
<span className="text-[10px] text-muted">
  {Object.values(multiFileResults).filter(r => r.status === 'completed').length}/
  {Object.keys(multiFileResults).length}
  {multiCurrentFileId && (
    <span className="text-muted/70"> · {multiCurrentFileId.slice(0, 12)}</span>
  )}
</span>
```

---

## M-05 — `App.tsx:1931` ●/○ status icons missing; uses `…` for in-progress

**Symptom**: File status shows `✓` (done), `✗` (failed), `…` (in-progress). Not-started files show `…` instead of `○`. In-progress file should show `●`.

**Fix**: Replace the status icon logic in the per-file map at line 1931:

```tsx
// Before:
{fid.slice(0, 5)}{res.status === 'completed' ? '✓' : res.status === 'failed' ? '✗' : '…'}

// After:
{fid.slice(0, 6)}{
  res.status === 'completed' ? '✓' :
  res.status === 'failed'    ? '✗' :
  fid === multiCurrentFileId ? '●' :
  '○'
}
```

`multiCurrentFileId` from M-03. `○` = queued/not-started, `●` = actively translating.

---

## M-06 — `translation.py:570` No WebSocket push for multi-file file transitions

**Symptom**: Multi-file progress on the frontend updates only every 3 seconds (poll interval). When a file completes and the next starts, the UI lags by up to 3s.

**Root cause**: `run_multi_queue` updates `_task_status` only; no WebSocket push. Single-file translation also uses polling (no WS push), so this is consistent behavior. WS in this codebase is used for bidirectional messages (project events), not server-push streaming.

**Fix** (lightweight — don't add a full WS broadcast layer):

Inside `run_multi_queue`, at the point where a file starts (before calling `_translate_one_file`) and when a file completes, emit a WS message if there are any active connections. Use `app.state.ws_connections` (set in `main.py:238`):

```python
# At top of translation.py, import app reference:
from main import app  # add only if circular-import-safe; otherwise use a shared module

# Or better: pass a broadcast callback into run_multi_queue as a closure
# (cleaner, no circular import):
async def _broadcast(msg: dict):
    connections = getattr(app.state, "ws_connections", set())
    dead = set()
    for ws in connections:
        try:
            await ws.send_text(json.dumps(msg))
        except Exception:
            dead.add(ws)
    connections -= dead

# In run_multi_queue, at file start:
await _broadcast({
    "type": "multi:file_start",
    "project_id": project_id,
    "task_id": task_id,
    "file_id": fid,
    "file_index": idx,
    "files_total": len(data.file_ids),
})

# At file complete/fail:
await _broadcast({
    "type": "multi:file_done",
    "project_id": project_id,
    "task_id": task_id,
    "file_id": fid,
    "status": file_result["status"],
    "file_index": idx,
    "files_total": len(data.file_ids),
})
```

**Frontend**: In `App.tsx`, add WS listeners for `"multi:file_start"` and `"multi:file_done"` inside the WS `useEffect`. On `multi:file_start`, update `multiCurrentFileId`. On `multi:file_done`, update `multiFileResults`. This reduces visible lag from 3s to near-zero.

**Note on circular import**: `_broadcast` should live in `api/router.py` or a shared `api/ws_utils.py` that both `main.py` and `translation.py` can import without cycles. If circular import is a problem, skip M-06 and keep the poll — functional behavior is unchanged.

---

## Acceptance

### Batch A (BUG-01, BUG-02, M-01)

```bash
cd frontend && npx tsc --noEmit    # must be clean
# Manual smoke:
# 1. Open export dialog, click any export format.
#    EXPECT: dialog stays open while exporting, closes after success.
# 2. Open dialog, set mode=bilingual in game tab, switch to books tab, export EPUB.
#    EXPECT: exportMode reset to translation_only (confirmed by "Chỉ bản dịch" button highlighted on re-open).
# 3. Open dialog, press ESC.
#    EXPECT: dialog closes.
```

### Batch B (M-02 through M-06)

```bash
cd frontend && npx tsc --noEmit    # must be clean
cd backend && python -m pytest tests/ -q    # 117+ pass
# Manual smoke (requires ≥2 source files):
# 4. Start multi-file translation.
#    EXPECT: "Dịch đã chọn (2)" button label (Vietnamese locale).
# 5. Watch multi-file progress bar.
#    EXPECT: current file name shown ("File 1/3 · abc123"), ● for active file, ○ for queued files.
# 6. File completes.
#    EXPECT: ✓ appears within <500ms (WS push) or ≤3s (poll fallback).
```

---

## Hard prohibitions

- **DO NOT** change backend data structures (e.g. `multi.file_results` stays an array — only normalize on the frontend).
- **DO NOT** add a WebSocket broadcast manager library — use the existing `app.state.ws_connections` set.
- **DO NOT** break single-file translation flow or any existing export paths.
- **DO NOT** add `// @ts-ignore` or `as any` beyond the existing cast removed by M-03.
- **DO NOT** add extra state variables beyond `multiCurrentFileId` for M-03/M-04.
