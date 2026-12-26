# Global Knowledge Migration — Progress

**Last updated:** 2026-06-07  
**TSC check:** ✅ Pass (0 errors)

## Overview

Extending the frontend so that KB, WorksDB, console, and learn panels all work without a project context, using the global endpoints on the backend.

---

## ✅ Done

### Backend (3 files)

| File | Status | Notes |
|------|--------|-------|
| `backend/api/router.py` | ✅ | Modified to include `global_router` |
| `backend/api/global_endpoints.py` | ✅ | KB, WorksDB, global console/learn endpoints |
| `Docs/LEARNING_TO_GLOBAL_KNOWLEDGE.md` | ✅ | Migration overview |
| `backend/knowledge/global_learning_manager.py` | ✅ | Pre-existing (part of earlier work) |
| `backend/scripts/migrate_learning_to_global.py` | ✅ | Pre-existing (part of earlier work) |

### Frontend — API layer

| Function | File | Status |
|----------|------|--------|
| `listKbFiles`, `getKbFile`, `updateKbFile` | `api.ts` | ✅ |
| `listWorksDb`, `getWork` | `api.ts` | ✅ |
| `globalConsoleChat`, `globalConsoleExecute`, `globalConsoleUndo` | `api.ts` | ✅ |
| `globalUploadLearningFile`, `globalParseLearningFiles`, `globalExtractKnowledge`, `globalReviewKnowledge`, `globalApplyKnowledge` | `api.ts` | ✅ |

### Frontend — Components

| Component | Changes | Status |
|-----------|---------|--------|
| `GlobalKnowledgeManager.tsx` | Added KB Files + WorksDB tabs with split-pane browse/file view | ✅ |
| `LearnPanel.tsx` | Uses global endpoints when no project — checks `isGlobal` flag per step | ✅ |
| `ConsolePanel.tsx` | Uses `globalConsoleChat/Execute/Undo` when no project | ✅ |

---

## 📝 Key Patterns Used

- `LearnPanel` / `ConsolePanel` accept optional `project` prop, switch to `global*` API functions when `!project`
- `GlobalKnowledgeManager` loads KB/WorksDB data on tab change via `useEffect`
- All global API functions hit `/api/global/...` or `/api/knowledge/...` endpoints with no `project_id`

---

## 🧪 To Test Manually

1. **Global Knowledge tab** — open without a project, verify Terms/Patterns/Styles/Sessions load → switch to KB Files → select a file to view → switch to Works DB → browse works
2. **Learn tab** — open without project, upload a target file, go through parse→extract→review→apply flow
3. **Console tab** — open without project, send a chat message ("thêm 公公 = công công"), confirm undo works
4. **Project-scoped fallback** — open with a project, verify all 3 panels still work against project endpoints
