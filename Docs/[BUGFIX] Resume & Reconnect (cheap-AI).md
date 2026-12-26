# [BUGFIX] Resume & Reconnect — tạm dừng / khôi phục dịch (cheap-AI)

> **Mục đích:** Sửa các bug sau khi review code DeepSeek đã làm cho tính năng:
> 1. User stop giữa chừng → hiện 2 lựa chọn (Tiếp tục) / (Bắt đầu lại).
> 2. App tắt bất ngờ → vào lại cho phép tiếp tục / bắt đầu lại.
> 3. Backend tắt bất ngờ → kết nối lại tự tiếp tục công việc.
>
> Code mới: `ResumeDialog.tsx`, sửa `App.tsx`, `translation.py` (`/translate/status`), `websocket.ts`, `en.json`.
> Mỗi mục có `File:line`, `Problem`, `Fix` (chỉ dẫn cấp-code). Làm theo **độ ưu tiên** bên dưới.
>
> ✅ Nền tảng đã ĐÚNG — không cần đụng: resume ở `TranslationLoop.translate_chunks` đã skip chunk đã dịch qua `existing_translations` ([translation_loop.py:190](../backend/translation/translation_loop.py)); fallback đọc session disk trong `/translate/status` cũng đã có. **Chỉ sửa đúng những mục dưới đây, ĐỪNG viết lại cả file.**

---

## ⛔ NHẮC LẠI LUẬT TÍCH HỢP & KHÔNG XÓA CODE LÂN CẬN
- Sau khi sửa, mỗi `useState`/state mới phải có cả chỗ đọc lẫn chỗ set; mỗi hàm API client phải khớp route backend (path + method).
- **TUYỆT ĐỐI không xóa/đổi logic lân cận** ngoài phạm vi từng Fix. Đã có tiền lệ cheap-AI xóa code kế bên khi fix (vd `_events`/`_loaded` trong meter.py). Sau mỗi Fix, `git diff` file đó: chỉ được thấy đúng dòng mô tả, không hơn.

---

## 🔴 ƯU TIÊN 1 — sửa trước (user thấy ngay)

### B1 — Dịch xong khi "reconnect" bị báo nhầm là "paused" (CRITICAL)
- **File:** `backend/api/translation.py` — hàm `get_translation_status`, nhánh `if pipeline is not None:` (khoảng dòng 434–439).
- **Problem:** Khi pipeline còn trong RAM nhưng `is_running == False`, endpoint **luôn** trả `"paused"`. Nhưng pipeline KHÔNG bị xóa khỏi `_pipelines` sau khi dịch xong → một run hoàn tất vẫn để lại pipeline `is_running=False`. Frontend ở chế độ `__reconnect__` poll endpoint này, thấy `"paused"` → bật ResumeDialog dù **đã dịch xong**. (Phân biệt "tạm dừng" vs "đã xong" hiện không có.)
- **Fix:** Khi pipeline tồn tại nhưng không chạy, tra trạng thái session trên disk để phân biệt. Thay nguyên khối `if pipeline is not None:` bằng:

```python
    if pipeline is not None:
        if pipeline.is_running:
            return {"status": "running", "running": True, "session_id": pipeline._session_id or ""}
        # Không chạy: phân biệt "đã xong" với "đang tạm dừng" qua session trên disk.
        sid = pipeline._session_id or ""
        if sid:
            from orchestration.session_manager import SessionManager
            sm = SessionManager(Path(project["root_path"]))
            sess = sm.get_session(sid)
            if sess and sess.get("status") == "completed":
                return {"status": "idle", "running": False, "session_id": ""}
        return {"status": "paused", "running": False, "session_id": sid}
```

  - **Lưu ý:** nhánh này cần `project` — `pm`/`project` hiện đang được lấy SAU nhánh pipeline. Di chuyển 2 dòng `pm = await get_project_manager()` và `project = await pm.get_project(project_id)` lên **đầu hàm** (ngay sau docstring), rồi cả hai nhánh dùng chung. Nếu `project is None` thì trả `idle` như cũ. Giữ nguyên phần fallback "đọc session disk khi pipeline mất" ở dưới (cho trường hợp backend đã restart).

---

### B2 — i18n chỉ thêm vào `en.json` (CRITICAL cho UI tiếng Việt)
- **File:** `frontend/src/locales/en.json` (đã có 4 key), THIẾU ở `vi.json`, `ja.json`, `ko.json`, `zh.json`.
- **Problem:** App lấy tiếng Việt làm ngôn ngữ chính. 4 key `translation.resume.title/body/continueBtn/startOver` chỉ có trong `en.json` → UI VI hiện raw key `"translation.resume.title"`.
- **Fix:** Thêm đúng 4 key sau vào CUỐI object JSON của mỗi file (giữ nguyên mọi key cũ, thêm dấu phẩy vào dòng cuối hiện tại; **đảm bảo file kết thúc bằng newline** — `en.json` hiện đang thiếu newline cuối, thêm vào luôn). Dùng đúng bản dịch dưới đây, ĐỪNG tự chế:

`vi.json`:
```json
  "translation.resume.title": "Đã tạm dừng dịch",
  "translation.resume.body": "Bạn có một phiên dịch chưa hoàn tất. Tiếp tục từ chỗ đang dừng hay bắt đầu lại?",
  "translation.resume.continueBtn": "Tiếp tục",
  "translation.resume.startOver": "Bắt đầu lại"
```

`ja.json`:
```json
  "translation.resume.title": "翻訳が一時停止中",
  "translation.resume.body": "未完了の翻訳セッションがあります。続きから再開しますか、それとも最初からやり直しますか？",
  "translation.resume.continueBtn": "続ける",
  "translation.resume.startOver": "最初から"
```

`ko.json`:
```json
  "translation.resume.title": "번역 일시정지됨",
  "translation.resume.body": "완료되지 않은 번역 세션이 있습니다. 이어서 진행할까요, 아니면 처음부터 다시 시작할까요?",
  "translation.resume.continueBtn": "계속하기",
  "translation.resume.startOver": "처음부터"
```

`zh.json`:
```json
  "translation.resume.title": "翻译已暂停",
  "translation.resume.body": "您有一个未完成的翻译会话。要从上次中断处继续，还是重新开始？",
  "translation.resume.continueBtn": "继续",
  "translation.resume.startOver": "重新开始"
```

---

## 🟠 ƯU TIÊN 2 — sửa sau

### B3 — "Bắt đầu lại" không hủy session paused cũ → dialog bật lại mãi
- **File:** `frontend/src/App.tsx` (`onStartOver` tại ResumeDialog, ~dòng 2072 + `handleTranslate` ~1131); `backend/api/translation.py`; `backend/orchestration/session_manager.py`; `frontend/src/services/api.ts`.
- **Problem:** `onStartOver` gọi `handleTranslate()` → tạo session MỚI (translate_chunks không truyền `session_id`). Session paused CŨ vẫn nằm trên disk với `status="paused"`. Lần mount sau, `/translate/status` lặp `list_sessions()` trả lại session paused cũ → ResumeDialog **bật lại** dù user đã Start Over. Tích lũy nhiều session rác.
- **Fix (3 phần, làm đủ cả 3):**

  1. **`session_manager.py`** — thêm method (đặt ngay sau `complete_session`, mirror y hệt nó, chỉ đổi status):
```python
    def abandon_session(self, session_id: str):
        """Mark session as abandoned (won't be picked up for resume)."""
        session = self.get_session(session_id)
        if not session:
            return
        session["status"] = "abandoned"
        session["updated_at"] = datetime.now(timezone.utc).isoformat()
        self._save_checkpoint(session_id, session)
```

  2. **`translation.py`** — thêm endpoint (đặt ngay sau `resume_translation`):
```python
@router.post("/projects/{project_id}/translate/discard")
async def discard_translation(project_id: str, data: TranslationStartRequest):
    """Abandon any paused/in-progress session for a file (used by 'Start Over')."""
    from orchestration.project_manager import get_project_manager
    from orchestration.session_manager import SessionManager

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    # Drop any in-memory pipeline so a fresh session is created next start.
    _pipelines.pop(project_id, None)

    sm = SessionManager(Path(project["root_path"]))
    abandoned = 0
    for s in sm.list_sessions():
        if s.get("file_id") == data.file_id and s.get("status") in ("in_progress", "paused"):
            sm.abandon_session(s.get("id", ""))
            abandoned += 1
    return {"abandoned": abandoned}
```

  3. **`api.ts`** — thêm hàm client (khớp route trên):
```ts
export async function discardTranslation(projectId: string, fileId: string): Promise<{ abandoned: number }> {
  return apiFetch(`/projects/${projectId}/translate/discard`, {
    method: 'POST',
    body: JSON.stringify({ file_id: fileId }),
  })
}
```
  > ⚠️ Kiểm tra helper `apiFetch` và pattern body của các hàm khác trong `api.ts` (vd `pauseTranslation`, `resumeTranslation`) rồi viết **đúng cùng kiểu** (cách build URL/headers có thể khác). Import `discardTranslation` vào App.tsx.

  4. **`App.tsx`** — `onStartOver` của `<ResumeDialog>`: gọi discard TRƯỚC khi translate lại. Đổi:
```tsx
onStartOver={() => { setShowResumeDialog(false); handleTranslate() }}
```
  thành:
```tsx
onStartOver={async () => {
  setShowResumeDialog(false)
  if (activeFileId) { try { await discardTranslation(project.id, activeFileId) } catch { /* ignore */ } }
  handleTranslate()
}}
```

---

### B4 — WebSocket không auto-reconnect → "tự tiếp tục" sau backend-restart không chắc chạy
- **File:** `frontend/src/services/websocket.ts` (`connect`, `onclose` ~dòng 22).
- **Problem:** `onclose` chỉ `this.ws = null`, KHÔNG tự kết nối lại. Việc `__ws_open__` bắn lại (để TranslationView phát hiện reconnect) phụ thuộc hoàn toàn vào `backendStatus` toggle khiến effect ở App.tsx re-run `connect()`. Nếu ws đứt mà `backendStatus` chưa kịp đổi (vd backend restart nhanh), listener reconnect không chạy → mất khả năng tự tiếp tục (TODO #3) trừ khi user đổi tab.
- **Fix:** Thêm auto-reconnect có backoff vào `WebSocketService`. Trong `onclose`, nếu không phải do `disconnect()` chủ động thì hẹn `connect()` lại sau ~2s:
```ts
class WebSocketService {
  private ws: WebSocket | null = null
  private handlers = new Map<string, MessageHandler[]>()
  private url = 'ws://localhost:8000/ws'
  private shouldReconnect = false
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null

  connect(url: string = 'ws://localhost:8000/ws'): void {
    if (this.ws?.readyState === WebSocket.OPEN) return
    this.url = url
    this.shouldReconnect = true
    this.ws = new WebSocket(url)
    // ... giữ nguyên onmessage, onopen ...
    this.ws.onclose = () => {
      this.ws = null
      if (this.shouldReconnect && !this.reconnectTimer) {
        this.reconnectTimer = setTimeout(() => {
          this.reconnectTimer = null
          this.connect(this.url)
        }, 2000)
      }
    }
  }

  disconnect(): void {
    this.shouldReconnect = false
    if (this.reconnectTimer) { clearTimeout(this.reconnectTimer); this.reconnectTimer = null }
    this.ws?.close()
    this.ws = null
  }
}
```
  > Giữ nguyên `onmessage`, `onopen` (bắn `__ws_open__`), `on`, `off`, `send`. Khi reconnect thành công, `onopen` bắn `__ws_open__` → listener trong App.tsx tự kiểm tra `/translate/status`. KHÔNG đụng App.tsx cho mục này.

---

## 🟡 ƯU TIÊN 3 — nhỏ, polish

### B5 — Elapsed time không clear khi dịch HOÀN TẤT
- **File:** `frontend/src/App.tsx` — nhánh hoàn tất trong effect poll (`// Done — cleanup reconnect`, ~dòng 1251–1262).
- **Problem:** `localStorage.removeItem(timeKey)` chỉ chạy trong `handleTranslate` (Start Over). Khi một run hoàn tất bình thường, elapsed cũ còn trong localStorage → lần mở lại file đó hiện thời gian cũ.
- **Fix:** Trong nhánh `if (taskDone && ...)`, sau khi `setTranslatorStatus('idle')`, thêm `localStorage.removeItem(timeKey)` (và có thể `elapsedRef.current = 0`). Chỉ trong nhánh done, KHÔNG đụng nhánh paused (paused phải giữ elapsed để resume hiển thị đúng).

### B6 — Log "Translation paused" trùng (cosmetic)
- **File:** `frontend/src/App.tsx` — `handleStopTranslation` (~1120) và nhánh `taskPaused` trong poll (~1241) đều `setShowResumeDialog(true)` + `addActivityEntry(... 'Translation paused' ...)`.
- **Problem:** Khi user bấm Stop, cả hai chỗ chạy → 2 activity entry trùng. Không vỡ gì (state idempotent), chỉ dư log.
- **Fix (tùy chọn):** Trong nhánh `taskPaused` của poll, chỉ `addActivityEntry` nếu `!isPaused` (tránh log lại khi đã do Stop chủ động bật). Hoặc bỏ qua nếu thấy phiền — đây là cosmetic.

---

## ✅ Verify sau khi sửa (làm đủ)
1. `cd frontend && npx tsc --noEmit` → exit 0 (B2/B3/B4 không được làm vỡ type).
2. **B1:** dịch xong 1 file ngắn → KHÔNG hiện ResumeDialog; `GET /projects/{id}/translate/status` trả `status:"idle"` sau khi xong (dù pipeline còn trong RAM).
3. **B2:** đổi UI sang Tiếng Việt → bấm Stop giữa chừng → dialog hiện tiếng Việt (không thấy raw key `translation.resume.*`).
4. **B3:** Stop → chọn "Bắt đầu lại" → để chạy/đợi xong → đổi tab rồi quay lại → ResumeDialog **không** bật lại. Kiểm tra `sessions/` không tích lũy session `paused` mồ côi (cũ chuyển `abandoned`).
5. **B4:** đang dịch → tắt backend → bật lại backend → frontend tự reconnect (≤vài giây) → nếu backend đang/đã chạy lại thì poll/dialog hoạt động không cần đổi tab.
6. **B5:** dịch xong → mở lại file đó → đồng hồ elapsed về 0.

> **Sau mỗi mục:** `git diff <file>` xác nhận chỉ đổi đúng phạm vi mô tả. Không refactor, không đổi tên biến lân cận, không xóa comment cũ.
