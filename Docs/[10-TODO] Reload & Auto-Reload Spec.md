# Implementation Spec — Reload & Auto-Reload (cheap-AI)

> Nhánh `feat/reload` (từ `main`). Self-test, rồi người review. Bám tên file/field. Không commit `*.pyc`/`data/*.db*`.
> Cho phép user **reload memory từ disk** khi sửa file ngoài app, và **tự động detect** thay đổi file.

## 0. Nguyên tắc (BẮT BUỘC)

- **KHÔNG thêm dependency mới.** Polling dùng `asyncio` + `pathlib.Path.stat()` (đã có sẵn). Nếu muốn dùng `watchdog` → thảo luận trước, không tự ý thêm.
- **Per-project watcher.** Mỗi project có 1 watcher task riêng. Khi đóng project → dừng watcher. Khi mở project → khởi động watcher.
- **WebSocket push.** Watcher chỉ gửi event qua WebSocket (đã có sẵn `/ws`). Frontend tự quyết định reload hay không. Không tự động reload server-side.
- **Idempotent reload.** Nhấn reload nhiều lần không gây lỗi. Cache invalidate phải đúng mục.
- **File scope rõ ràng.** Chỉ watch các file user có thể sửa ngoài: `memory/*.md`, `memory/*.json`, `knowledge/rules.json`, `knowledge/cache/batch_jobs.json` (xem không sửa). KHÔNG watch `source/` (lớn) hay `sessions/` (internal).

## 1. Hiện trạng (đã verify)

- `backend/main.py` — WebSocket handler `handle_ws_message` có `match` các type: `project:list`, `file:list`, `translation:start`, `translation:status`, `translate:stop`, `session:list`, `session:load`, `export`, `memory:read`, `memory:write`, `memory:delete`, `ai:chat`, `ai:status`, `settings:update`, `settings:load`, `system:ping`, `system:echo`.
- `MemoryManager` (`director/memory_manager.py`) — có `_cache` + `_cache_dirty` flag + `refresh_cache()` để invalidate.
- `KnowledgeCompiler` (`knowledge/knowledge_compiler.py`) — build context từ memory files. Không có cache riêng (tái tạo mỗi chunk), nhưng `WikiManager`/`DictionaryManager`/`StyleManager` có thể cache.
- `VersionTracker` (`memory/version_tracker.py`) — track version dựa trên mtime của file.
- `frontend/src/services/websocket.ts` — WebSocket client, `messageHandlers` dict, `registerHandler(type, callback)`.
- `frontend/src/App.tsx` — đã kết nối WebSocket, có `addActivityEntry` để log event.
- `frontend/src/stores/app.ts` — Zustand store có `currentProject`, `projects`.
- Frontend **chưa có** nút reload hay auto-reload toggle.

## 2. Backend

### 2a. Watcher service (`memory/file_watcher.py` — mới)

```python
class FileWatcher:
    """Poll mtime của memory files, emit WebSocket event khi thay đổi."""
    def __init__(self, project_root: Path):
        self.root = project_root
        self._watch_paths = [
            project_root / "memory" / "glossary.md",
            project_root / "memory" / "characters.md",
            project_root / "memory" / "summaries.md",
            project_root / "memory" / "style.md",
            project_root / "memory" / "relationship.md",
            project_root / "memory" / "translation-memory.json",
            project_root / "knowledge" / "rules.json",
        ]
        self._mtimes: dict[str, float] = {}
        self._running = False
        self._task: asyncio.Task | None = None

    def _snapshot(self) -> dict[str, float]:
        snap = {}
        for p in self._watch_paths:
            if p.exists():
                try:
                    snap[str(p)] = p.stat().st_mtime
                except Exception:
                    pass
        return snap

    async def start(self, on_change: Callable[[list[str]], None]):
        """Start polling loop (3s interval)."""
        self._running = True
        self._mtimes = self._snapshot()
        while self._running:
            await asyncio.sleep(3)
            current = self._snapshot()
            changed = []
            for path, mtime in current.items():
                if self._mtimes.get(path) != mtime:
                    changed.append(path)
            if changed:
                self._mtimes = current
                on_change(changed)

    def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()
```

- **Pitfall:** `start` là async loop — cần `asyncio.create_task(self.start(...))` ở chỗ gọi. Không chạy blocking.
- **Pitfall:** `stop()` cancel task → task cần `try/except asyncio.CancelledError` hoặc check `self._running` trong loop.

### 2b. Watcher manager (`memory/watcher_manager.py` — mới, hoặc gộp vào main.py)

```python
class WatcherManager:
    """Singleton quản lý watcher per-project."""
    def __init__(self):
        self._watchers: dict[str, FileWatcher] = {}
        self._handlers: dict[str, Callable] = {}

    def start(self, project_id: str, project_root: Path, ws_callback: Callable):
        if project_id in self._watchers:
            return
        w = FileWatcher(project_root)
        self._watchers[project_id] = w
        w._task = asyncio.create_task(w.start(ws_callback))

    def stop(self, project_id: str):
        w = self._watchers.pop(project_id, None)
        if w:
            w.stop()
```

- Khởi tạo ở `main.py` lifespan (startup) → `watcher_manager = WatcherManager()`.

### 2c. WebSocket message — thêm 2 type

**Server → Client (push):**
```json
{"type": "memory:changed", "payload": {"project_id": "p123", "files": ["memory/glossary.md", "memory/characters.md"]}}
```

**Client → Server (control):**
```json
{"type": "watch:enable", "payload": {"project_id": "p123"}}
{"type": "watch:disable", "payload": {"project_id": "p123"}}
{"type": "memory:reload", "payload": {"project_id": "p123"}}
```

- `memory:changed` → server gửi khi watcher detect change.
- `watch:enable` / `watch:disable` → frontend toggle auto-reload (bật/tắt watcher cho project).
- `memory:reload` → frontend bấm nút reload — server invalidate cache + gửi `memory:reloaded` về.

### 2d. WebSocket handler — mở rộng (`main.py`)

```python
match msg_type:
    case "watch:enable":
        pid = payload["project_id"]
        project = await pm.get_project(pid)
        if not project:
            return {"type": "error", "payload": {"message": "Project not found"}}
        def on_change(changed_files):
            asyncio.create_task(_send_ws(ws, {
                "type": "memory:changed",
                "payload": {"project_id": pid, "files": changed_files}
            }))
        watcher_manager.start(pid, Path(project["root_path"]), on_change)
        return {"type": "watch:enabled", "payload": {"project_id": pid}}

    case "watch:disable":
        watcher_manager.stop(payload["project_id"])
        return {"type": "watch:disabled", "payload": {"project_id": payload["project_id"]}}

    case "memory:reload":
        pid = payload["project_id"]
        project = await pm.get_project(pid)
        if not project:
            return {"type": "error", "payload": {"message": "Project not found"}}
        root = Path(project["root_path"])
        # Invalidate all caches
        mm = MemoryManager(root)
        mm.refresh_cache()
        # Also invalidate VersionTracker (force re-read)
        vt = VersionTracker(root)
        vt._versions = None
        # Also invalidate any knowledge compiler caches
        # (if WikiManager etc cache data, refresh them too)
        return {"type": "memory:reloaded", "payload": {"project_id": pid}}
```

- **Pitfall:** `_send_ws` cần xử lý WebSocket disconnect (bỏ qua nếu ws đã đóng). Không throw.
- **Pitfall:** `asyncio.create_task` trong `on_change` — cần đảm bảo không leak task nếu watcher dừng. `on_change` ngắn gọn, không await lâu.

### 2e. REST fallback (`api/project.py` — tùy chọn)

Nếu WebSocket không sẵn (frontend chưa connect):
- `POST /projects/{id}/reload` → same logic as `memory:reload` WebSocket
- `GET /projects/{id}/watch-status` → trả `{"enabled": true/false}`

REST endpoint giúp frontend có thể reload ngay cả khi WebSocket chưa sẵn.

## 3. Frontend

### 3a. `services/websocket.ts` — thêm helpers

```typescript
export async function enableWatch(projectId: string) {
  wsClient.send({ type: 'watch:enable', payload: { project_id: projectId } })
}
export async function disableWatch(projectId: string) {
  wsClient.send({ type: 'watch:disable', payload: { project_id: projectId } })
}
export async function reloadMemory(projectId: string) {
  wsClient.send({ type: 'memory:reload', payload: { project_id: projectId } })
}
```

### 3b. `services/api.ts` — REST fallback

```typescript
export async function reloadProject(projectId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/reload`, { method: 'POST' })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
}
```

### 3c. `stores/app.ts` — thêm auto-reload state

```typescript
interface AppState {
  // ...existing
  autoReloadEnabled: boolean
  setAutoReload: (enabled: boolean) => void
}
```

Persist `autoReloadEnabled` trong `localStorage`.

### 3d. `App.tsx` — WebSocket listener + nút reload

**WebSocket listener:**
```typescript
useEffect(() => {
  registerHandler('memory:changed', (msg) => {
    const { project_id, files } = msg.payload
    if (project_id !== currentProject?.id) return
    
    if (autoReloadEnabled) {
      // Trigger reload + refresh UI
      reloadMemory(project_id)
      toast.info('Memory updated', `${files.length} file(s) changed — auto reloaded`)
      addActivityEntry({ type: 'system', message: 'Auto-reload memory', detail: files.map(f => f.split('/').pop()).join(', ') })
    } else {
      toast.warning('Memory changed', `${files.length} file(s) modified — click reload to refresh`)
      addActivityEntry({ type: 'system', message: 'Memory changed (pending reload)', detail: files.map(f => f.split('/').pop()).join(', ') })
    }
  })

  registerHandler('memory:reloaded', (msg) => {
    const { project_id } = msg.payload
    if (project_id === currentProject?.id) {
      toast.success('Memory reloaded', 'All memory files refreshed from disk')
    }
  })

  return () => {
    // cleanup handlers
  }
}, [currentProject?.id, autoReloadEnabled])
```

**Nút Reload:** Thêm vào header / ProjectDashboard / KnowledgePanel.
```typescript
const handleReload = useCallback(async () => {
  try {
    await reloadMemory(project.id)
    toast.info('Reloading memory...', '')
  } catch (e: any) {
    toast.error('Reload failed', e.message)
  }
}, [project.id])
```

**Toggle Auto-Reload:** Thêm vào Settings dialog hoặc ProjectDashboard.
```typescript
<label className="flex items-center gap-2 text-sm text-muted cursor-pointer">
  <input
    type="checkbox"
    checked={autoReloadEnabled}
    onChange={(e) => {
      setAutoReloadEnabled(e.target.checked)
      if (e.target.checked) {
        enableWatch(project.id)
      } else {
        disableWatch(project.id)
      }
    }}
  />
  Auto-reload memory when files change
</label>
```

### 3e. UI Placement (đề xuất)

- **ProjectDashboard header:** Nút **🔄 Reload** cạnh nút **📂 Open Folder** (đã có từ trước).
- **Settings dialog:** Toggle **Auto-reload memory** trong tab "General".
- **KnowledgePanel:** Badge "Modified externally" khi có file pending reload.

### 3f. `ProjectDashboard.tsx` — nút reload

```typescript
<button
  onClick={handleReload}
  className="p-1.5 rounded-lg bg-surface-alt hover:bg-line border border-line text-muted hover:text-ink transition-colors"
  title="Reload all memory files from disk"
>
  <Icons.RefreshCw size={14} />
</button>
```

## 4. Self-test

- `FileWatcher._snapshot()` trả đúng mtime của file tồn tại, bỏ qua file không tồn tại.
- `FileWatcher` start → sửa `memory/glossary.md` bên ngoài → 3s sau detect → gọi `on_change` với đúng path.
- `FileWatcher.stop()` → loop dừng, không leak task.
- WebSocket `memory:reload` → `MemoryManager.refresh_cache()` được gọi → lần read sau đọc từ disk.
- REST `POST /reload` → same effect, không cần WebSocket.
- Frontend: bật toggle → `watch:enable` gửi → sửa file → `memory:changed` nhận → `memory:reload` auto gửi → `memory:reloaded` nhận → toast hiện.
- Frontend: tắt toggle → `watch:disable` gửi → sửa file → `memory:changed` nhận → chỉ toast "pending reload", không auto reload.
- `tsc --noEmit` = 0.

## 5. Acceptance

- [ ] User bấm nút **Reload** trong app → memory file được đọc lại từ disk → context builder dùng data mới.
- [ ] User bật **Auto-reload** → sửa `memory/glossary.md` bên ngoài → 3s sau app tự động reload → toast hiện.
- [ ] User tắt **Auto-reload** → sửa file ngoài → app toast "pending reload" nhưng không tự reload → user bấm nút Reload mới cập nhật.
- [ ] WebSocket disconnect → watcher task không crash, reconnect sau không bị duplicate watcher.
- [ ] Chuyển project → watcher cũ dừng, watcher mới khởi động (nếu auto-reload bật).

## 6. Pitfalls

- ⚠️ **Polling mỗi 3s** — không gây CPU load đáng kể (chỉ `stat()` vài file). Không cần `watchdog`.
- ⚠️ **WebSocket disconnect** → watcher vẫn chạy trên server nhưng không có client nhận. Khi client reconnect, cần re-enable watch nếu auto-reload bật.
- ⚠️ **Multiple clients** → cùng 1 project, 2 tab browser → watcher gửi cả 2 tab. Không vấn đề (cả 2 đều reload).
- ⚠️ **File đang ghi** → `stat()` detect change khi file bắt đầu ghi (mtime thay đổi lần 1) và khi đóng file (mtime thay đổi lần 2). Nhận 2 event là OK. Không cần debounce.
- ⚠️ **Cache invalidate scope** — `MemoryManager.refresh_cache()` chỉ invalidate memory manager cache. `KnowledgeCompiler` không cache (tái tạo mỗi chunk), nhưng `WikiManager`/`DictionaryManager` có thể. Nếu chúng cache → cần thêm `refresh()` method vào gọi từ reload handler.
- ⚠️ **VersionTracker** — `VersionTracker._versions = None` force re-read. Nếu `VersionTracker` không có `_versions` field → cần sửa class để hỗ trợ invalidate.
- ⚠️ **App shutdown** — watcher task cần dừng khi server shutdown. `WatcherManager.stop_all()` gọi trong lifespan `shutdown`.
