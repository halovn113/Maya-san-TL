# [PLAN] Multi-File Translation — Queue Runner

**Status**: Ready for phased implementation
**Scope**: Allow translating many imported source files in one operation instead of one at a time, without changing the per-file translation model. UI: file-list multi-select + "Dịch các file đã chọn" / "Dịch tất cả".
**Target executor**: DeepSeek. Reviewer: Main.
**Phasing**: 2 batches. A: backend queue endpoint + tests. B: frontend multi-select + progress UI.

---

## 0. Why a queue runner (not concatenate)

The entire v0.2 model is **per-file**: `TranslationLoop.translate_chunks(chunks, file_id=...)`, `SessionManager.create_session(file_id, ...)`, `cache_dir = knowledge/cache/translation/{file_id}`, `translated/{file_id}_translated.json`, `humanize_file(file_id)`, `export(file_id)`. Concatenating chunks of many files into one session would break file identity, export, resume, and per-file cache invalidation (a dict update invalidates per-file cache via `term` match — losing file boundaries breaks this).

**Decision**: multi-file translation = a queue runner that calls the existing per-file pipeline **sequentially** per file_id. Per-file safety preserved.

**Why sequential, not parallel files** (forced, not optional):
- The Translator AI's static prompt (genre/style/rules) is auto-cached by DeepSeek — same across files of one project, so token cost is NOT duplicated by running sequentially.
- `DirectorDelta.update()` is fire-and-forget and writes the **shared** project dictionary/wiki. Two files translated in parallel would race the version tracker and corrupt knowledge — `WikiManager.add_entry` and `DictionaryManager.add_term` are not concurrent-safe under two delta tasks hitting at once.
- `SessionManager.save_checkpoint()` writes per-file session JSON; parallel writes to different files are safe in principle, but the shared delta write makes the whole pipeline non-safe under file-level parallelism in v0.2.
- Sequential also bounds peak memory (only one file's chunks + provider batch in flight at a time).

So: **one file at a time**. The win is UX (one click, walks the whole bookshelf) and battery/attention (no need to babysit each file).

---

## 1. Cross-cutting conventions

### 1.1 Backend endpoint — new, additive

A new endpoint `POST /api/projects/{project_id}/translate/start-multi` that accepts a list of `file_ids` (instead of a single `file_id`). It does NOT replace `start_translation` — that stays for single-file. The multi endpoint:

- Validates every `file_id` has chunks (`load_chunks` — FileNotFoundError → 400 with the offending id in the detail).
- Rejects empty `file_ids` (400 "No files selected").
- Rejects any id that's already in an `in_progress` session for this project (409 with the conflicting id + session id) — so a user can't double-start a file already being translated.
- Creates ONE task in the existing `_task_status` registry (single `task_id`), status `running`.
- Iterates `file_ids` sequentially. For each file, the SAME work as `start_translation` does today: load chunks → create_or_resume session → `pipeline.translate_chunks(chunks, file_id=that, content_type=that)` → consistency → humanize (if enabled). The `_task_status` entry stores per-file sub-progress: `current_file_index`, `current_file_id`, `files_total`, plus a per-file log list `file_results: [{file_id, status: "ok"|"failed"|"paused", chunks, error?}]`.
- On any per-file failure: log the failure, CONTINUE to the next file (do NOT abort the queue — the user explicitly asked for many; one bad file shouldn't kill the rest). Mark the file_result `status="failed"`, record `error`.
- On user pause (existing `pause_translation`): the queue stops after the current file completes its current checkpoint (not mid-chunk — the inner loop already checkpoints per chunk). The task status goes `paused`, `file_results` reflects progress so far. The multi endpoint supports `resume` similarly.
- On queue completion: `_task_status[task_id]["status"] = "completed"`; the response summarizes per-file chunk counts.

### 1.2 Request / response models (`backend/api/models.py`)

```python
class MultiFileTranslationStartRequest(BaseModel):
    project_id: str
    file_ids: list[str]                     # ≥1
    target_lang: str = "vi"
    enable_delta: bool = True
    enable_humanize: bool = True
    rule_id: str | None = None
    chapter_indices: list[int] | None = None   # applied to EVERY file in the queue
```
All existing fields reuse their current names/defaults from `TranslationStartRequest`. Do NOT change `TranslationStartRequest` — keep single-file path untouched.

Response (synchronous part):
```python
class MultiFileTranslationStartResponse(BaseModel):
    task_id: str
    files_total: int
    file_ids: list[str]
```
The task's full progress continues to flow via the existing `GET /api/projects/{project_id}/translate/status` endpoint — extend its payload (see §1.3) — and via WebSocket progress events (see §1.4).

### 1.3 Status payload extension (`api/translation.py::get_translation_status`)

Existing shape (single-file) returns `{"status", "running", "session_id", "progress"}`. Add optional fields ONLY present when a multi-file task is running:

```python
{
  "status": "running" | "paused" | "idle",
  "running": bool,
  "session_id": str,            # current file's session
  "progress": int,              # current file's chunk progress
  "multi": {                     # ONLY when the active task is a multi-file task
    "files_total": int,
    "current_file_index": int,   # 0-based
    "current_file_id": str,
    "file_results": [
      {"file_id": str, "status": "ok"|"failed"|"paused"|"skipped", "chunks": int, "error": str|None}
    ]
  }
}
```
The `multi` key is **absent** for single-file tasks — frontend detects multi-file mode by its presence. Backward compatible.

### 1.4 WebSocket progress events

The translation loop already emits progress via `on_progress(completed, total, "translated")`. Inside the multi-file task, wrap `on_progress` so each event carries the file index:

```python
{
  "type": "translate:progress",
  "project_id": ...,
  "file_index": int,           # which file in the queue
  "files_total": int,
  "file_id": str,
  "completed": int,
  "total": int,
  "phase": "translating"|"consistency"|"humanize"
}
```
The frontend ignores unknown fields; existing single-file listeners continue to work because `file_index`/`files_total` default to 0/1 when absent on the wire. Do NOT break the existing event shape.

### 1.5 Resume / discard (`/translate/resume-multi`, `/translate/discard-multi`)

- `POST /projects/{project_id}/translate/resume-multi` body `{"task_id": str}` — resumes the queue from the first non-completed file. Files already `ok` are skipped. Re-uses the same task_id.
- `POST /projects/{project_id}/translate/discard-multi` body `{"task_id": str}` — pauses + abandons every session in the queue's `file_results` that isn't `ok`/`failed`. The task status → `discarded`.
- Do NOT touch the single-file `resume` / `discard` endpoints.

### 1.6 Validation: refuse to start a multi-file queue when ANY file is mid-translation

A single-file `start_translation` and a multi-file queue can't both drive the same project — they share `_pipelines` keyed by project_id and would race. Before starting a multi queue:
- If `get_translation_status(project_id).running` is true → 409 "A translation is already running for this project".
- The single-file endpoint should gain the same guard (consistent UX) — but only the CHECK is in scope; don't refactor the single-file path otherwise.

---

## 2. Batch A — backend queue runner + tests

### 2.1 New endpoint (`backend/api/translation.py`)

Add `start_multi_translation`, `resume_multi_translation`, `discard_multi_translation` per §1.1/§1.5. Add the multi-key to `get_translation_status` per §1.3. Reuse `_load_ai_config`, `_get_or_create_pipeline`, `_knowledge_is_empty`, `_sync_knowledge_to_memory` — do not duplicate them. The queue loop is a single `async def _run_multi_queue(task_id, project, file_ids, ...)` scheduled via `asyncio.create_task` exactly like the existing single-file task.

Per-file body inside the loop is a thin wrapper: a `try/except` that calls the same sequence `start_translation` does (lines ~340–430 of `api/translation.py` today: load chunks → create/resume session → translate → consistency → humanize). If you find yourself copy-pasting that block, extract a private `async def _translate_one_file(project, file_id, target_lang, enable_delta, enable_humanize, rule_id, chapter_indices) -> dict` used by BOTH the single-file starter and the multi runner. **The single-file starter MUST remain behavior-identical** after extraction — diff its output vs today's if needed.

### 2.2 Models (`backend/api/models.py`)

Add `MultiFileTranslationStartRequest`, `MultiFileTranslationStartResponse`, `MultiFileResumeRequest` (just `task_id`), `MultiFileDiscardRequest` (just `task_id`). Per §1.2. No changes to existing models.

### 2.3 Tests (`backend/tests/test_multi_file_translate.py`)

Use `FakeAiProvider` (already in `tests/fake_provider.py`). Build a tmp project, import 3 small TXT files via `ImportService.import_file`, then call the new starter via the in-process router (or call `_run_multi_queue` directly if wiring the FastAPI app is too heavy — the existing test suite never starts the app, see Batch 1-4 conventions; calling the helper is fine).

Assertions:
- Queue runs all 3 files sequentially; `file_results` has 3 entries all `status="ok"`.
- Each `translated/{file_id}_translated.json` exists with the right item count.
- Mid-queue failure: provider raises on file 2 → `file_results[1].status="failed"`, `error` set; files 1 and 3 still `ok`.
- Pause: after file 1 completes, set a flag that the loop checks between files → task `paused` after file 1; `resume` continues from file 2.
- `get_translation_status` payload has `multi.files_total == 3` and `multi.current_file_index` monotonic while running.
- Reject empty `file_ids` (400); reject a bogus `file_id` (400 with the id); reject when a file already has an `in_progress` session (409).
- All offline, < 4s, using `FakeAiProvider`; no LLM.

### 2.4 Acceptance

```
cd backend
python -c "import ast; [ast.parse(open(f,encoding='utf-8').read()) for f in ['api/translation.py','api/models.py']]; print('syntax OK')"
python -m pytest tests/ -q
```
Previous tests + new multi-file tests pass, < 4s, offline. Single-file path unchanged (re-run an existing single-file test if one covers `start_translation`).

---

## 3. Batch B — frontend multi-select UI

### 3.1 Store (`frontend/src/stores/app.ts`)

Add next to `activeFileId`:

```ts
selectedFileIds: string[]                   // multi-select for queue
setSelectedFileIds: (ids: string[]) => void
multiTranslateTaskId: string | null
setMultiTranslateTaskId: (id: string | null) => void
```
`selectedFileIds` defaults to all source files' ids (computed where the file list is rendered — do not persist). Reset to `[]` on project switch (same block at `app.ts` ~line 102 where `activeFileId` is reset).

### 3.2 API client (`frontend/src/services/api.ts`)

Add:
```ts
export async function startMultiTranslate(projectId: string, fileIds: string[], targetLang: string, enableDelta: boolean, enableHumanize: boolean, ruleId?: string, chapterIndices?: number[]): Promise<{ task_id: string; files_total: number; file_ids: string[] }>
export async function resumeMultiTranslate(projectId: string, taskId: string): Promise<{ task_id: string }>
export async function discardMultiTranslate(projectId: string, taskId: string): Promise<{ abandoned: number }>
```
Mirror the existing `startTranslateTask`/`resumeTranslation`/`discardTranslation` signatures (file 950-1000 of `api.ts`). Reuse `API_BASE`. No new wrapper library.

### 3.3 UI — multi-select in the file list (`App.tsx`)

Today there's a `<select>` dropdown to pick the active file (search "selectedSourceFile"). Enhance the visual file-list surface:

- Replace (or augment) the single `<select>` with a list of files, each row showing:
  - A checkbox bound to `selectedFileIds.includes(file_id)` — toggling updates the store.
  - The file name and chunk count (already available from `sourceFiles`).
  - Click on the row (not the checkbox) sets `activeFileId` (the "currently viewing" file — unchanged behavior).
- "Select all" / "Clear" tiny affordance above the list.
- Default behavior when the user opens the project: `selectedFileIds` = all source file ids (so "Dịch tất cả" is one click).

Keep the layout compact: this lives in the existing toolbar area; do NOT introduce a new modal/view for file selection.

### 3.4 UI — new "Dịch các file đã chọn" button

In the translation Section 5 (where the current single-file "Translate All" button lives), add:
- A primary button "Dịch các file đã chọn (N)" — `N = selectedFileIds.length`. Disabled when `N === 0` or when a translation is already running.
- When `N === 1` and that id equals `activeFileId`, keep the existing single-file button labeled "Translate All" and hide the multi button — preserves the single-file UX unchanged.
- A small "Dịch tất cả" shortcut = set `selectedFileIds = all` then click the multi button.

Clicking the multi button:
- If any of the selected files already has translations (`translatedChunks.size > 0` for that file via a per-file probe — or simple: if `getTranslatedOutput(fileId)` returns non-empty), show the existing re-translate confirm dialog, scoped to "these N files".
- On confirm, call `startMultiTranslate(...)`, store `task_id` in `multiTranslateTaskId`, set `translatorStatus='working'`, toast "Đã xếp hàng dịch N file".

### 3.5 Progress UI

Extend the existing translation progress block (the part with `translating ? <pause/resume> : <translate>`) to show, when `multiTranslateTaskId` is set:
- Overall: "File X/Y · {current file name}".
- Per-file progress bar (reuse `ProgressBar`) — same as today but labelled with the file name.
- A mini checklist (rendered from polling the `multi.file_results`) listing every file with a status icon: ✓ done, ● running, ✗ failed, ○ pending.
- Pause / Resume / Stop buttons reuse `resumeMultiTranslate` / `discardMultiTranslate`.

Polling: extend the existing `useEffect` that polls `getTranslationStatus(project.id)` (file ~1366 of `App.tsx`) to read the new `multi` field when present; store `multi.file_results` in component state.

### 3.6 i18n

Add keys to all 5 locale files (`en, vi, zh, ja, ko`):
```
"translate.multi.selected": "Đã chọn {n} file"
"translate.multi.all": "Dịch tất cả"
"translate.multi.selectedFiles": "Dịch các file đã chọn"
"translate.multi.fileOf": "File {n}/{total}"
"translate.multi.queueEmpty": "Chưa chọn file nào"
"translate.multi.confirmRetranslate": "{n} file đã có bản dịch — dịch lại?"
```
Use `useI18n` `t(key, fallback)`; never hardcode Vietnamese in JSX.

### 3.7 Acceptance

- `npx tsc --noEmit` clean.
- Manual smoke: import 3 TXT files → tick 2 → click "Dịch các file đã chọn (2)" → polls show file 1/2 then 2/2 → both `translated/*.json` exist. Pause between files → resume → completes. Discard mid-run → both sessions abandoned.
- Single-file flow (select 1 file → existing "Translate All") unchanged.
- No new dependency, no router library, no new `ViewId`.

---

## 4. Hard prohibitions (FORBIDDEN — will reject PR across both batches)

- **DO NOT** concatenate chunks from multiple files into one session. Per-file sessions are mandatory.
- **DO NOT** parallelize file-level translation. The queue is strictly sequential (see §0).
- **DO NOT** change `TranslationStartRequest`, `TranslationLoop.translate_chunks`, `SessionManager.create_session`, or `humanize_file` signatures.
- **DO NOT** change the single-file `start_translation` / `resume_translation` / `discard_translation` endpoints' behavior. (Adding a "running" guard per §1.6 is allowed; refactoring the body is not.)
- **DO NOT** touch `_build_system_prompt`, prompt blocks, `prompt_fingerprint`, translation cache schema, delta logic, or any AI-side module.
- **DO NOT** call a real LLM in any test. Use `FakeAiProvider`.
- **DO NOT** add `# noqa` or `type: ignore`.
- **DO NOT** add a new dependency (frontend or backend).
- **DO NOT** add a new `ViewId` or a router library. The multi-select list lives in the existing toolbar; the progress checklist lives in the existing translation section.
- **DO NOT** persist `selectedFileIds` — it's session-scoped, reset on project switch.
- **DO NOT** silently skip a file in the queue without recording a `file_results` entry. Every submitted id has an outcome.

---

## 5. Reviewer checklist (what Main will verify, per batch)

### Batch A
- [ ] `start_multi_translation` / `resume_multi_translation` / `discard_multi_translation` exist; single-file endpoints untouched (apart from the optional running-guard).
- [ ] `_translate_one_file` helper extracted and used by BOTH starters; single-file path behavior-identical.
- [ ] `get_translation_status` payload has `multi` block only during multi-file tasks; absent otherwise (back-compat).
- [ ] Per-file failure does NOT abort the queue; `file_results` complete with one entry per id.
- [ ] Tests cover: 3-file happy path, mid-queue failure, pause/resume, 400/409 rejections. Offline, < 4s, `FakeAiProvider`.
- [ ] No new deps; no `noqa`/`type: ignore`; no AI changes.

### Batch B
- [ ] `selectedFileIds` + `multiTranslateTaskId` in store; reset on project switch.
- [ ] `startMultiTranslate`/`resumeMultiTranslate`/`discardMultiTranslate` in `api.ts`.
- [ ] File list shows checkboxes + select-all/clear; clicking a row sets `activeFileId` (unchanged single-file behavior).
- [ ] "Dịch các file đã chọn (N)" button; single-file button stays when N=1.
- [ ] Progress block shows file X/Y, per-file bar, checklist with ✓/●/✗/○.
- [ ] i18n keys in all 5 locales; no hardcoded Vietnamese in JSX.
- [ ] `npx tsc --noEmit` clean. Single-file flow unchanged. No new dep, no new `ViewId`.

---

## 6. Out of scope (will NOT implement)

- File-level parallelism (unsafe in v0.2 — shared delta writes; see §0).
- Cross-file glossary merging or shared-session knowledge extraction — the per-file delta already writes to the project-shared dictionary; no new merge logic.
- Re-translation of only the failed files in a previous queue (UI affordance only; the user can re-select and re-run) — automatic retry of failed files is out of scope.
- Bulk export of all translated files in one click — separate feature (covered by the Import/Export plan's §7 "Bulk/multi-file export").
- Per-file cost estimate aggregation — `estimate` already accepts `file_id=""` to estimate all files; UI just needs to expose it (not in this batch).
- A queue management page / `ViewId` — rejected; the inline checklist is sufficient.

---

## 7. End-state (after both batches)

```
1 new endpoint cluster: /translate/start-multi | /resume-multi | /discard-multi
1 extended status payload: translate/status adds "multi" block when active
1 store additions: selectedFileIds + multiTranslateTaskId
1 UI surface: file list gains multi-select + "Dịch các file đã chọn (N)"
Sequential queue runner reuses per-file TranslationLoop / session / cache / delta / humanize.
Zero new deps; zero new ViewIds; single-file path unchanged.
```

Successful regenerate:
```
cd backend && python -m pytest tests/ -q        # offline, < 4s
cd frontend && npx tsc --noEmit                 # clean
# Manual smoke: import 3 TXTs → tick 2 → "Dịch các file đã chọn (2)" → file 1/2, 2/2 → both translated.
```