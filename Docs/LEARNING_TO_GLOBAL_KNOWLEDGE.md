# Learning → Global Knowledge Migration Plan

## Problem

Hiện tại **learning** extract knowledge từ tác phẩm → apply vào **project memory** (per-project, không chia sẻ). Điều này sai về mặt semantics:

- Knowledge học được (terminology, style patterns, translation conventions) là **global** — có thể tái sử dụng cho mọi project cùng genre + language pair
- Project memory chỉ nên chứa knowledge **sinh ra trong quá trình dịch project đó** (characters cụ thể, summary, style tinh chỉnh cuối cùng)
- Khi mở project mới cùng thể loại, AI cần có sẵn knowledge từ các bộ đã học trước đó

## Target Architecture

```
Learning Session → Extract → User Review → Apply → Global Knowledge Store
                                                               ↓
New Project Open → Detect Genre/Lang → Load Global KB + Global Learning → Inject Context
```

### Scope vs Current

| Component | Current | After |
|-----------|---------|-------|
| **Global Knowledge** (KB files + WorksDB) | Genre conventions, known works (code-only, static) | + Learned knowledge from past projects (dynamic, grows) |
| **Project Memory** (per-project) | Dictionary, wiki, summaries, style | Giữ nguyên — project-specific overrides |
| **Learning Pipeline** | Extract → Apply to project memory | Extract → Apply to global knowledge store |
| **KnowledgeCompiler** | Load global KB + project memory | + Load global learned knowledge (scoped by genre/lang) |

---

## 1. Storage: Global Learning Store

### 1.1 Location

```
backend/knowledge/global_learning/
├── terms.json          # Learned terminology (dictionary entries)
├── patterns.json       # Learned translation patterns
├── styles.json         # Learned style observations
└── sessions.json       # Metadata: source project, genre, language pair, applied_at
```

### 1.2 Data Schema

**`terms.json`**
```json
{
  "zh_vi_wuxia_001": {
    "source": "内力",
    "target": "nội lực",
    "category": "technique",
    "scope_lang": "zh→vi",
    "scope_genre": "wuxia",
    "confidence": "high",
    "source_session": "learn_20240101_abc123",
    "source_project": "douluo-dalu",
    "usage_count": 12,
    "created_at": "2024-01-01T00:00:00Z",
    "last_verified": "2024-01-15T00:00:00Z"
  }
}
```

**`patterns.json`**
```json
{
  "zh_vi_wuxia_p001": {
    "aspect": "translation_pattern",
    "source_pattern": "Passive voice (被 + verb)",
    "target_pattern": "Active voice (bị/được + verb)",
    "note": "Chinese passive constructions should be rendered as Vietnamese active with bị/được",
    "scope_lang": "zh→vi",
    "scope_genre": "wuxia",
    "source_session": "learn_20240101_abc123",
    "confidence": "high",
    "usage_count": 8
  }
}
```

**`styles.json`**
```json
{
  "zh_vi_wuxia_s001": {
    "aspect": "narration_style",
    "content": "Narration tends to use classical Chinese-inspired vocabulary for martial arts descriptions",
    "note": "Prefer Sino-Vietnamese terms for martial arts techniques",
    "scope_lang": "zh→vi",
    "scope_genre": "wuxia",
    "source_session": "learn_20240101_abc123",
    "created_at": "2024-01-01T00:00:00Z"
  }
}
```

**`sessions.json`**
```json
{
  "learn_20240101_abc123": {
    "source_project": "douluo-dalu",
    "source_lang": "zh",
    "target_lang": "vi",
    "genre": "wuxia",
    "translation_style": "domesticating",
    "terms_applied": 15,
    "patterns_applied": 8,
    "styles_applied": 5,
    "applied_at": "2024-01-01T00:00:00Z",
    "status": "applied"
  }
}
```

### 1.3 Manager Class

**File:** `backend/knowledge/global_learning_manager.py`

```python
class GlobalLearningManager:
    """
    Manages globally learned knowledge across all projects.
    
    Stores terminology, translation patterns, and style observations
    learned from past projects, scoped by language pair + genre.
    """
    
    def __init__(self, kb_dir: Path):
        self.kb_dir = kb_dir / "global_learning"
        self.kb_dir.mkdir(parents=True, exist_ok=True)
        self._cache: dict | None = None  # lazy load all into memory
    
    def add_term(self, entry: dict) -> str: ...
    def add_pattern(self, entry: dict) -> str: ...
    def add_style(self, entry: dict) -> str: ...
    def add_session(self, session_meta: dict) -> str: ...
    
    def get_relevant(self, scope_lang: str, scope_genre: str) -> dict:
        """Get all learned knowledge for a given language pair + genre."""
    
    def get_all(self, scope_lang: str = "", scope_genre: str = "") -> dict:
        """Get all learned knowledge, optionally filtered."""
    
    def update_usage(self, entry_id: str, increment: int = 1):
        """Track how often an entry is actually used."""
    
    def remove_entry(self, entry_type: str, entry_id: str) -> bool: ...
    def edit_entry(self, entry_type: str, entry_id: str, updates: dict) -> bool: ...
    
    def get_sessions(self) -> list[dict]: ...
    def delete_session(self, session_id: str) -> dict:
        """Delete a session and all its entries."""
```

---

## 2. Modify Learning Pipeline

### 2.1 Change `apply_knowledge()`

**File:** `backend/learning/learner.py` → method `apply_knowledge()`

**Before:**
```python
dict_mgr = DictionaryManager(self.project_root)   # → project memory
style_mgr = StyleManager(self.project_root)       # → project memory
```

**After:**
```python
from knowledge import get_global_learning_manager
gl_mgr = get_global_learning_manager()

# Add to global store
for term in selected_terms:
    gl_mgr.add_term({**term, "source_project": project_id, ...})

for pattern in selected_patterns:
    gl_mgr.add_pattern({**pattern, "source_project": project_id, ...})
```

**Still also apply to project memory** (để project hiện tại dùng được ngay):
```python
# Dual-apply: global store + project memory
dict_mgr = DictionaryManager(self.project_root)   # project-local override
dict_mgr.add_entry(...)  # ← Giữ nguyên để project memory cũng có
```

### 2.2 Session metadata

Mỗi learning session cần lưu thêm:
- `source_project`: project ID mà session này thuộc về
- `applied_to_global`: boolean flag xác nhận đã apply vào global store

---

## 3. Modify KnowledgeCompiler

### 3.1 Current flow
```
KnowledgeCompiler.build() →
  1. Load global KB files (genre conventions)
  2. Load project memory (dictionary, wiki, style)
  3. Combine → inject context
```

### 3.2 New flow
```
KnowledgeCompiler.build() →
  1. Load global KB files (static genre conventions)
  2. Load global learning knowledge (dynamic, scoped by genre/lang)  ← NEW
  3. Load project memory (project-specific overrides)
  4. Merge: global KB → global learning → project memory (priority order)
  5. Inject context
```

**File:** `backend/knowledge/knowledge_compiler.py`

```python
def build(self, project_root: Path, genre: str, source_lang: str, target_lang: str) -> CompilerInput:
    scope_lang = f"{source_lang}→{target_lang}"
    
    # 1. Static KB conventions
    kb_snippets = get_kb_manager().get_snippets(...)
    
    # 2. Learned knowledge ← NEW
    gl_mgr = get_global_learning_manager()
    learned = gl_mgr.get_relevant(scope_lang, genre)
    
    # 3. Project memory
    dict_mgr = DictionaryManager(project_root)
    style_mgr = StyleManager(project_root)
    
    # 4. Merge with priority: project memory > learned knowledge > KB conventions
    return self._merge_context(kb_snippets, learned, project_memory)
```

### 3.3 Merge strategy

```
Dictionary entries:
  - Project memory entry overrides global learned entry (same source term)
  - Global learned entry overrides KB conventions (same source term)

Style lessons:
  - All are additive (no override needed — project can have its own style
    that coexists with learned style observations)

Translation patterns:
  - Same as style lessons — additive
```

---

## 4. Backend API Endpoints

**File:** `backend/api/knowledge.py`

### 4.1 Global Learning Endpoints (NEW)

```python
# List all learned knowledge
@router.get("/knowledge/global-learning")
async def list_global_learning(
    scope_lang: str = "",   # filter "zh→vi"
    scope_genre: str = ""   # filter "wuxia"
):
    """Get globally learned knowledge, optionally filtered."""
    gl_mgr = get_global_learning_manager()
    return gl_mgr.get_all(scope_lang, scope_genre)

# Get learned knowledge for a specific scope
@router.get("/knowledge/global-learning/{scope_lang}/{scope_genre}")
async def get_relevant_learning(scope_lang: str, scope_genre: str):
    gl_mgr = get_global_learning_manager()
    return gl_mgr.get_relevant(scope_lang, scope_genre)

# Add/edit/remove entries
@router.post("/knowledge/global-learning/{entry_type}")
async def add_learning_entry(entry_type: str, entry: dict):
    """Add a learned knowledge entry (term/pattern/style)."""
    gl_mgr = get_global_learning_manager()
    entry_id = getattr(gl_mgr, f"add_{entry_type}")(entry)
    return {"id": entry_id}

@router.put("/knowledge/global-learning/{entry_type}/{entry_id}")
async def edit_learning_entry(entry_type: str, entry_id: str, updates: dict):
    """Edit a learned knowledge entry."""
    gl_mgr = get_global_learning_manager()
    ok = getattr(gl_mgr, f"edit_{entry_type}")(entry_id, updates)
    return {"updated": ok}

@router.delete("/knowledge/global-learning/{entry_type}/{entry_id}")
async def remove_learning_entry(entry_type: str, entry_id: str):
    """Remove a learned knowledge entry."""
    gl_mgr = get_global_learning_manager()
    ok = getattr(gl_mgr, f"remove_{entry_type}")(entry_id)
    return {"removed": ok}

# Session management
@router.get("/knowledge/global-learning-sessions")
async def list_learning_sessions():
    """List all global learning sessions."""
    gl_mgr = get_global_learning_manager()
    return {"sessions": gl_mgr.get_sessions()}

@router.delete("/knowledge/global-learning-sessions/{session_id}")
async def delete_learning_session(session_id: str):
    """Delete a learning session and all its entries."""
    gl_mgr = get_global_learning_manager()
    deleted = gl_mgr.delete_session(session_id)
    return {"deleted": deleted}
```

### 4.2 Existing endpoints (giữ nguyên)

- `/projects/{id}/knowledge/dictionary` — project memory dictionary
- `/projects/{id}/knowledge/wiki` — project memory wiki
- `/projects/{id}/knowledge/style` — project memory style
- `/projects/{id}/knowledge/versions` — version tracking

---

## 5. Frontend UI

### 5.1 New View: Global Knowledge Manager

**File:** `frontend/src/components/GlobalKnowledgeManager.tsx` (NEW)

```
ViewId: 'global-knowledge'  ← thêm vào stores/app.ts

Tabs:
  1. Learned Terms     — table của global learning terms
  2. Learned Patterns  — table của global translation patterns
  3. Learned Styles    — list of style observations
  4. Sessions          — history of learning sessions
```

### 5.2 Features per tab

**Learned Terms tab:**
- Table: Source | Target | Category | Scope (lang/genre) | Confidence | Usage Count | Source Project
- Filter by: language pair dropdown, genre dropdown
- Actions: Edit entry (inline), Delete entry, Add new entry (form)
- Search: by source term or target term

**Learned Patterns tab:**
- Table: Source Pattern | Target Pattern | Note | Scope | Confidence | Usage
- Same filters/actions as Terms

**Learned Styles tab:**
- List: Aspect | Content | Note | Scope | Source
- Same filters/actions

**Sessions tab:**
- Table: Source Project | Genre | Language Pair | Terms Applied | Patterns Applied | Styles Applied | Date
- Actions: View session details, Delete session (cascading delete all its entries)

### 5.3 Integration with existing UI

**Sidebar:** Thêm icon "📚 Global Knowledge" → route đến view `global-knowledge`

**Project Dashboard:** Thêm section "Learned Knowledge Available" showing:
- "X learned entries available for {genre} → {target_lang}"
- Link to view them

**KnowledgePanel (per-project):** Add a toggle/filter to show:
- "Project memory only" (default)
- "Include global learned knowledge" (shows merged view)

---

## 6. Migration

### 6.1 Data migration (one-time script)

```python
# backend/scripts/migrate_learning_to_global.py
"""
Migrate existing project learning sessions to global store.

For each project:
  1. Load learning/sessions/*.json
  2. Load learning/staging/*.json (if status == "applied")
  3. Extract entries with scope_lang + scope_genre tags
  4. Add to global_learning store
"""
```

### 6.2 Backward compatibility

- Learning sessions vẫn được lưu ở `project_root/learning/` (cho history/project context)
- Chỉ thay đổi destination của `apply_knowledge()` — thêm global store vào song song
- Project memory vẫn hoạt động bình thường (dual-apply strategy)

---

## 7. File Structure After

```
backend/
├── knowledge/
│   ├── __init__.py                    # ← thêm get_global_learning_manager
│   ├── kb_manager.py                  # ← giữ nguyên
│   ├── works_db_manager.py            # ← giữ nguyên
│   ├── knowledge_compiler.py          # ← sửa build() để load global learning
│   ├── global_learning_manager.py     # ← NEW
│   └── global_learning/
│       ├── terms.json                 # ← NEW (auto-created)
│       ├── patterns.json              # ← NEW
│       ├── styles.json                # ← NEW
│       └── sessions.json              # ← NEW
├── learning/
│   ├── learner.py                     # ← sửa apply_knowledge()
│   └── parser_adapters.py             # ← giữ nguyên
├── api/
│   └── knowledge.py                   # ← thêm global learning endpoints
└── scripts/
    └── migrate_learning_to_global.py  # ← NEW (one-time migration)

frontend/
├── src/
│   ├── stores/
│   │   └── app.ts                     # ← thêm ViewId 'global-knowledge'
│   ├── components/
│   │   ├── GlobalKnowledgeManager.tsx # ← NEW
│   │   └── KnowledgePanel.tsx         # ← optional: thêm toggle global learning
│   └── services/
│       └── api.ts                     # ← thêm global learning API calls
```

---

## 8. Implementation Order

1. **`GlobalLearningManager` class** — storage + CRUD methods
2. **Modify `apply_knowledge()`** — dual-apply (global + project memory)
3. **Add API endpoints** — global learning REST API
4. **Modify `KnowledgeCompiler`** — load global learning in build()
5. **Frontend: GlobalKnowledgeManager** — UI for managing learned knowledge
6. **Frontend: Sidebar integration** — add view + routing
7. **Migration script** — migrate existing project learning sessions
8. **Test:** Import file → learn → verify global store has entries → open new project → verify entries injected

---

## 9. Edge Cases & Considerations

### 9.1 Conflict resolution
- Khi cùng một source term có nhiều learned entries từ different projects
- **Priority:** Project memory entry > Higher confidence entry > More recent entry
- **UI:** Cho phép user resolve conflicts manually

### 9.2 Stale knowledge
- Learned entries có thể become outdated (user đã change style preference)
- **Solution:** `last_verified` field + `usage_count` tracking
- **Future:** Auto-deprecate entries with 0 usage after N translations

### 9.3 Global KB vs Global Learning
- Global KB files (static JSON conventions) vs Global Learning (dynamic, from user)
- **Merge:** Both loaded into context, but learning entries override KB entries (same term)

### 9.4 Performance
- Global learning store có thể grow lớn nếu user học nhiều projects
- **Solution:** Lazy load + filter by scope at compile time
- **Cache:** Load into memory once at startup, refresh on write

### 9.5 Security
- No sensitive data should be stored (only translation patterns/terms)
- Global store nên không chứa character names hoặc plot details cụ thể
