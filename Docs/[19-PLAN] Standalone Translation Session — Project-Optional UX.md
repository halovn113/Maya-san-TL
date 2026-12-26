# [19-PLAN] Standalone Translation Session — Project-Optional UX

**Status**: Ready for implementation
**Scope**: Decouple translation from the project system. Users can translate (all 3 modes) without creating a project. Results are saved to an ephemeral session; on app exit, offer to save as a project. When a project is open, all 3 modes save directly to the project as usual.
**Target executor**: Main (Claude Sonnet).
**Phasing**: 3 batches. A: Ephemeral session backend. B: App entry-point UX (home screen without project). C: Save-as-project flow + session cleanup.
**Test gate**: `npx tsc --noEmit` clean + `python -m pytest tests/ -q` (117+) after each batch.
**Foundation for**: [16-PLAN] Instant Translate, [18-PLAN] Fast Translate (both depend on standalone mode working).

---

## 0. Why (problem statement)

| Current friction | This plan's fix |
|---|---|
| Must create a project before translating anything | Translate immediately on launch |
| Quick translations lost if user doesn't save | Ephemeral session preserves work within the session |
| Project-first UX discourages casual use | Home screen offers translate-first entry points |
| All 3 modes only exist as project features | All 3 modes work standalone |

---

## 1. Concept: Ephemeral Session

An ephemeral session is a lightweight project-like container that lives in a temp directory. It has the same structure as a project but:
- No user-visible name (auto-named: "Session YYYY-MM-DD HH:mm")
- Lives in `backend/data/temp_sessions/<session_id>/`
- Deleted on app exit (after offering save)
- Deleted when user opens a real project (after offering save)
- At most 1 ephemeral session exists at a time

```
backend/data/temp_sessions/<session_id>/
  source/          ← imported files + chunk JSON
  translated/      ← translation results
  config.json      ← {session_id, created_at, source_lang, target_lang, mode}
```

An ephemeral session is **not** listed in the projects sidebar. It has its own UI indicator: a banner at the top of the workspace.

---

## 2. Batch A — Ephemeral session backend

### 2.1 `orchestration/session_store.py` (new file)

```python
"""
Manages the single ephemeral (no-project) translation session.
"""
import json
import shutil
import uuid
from datetime import datetime
from pathlib import Path

_TEMP_DIR = Path(__file__).parent.parent / "data" / "temp_sessions"
_ACTIVE_FILE = _TEMP_DIR / "active_session.json"  # points to current session id


def get_or_create() -> dict:
    """Return the active ephemeral session, creating one if none exists."""
    _TEMP_DIR.mkdir(parents=True, exist_ok=True)
    if _ACTIVE_FILE.exists():
        try:
            meta = json.loads(_ACTIVE_FILE.read_text())
            session_dir = _TEMP_DIR / meta["session_id"]
            if session_dir.exists():
                return meta
        except Exception:
            pass
    return _create_new()


def _create_new() -> dict:
    session_id = str(uuid.uuid4())[:8]
    session_dir = _TEMP_DIR / session_id
    (session_dir / "source").mkdir(parents=True)
    (session_dir / "translated").mkdir(parents=True)
    meta = {
        "session_id": session_id,
        "created_at": datetime.utcnow().isoformat(),
        "source_lang": "auto",
        "target_lang": "vi",
        "mode": "ai",  # "ai" | "fast" | "instant"
    }
    (session_dir / "config.json").write_text(json.dumps(meta, indent=2))
    _ACTIVE_FILE.write_text(json.dumps(meta, indent=2))
    return meta


def get_session_path(session_id: str) -> Path:
    return _TEMP_DIR / session_id


def delete_session(session_id: str):
    path = _TEMP_DIR / session_id
    if path.exists():
        shutil.rmtree(path)
    if _ACTIVE_FILE.exists():
        try:
            meta = json.loads(_ACTIVE_FILE.read_text())
            if meta.get("session_id") == session_id:
                _ACTIVE_FILE.unlink()
        except Exception:
            pass


def clear_all_sessions():
    """Called on app exit after user declines save."""
    if _TEMP_DIR.exists():
        shutil.rmtree(_TEMP_DIR)
    _TEMP_DIR.mkdir(parents=True, exist_ok=True)
```

### 2.2 New API endpoints

```python
# GET /api/session — get or create ephemeral session
@router.get("/api/session")
async def get_session():
    from orchestration.session_store import get_or_create
    return get_or_create()

# DELETE /api/session/{session_id} — discard session
@router.delete("/api/session/{session_id}")
async def delete_session(session_id: str):
    from orchestration.session_store import delete_session
    delete_session(session_id)
    return {"status": "deleted"}

# POST /api/session/{session_id}/save-as-project — convert to real project
@router.post("/api/session/{session_id}/save-as-project")
async def save_session_as_project(session_id: str, body: dict):
    """
    body: {name: str, description?: str}
    Creates a new project, copies session files into it, deletes session.
    """
    from orchestration.session_store import get_session_path, delete_session
    from orchestration.project_manager import create_project
    import shutil

    session_path = get_session_path(session_id)
    if not session_path.exists():
        raise HTTPException(404, "Session not found")

    project = await create_project(
        name=body["name"],
        description=body.get("description", ""),
        source_lang=body.get("source_lang", "auto"),
        target_lang=body.get("target_lang", "vi"),
    )
    project_path = Path(project["path"])

    # Copy session files into project
    for subdir in ["source", "translated"]:
        src = session_path / subdir
        dst = project_path / subdir
        if src.exists():
            for f in src.iterdir():
                shutil.copy2(f, dst / f.name)

    delete_session(session_id)
    return {"status": "saved", "project_id": project["id"]}
```

### 2.3 App exit hook in `main.py`

On FastAPI shutdown, session files are NOT auto-deleted — the frontend handles the "save?" dialog and calls DELETE or save-as-project first. Backend just exposes the data.

```python
@app.on_event("shutdown")
async def on_shutdown():
    # Sessions are cleaned by frontend before shutdown
    # This is a safety cleanup for crashed sessions older than 7 days
    from orchestration.session_store import _TEMP_DIR
    import time
    if _TEMP_DIR.exists():
        for session_dir in _TEMP_DIR.iterdir():
            if session_dir.is_dir():
                age = time.time() - session_dir.stat().st_mtime
                if age > 7 * 86400:
                    shutil.rmtree(session_dir)
```

### 2.4 Acceptance — Batch A

```bash
python -m pytest tests/ -q    # 117+ pass
GET /api/session              → {session_id: "abc12345", created_at: ..., mode: "ai"}
GET /api/session              → same session_id (idempotent)
DELETE /api/session/abc12345  → {status: "deleted"}
GET /api/session              → new session_id created
```

---

## 3. Batch B — Home screen UX (translate without project)

### 3.1 Current home screen

Currently: app opens to a "no project" state that shows a "Create Project" / "Open Project" prompt. Translation is blocked until a project is open.

### 3.2 New home screen

```
┌─────────────────────────────────────────────────────┐
│  Maya-chan                           [New Project]   │
│                                                      │
│  ┌──────────────────────────────────────────────┐   │
│  │  🔤 Instant  ⚡ Fast  ●AI  (mode selector)  │   │
│  │                                              │   │
│  │  [EN ▾] → [VI ▾]                            │   │
│  │                                              │   │
│  │  ┌────────────────────────────────────────┐ │   │
│  │  │ Paste text to translate...             │ │   │
│  │  └────────────────────────────────────────┘ │   │
│  │  [+ Import file] (TODO)   [Translate →]      │   │
│  └──────────────────────────────────────────────┘   │
│                                                      │
│  Recent projects:                                    │
│  ├ My Novel (AI · VI) — yesterday                   │
│  └ Game Strings (Fast · VI) — 3 days ago            │
└─────────────────────────────────────────────────────┘
```

Mode selector is compact: 3 tabs. Selecting Fast/Instant shows the warning inline below the selector.

When user translates without a project → backend uses ephemeral session automatically. A subtle banner appears at the top of the workspace:

```
📋 Working in temporary session — [Save as project] or translations will be lost on exit
```

### 3.3 Session banner component

```tsx
// SessionBanner.tsx — shown when no project is open
{!project && session && (
  <div className="flex items-center gap-2 px-4 py-1.5 bg-amber-900/20 border-b border-amber-800/40 text-xs text-amber-400">
    <Icons.AlertTriangle size={12} />
    <span>{t('session.tempBanner', 'Đang làm việc trong phiên tạm thời')}</span>
    <button onClick={() => setShowSaveAsProject(true)}
      className="ml-auto underline hover:text-amber-300">
      {t('session.saveAsProject', 'Lưu thành project')}
    </button>
  </div>
)}
```

### 3.4 Acceptance — Batch B

```bash
npx tsc --noEmit    # clean
# Manual smoke:
# 1. Launch app (no project) → home screen with translate panel
# 2. Paste text → translate → result appears
# 3. Session banner visible at top
# 4. Click "Lưu thành project" → name input → project created → banner disappears
```

---

## 4. Batch C — Save-as-project flow + exit cleanup

### 4.1 Save-as-project dialog

Triggered by: session banner button, or when user tries to open/create a new project while session has content.

```
┌────────────────────────────────────┐
│  Lưu phiên dịch thành project?     │
│                                    │
│  Tên project: [_________________]  │
│                                    │
│  [Lưu lại]   [Bỏ qua & tiếp tục]  │
└────────────────────────────────────┘
```

On "Lưu lại" → `POST /api/session/{id}/save-as-project` → navigate to new project.
On "Bỏ qua" → `DELETE /api/session/{id}` → proceed.

### 4.2 App exit flow (Electron)

In `src/adapters/desktop.ts`, hook into the Electron `before-quit` event:

```ts
window.addEventListener('beforeunload', async (e) => {
  const session = appStore.getState().session
  if (!session || !session.has_content) return  // nothing to save

  e.preventDefault()
  e.returnValue = ''

  const save = await showSaveSessionDialog()  // opens the dialog
  if (save) {
    await api.saveSessionAsProject(session.session_id, { name: save.name })
  } else {
    await api.deleteSession(session.session_id)
  }
  window.close()
})
```

`session.has_content` = true if any translated chunks exist in the session.

### 4.3 Opening a project while session has content

When user opens a project from the sidebar while an ephemeral session has content:

```
┌──────────────────────────────────────────────┐
│  Bạn có nội dung chưa lưu trong phiên tạm.  │
│                                              │
│  [Lưu thành project]   [Xóa & mở project]  │
└──────────────────────────────────────────────┘
```

### 4.4 i18n keys

```json
"session.tempBanner": "Đang làm việc trong phiên tạm thời — translations sẽ mất khi tắt app"
"session.saveAsProject": "Lưu thành project"
"session.saveDialog.title": "Lưu phiên dịch thành project?"
"session.saveDialog.name": "Tên project"
"session.saveDialog.save": "Lưu lại"
"session.saveDialog.discard": "Bỏ qua & tiếp tục"
"session.openProjectWarning": "Bạn có nội dung chưa lưu trong phiên tạm."
"session.openProjectDiscard": "Xóa & mở project"
```

### 4.5 Acceptance — Batch C

```bash
npx tsc --noEmit    # clean
python -m pytest tests/ -q    # 117+ pass
# Manual smoke:
# 1. Translate something in ephemeral session
# 2. Try to open a project → "unsaved content" warning
# 3. Click "Lưu thành project" → name it → project opens with session content
# 4. Translate in ephemeral session → exit app → save dialog appears
# 5. Click "Bỏ qua" → app closes → temp_sessions dir is empty
```

---

## 5. End-state file tree

```
New:
  backend/orchestration/session_store.py
  frontend/src/components/SessionBanner.tsx
  frontend/src/components/SaveSessionDialog.tsx

Modified:
  backend/api/router.py              (GET/DELETE /api/session, POST /api/session/save-as-project)
  backend/main.py                    (shutdown cleanup hook)
  frontend/src/App.tsx               (home screen, session state, exit handler)
  frontend/src/stores/app.ts         (session state: {session_id, has_content})
  frontend/src/services/api.ts       (session API calls)
  frontend/src/adapters/desktop.ts   (before-quit hook)
  5 locale files
```

---

## 6. Hard prohibitions

- **DO NOT** auto-save ephemeral session to a project silently — always ask.
- **DO NOT** list ephemeral sessions in the projects sidebar.
- **DO NOT** keep more than 1 ephemeral session at a time.
- **DO NOT** block app launch waiting for session creation — create lazily on first translate.
- **DO NOT** delete session files before user confirms "Bỏ qua".
- **DO NOT** use the full Director pipeline for ephemeral sessions unless mode = "ai" and user explicitly chose it.
- **DO NOT** wire up the "Import file" button in `StandaloneHomeScreen` — render it as a disabled/TODO button. File import for Instant and Fast modes is implemented in [16-PLAN] and [18-PLAN] respectively. Attempting to implement it here creates scope creep and dependency on parsers not yet integrated into standalone mode.

---

## 7. Out of scope

- Multiple simultaneous ephemeral sessions.
- Sync ephemeral session to cloud.
- Session history / recovery after crash (beyond the 7-day safety cleanup).
- Merging ephemeral session into an existing project (only create-new is supported).
