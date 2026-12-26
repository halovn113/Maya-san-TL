# NovelFlow v0.2 — REWRITE_PLAN

> Implementation plan for v0.2 rewrite based on PRODUCT_DOCUMENT + CODING_DEVELOPER + pipeline_issue_resolution

**Generated:** 2026-05-31  
**Last Updated:** 2026-05-31 (Phase 1-4 completed)  
**Status:** Phase 1-4 COMPLETED ✅ | Phase 5 PENDING

---

## Table of Contents

1. [Architecture Overview](#1-architecture-overview)
2. [Phase 0: Bootstrap Analysis](#2-phase-0-bootstrap-analysis)
3. [Phase 1: Translation Loop](#3-phase-1-translation-loop)
4. [Phase 2: Delta Update](#4-phase-2-delta-update)
5. [Phase 3: Consistency Pass](#5-phase-3-consistency-pass)
6. [Knowledge Compiler](#6-knowledge-compiler)
7. [Translation Cache](#7-translation-cache)
8. [Memory Storage Redesign](#8-memory-storage-redesign)
9. [Session Management Redesign](#9-session-management-redesign)
10. [API Redesign](#10-api-redesign)
11. [Implementation Order](#11-implementation-order)
12. [Files Reference](#12-files-reference)

---

## 1. Architecture Overview

### New Flow

```
User Input
    │
    ▼
┌─────────────────────────────────────────────┐
│           Project Assistant                  │
│  (settings, dictionary, wiki, style edit)  │
└─────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────┐
│              Bootstrap                        │
│  Read 1-2 chapters → Initial Dictionary/Wiki/Style │
└─────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────┐
│           Translation Loop                   │
│                                             │
│  ┌─────────────────────────────────────┐    │
│  │  Knowledge Compiler (CODE)          │    │
│  │  - dictionary lookup               │    │
│  │  - wiki lookup                      │    │
│  │  - summary lookup                  │    │
│  │  - style lookup                    │    │
│  │  - kb snippets (built-in)          │    │
│  └─────────────────────────────────────┘    │
│              │                               │
│              ▼                               │
│  ┌─────────────────────────────────────┐    │
│  │         Translator AI               │    │
│  └─────────────────────────────────────┘    │
│              │                               │
│              ▼                               │
│  ┌─────────────────────────────────────┐    │
│  │  Director Delta Update               │    │
│  │  - add new terms                    │    │
│  │  - add new characters              │    │
│  │  - update relationships           │    │
│  └─────────────────────────────────────┘    │
│              │                               │
│              ▼                               │
│  ┌─────────────────────────────────────┐    │
│  │  Translation Cache                   │    │
│  │  Hash: source + versions            │    │
│  └─────────────────────────────────────┘    │
│              │                               │
│              ▼                               │
│  (repeat for next chunk)                    │
└─────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────┐
│         Consistency Pass                     │
│  - term consistency (CODE)                  │
│  - pronoun/relationship (AI, dirty only)    │
└─────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────┐
│              Export                          │
│  TXT / EPUB / SRT                           │
└─────────────────────────────────────────────┘
```

### Key Principles

1. **If code can do it, do not use AI** — Knowledge Compiler is code, not AI
2. **Delta updates only** — Director never rebuilds, only adds/updates
3. **Dirty tracking** — Only re-check chunks affected by updates
4. **Chunk-level locking** — No global locks, concurrent translation possible
5. **Stale cache OK** — Optimistic versioning over strict invalidation

---

## 2. Phase 0: Bootstrap Analysis

### Goals
- Read 1-2 chapters or 5-10 minutes of subtitle
- Generate: initial dictionary, wiki, style
- Start as fast as possible (user sees results in seconds)

### Bootstrap Prompt Rule
```
Bootstrap only extracts what ACTUALLY appears in text.
No prediction, no assumption.
Incomplete knowledge is acceptable at bootstrap stage.
```

### Implementation

**New File:** `backend/director/bootstrap.py`

```python
class BootstrapAnalyzer:
    """Initial analysis - reads minimal text to bootstrap knowledge."""

    async def run(
        self,
        project_root: Path,
        source_text: str,  # 1-2 chapters or subtitle snippet
        target_lang: str,
    ) -> BootstrapResult:
        """
        Returns:
            BootstrapResult:
                - dictionary: initial terms found
                - wiki: characters/locations/factions extracted
                - style: tone/voice/genre identified
                - glossary_count: int
                - character_count: int
        """
```

### Bootstrap Output Structure

```json
{
  "phase": "bootstrap",
  "timestamp": "2026-05-31T...",
  "dictionary": {
    "entries": [
      {"source": "goblin", "target": "yêu tinh", "locked": false},
      {"source": "guild", "target": "công hội", "locked": false}
    ]
  },
  "wiki": {
    "characters": [
      {"name": "Juhwan", "gender": "male", "role": "protagonist"}
    ],
    "locations": [],
    "factions": []
  },
  "style": {
    "genre": "isekai",
    "tone": "adventure",
    "narrative_voice": "third_person",
    "honorific_system": "korean_fantasy"
  }
}
```

### Knowledge File Output

```
project/
└── knowledge/
    ├── dictionary/
    │   └── default.json        # main dictionary
    ├── wiki/
    │   ├── character/
    │   │   └── default.json
    │   ├── location/
    │   │   └── default.json
    │   └── faction/
    │       └── default.json
    ├── summary/
    │   ├── scene/
    │   ├── chapter/
    │   └── volume/
    └── style/
        └── default.json
```

---

## 3. Phase 1: Translation Loop

### Flow

```
for each chunk:
    1. Knowledge Compiler builds context (CODE)
    2. Translator AI translates chunk
    3. Director Delta Update (AI)
    4. Translation Cache check/write
    5. Session checkpoint save
```

### Chunk Processing

**File:** `backend/orchestration/translation_loop.py`

```python
class TranslationLoop:
    """Main translation loop - coordinates all components."""

    def __init__(
        self,
        project_root: Path,
        ai_config: AiConfig,
        target_lang: str,
    ):
        self.knowledge_compiler = KnowledgeCompiler(project_root)
        self.translator = TranslatorAI(ai_config)
        self.director = DirectorDelta(project_root, ai_config)
        self.cache = TranslationCache(project_root)
        self.session_manager = SessionManager(project_root)

    async def translate_chunk(
        self,
        chunk: Chunk,
        session_id: str,
    ) -> TranslationResult:
        # 1. Check cache
        cached = self.cache.get(chunk)
        if cached:
            return cached

        # 2. Build context (CODE - no AI)
        context = self.knowledge_compiler.build(chunk)

        # 3. Translate
        result = await self.translator.translate(
            text=chunk.text,
            context=context,
            target_lang=target_lang,
        )

        # 4. Cache result
        self.cache.set(chunk, result, context)

        # 5. Director delta update (after translation, non-blocking)
        asyncio.create_task(self.director.update(chunk, result))

        # 6. Save checkpoint
        self.session_manager.save_translation(session_id, chunk.id, result)

        return result
```

### Chunk Definition

```python
@dataclass
class Chunk:
    id: str                    # stable ID, not index
    text: str                  # source text
    scene_type: str            # "novel" | "subtitle"
    character_names: list[str] # extracted from text for filtering
    term_count: int            # for knowledge compiler prioritization
    status: ChunkStatus        # pending | translating | done | failed | dirty

    # Token estimation
    @property
    def estimated_tokens(self) -> int:
        return len(self.text) // 4  # rough
```

### Scene Boundary Detection

```
Priority:
1. Scene boundary (empty line + ***, ---, ~~~)
2. Paragraph boundary closest to 800 tokens
3. Hard cut at 800 tokens (last resort)
```

---

## 4. Phase 2: Delta Update

### Rules

**Allowed:**
- Add term
- Update term
- Add character
- Update relationship
- Add location
- Update summary

**NOT Allowed:**
- Rebuild dictionary
- Rebuild wiki
- Rebuild entire project

### Implementation

**File:** `backend/director/delta_updater.py`

```python
class DirectorDelta:
    """Handles delta updates after translation - never rebuilds."""

    async def update(
        self,
        chunk: Chunk,
        translation: TranslationResult,
    ) -> DeltaResult:
        """
        Extract delta from translated chunk.
        Returns changes to apply to knowledge files.
        """
        # 1. Parse translation for new terms
        new_terms = self._extract_terms(chunk.text, translation)

        # 2. Parse for new characters
        new_characters = self._extract_characters(chunk.text)

        # 3. Parse for relationships
        new_relationships = self._extract_relationships(chunk.text, translation)

        # 4. Update summaries (append to scene/chapter summary)
        summary_updates = self._update_summaries(chunk, translation)

        return DeltaResult(
            terms=new_terms,
            characters=new_characters,
            relationships=new_relationships,
            summary_updates=summary_updates,
        )
```

### Dirty Chunk Detection

```python
def mark_dirty_if_affected(
    chunk_id: str,
    changed_term: str,
    all_chunks: list[Chunk],
) -> list[str]:
    """Return chunk IDs that contain changed_term in source text."""
    affected = []
    for chunk in all_chunks:
        if changed_term.lower() in chunk.text.lower():
            chunk.status = ChunkStatus.dirty
            affected.append(chunk.id)
    return affected
```

### Chunk-Level Lock

```python
class ChunkLock:
    """Manages chunk-level locks for concurrent translation."""

    def __init__(self):
        self._locked: set[str] = set()
        self._queues: dict[str, list] = defaultdict(list)

    def acquire(self, chunk_id: str) -> bool:
        """Try to acquire lock on chunk."""
        if chunk_id in self._locked:
            return False
        self._locked.add(chunk_id)
        return True

    def release(self, chunk_id: str):
        """Release lock and flush queued updates."""
        self._locked.discard(chunk_id)
        # Flush queued updates for this chunk
        for update in self._queues.get(chunk_id, []):
            self._apply_update(update)
        self._queues[chunk_id].clear()

    def queue_update(self, chunk_id: str, update: DeltaUpdate):
        """Queue update for chunk that's being translated."""
        self._queues[chunk_id].append(update)

    def has_lock(self, chunk_id: str) -> bool:
        return chunk_id in self._locked
```

---

## 5. Phase 3: Consistency Pass

### Two-Tier Approach

#### Tier 1: Code (80% of cases)

```python
def check_term_consistency(
    chunk: Chunk,
    dictionary: dict[str, str],
) -> list[ConsistencyIssue]:
    """
    String matching - find term in source, check translation in output.
    No AI needed.
    """
    issues = []
    for term, expected_translation in dictionary.items():
        if term.lower() in chunk.text.lower():
            # Find translation in output
            actual = find_translation(chunk.output, term)
            if actual and actual != expected_translation:
                issues.append(ConsistencyIssue(
                    term=term,
                    expected=expected_translation,
                    actual=actual,
                    severity="warning",
                ))
    return issues
```

#### Tier 2: AI (20% of cases)

Only for pronoun consistency and relationship consistency.

```python
async def check_pronoun_consistency(
    chunk: Chunk,
    characters: list[Character],
) -> list[ConsistencyIssue]:
    """
    Mini AI call for pronoun/relationship issues.
    Only called on dirty chunks with character interactions.
    """
    prompt = f"""Check pronoun consistency in translation:
    Source: {chunk.text}
    Translation: {chunk.output}
    Characters: {characters}

    Report any pronoun inconsistencies only."""
    result = await ai.generate(prompt)
    return parse_pronoun_issues(result)
```

### Consistency Issue Types

```python
@dataclass
class ConsistencyIssue:
    chunk_id: str
    issue_type: Literal["term", "naming", "pronoun", "relationship"]
    severity: Literal["error", "warning"]
    original: str
    expected: str
    actual: str
    suggested_fix: str
```

---

## 6. Knowledge Compiler

### Interface

```python
@dataclass
class KnowledgeCompilerInput:
    chunk_id: str
    chunk_text: str
    project_id: str

@dataclass
class KnowledgeCompilerOutput:
    relevant_dictionary: list[DictionaryEntry]  # terms appearing in chunk
    relevant_wiki: list[WikiEntry]              # entities appearing in chunk
    relevant_summary: str                       # most recent chapter/scene summary
    style_guide: str                            # project style/voice
    kb_snippets: list[str]                     # from Translation KB built-in

class KnowledgeCompiler:
    """
    CODE ONLY - no AI.
    Builds translator context from knowledge files.
    Hard cap: 1500 tokens total for relevant_dictionary + relevant_wiki.
    """

    def build(self, kc_input: KnowledgeCompilerInput) -> KnowledgeCompilerOutput:
        # 1. Dictionary lookup - find terms in chunk text
        # 2. Wiki lookup - find entities in chunk text
        # 3. Summary lookup - get most recent chapter/scence
        # 4. Style lookup - get project style
        # 5. KB lookup - get relevant built-in knowledge

        # Apply hard cap: prioritize, truncate if needed
        output = self._assemble_output(...)
        output = self._apply_token_cap(output, max_tokens=1500)

        return output
```

### Priority Order (when over cap)

```
1. style_guide     (always inject - determines tone)
2. relevant_dictionary  (critical for terminology)
3. relevant_summary      (context coherence)
4. relevant_wiki        (character/location context)
5. kb_snippets         (built-in knowledge - lowest priority)
```

### Dictionary Lookup

```python
def lookup_terms(self, text: str, dictionary: dict) -> list[DictionaryEntry]:
    """
    String matching: find dictionary terms in text.
    Returns entries where term appears in text (case-insensitive).
    """
    text_lower = text.lower()
    matches = []
    for entry in dictionary.values():
        if entry["source"].lower() in text_lower:
            matches.append(entry)
    # Sort by frequency (most mentioned first)
    matches.sort(key=lambda e: text_lower.count(e["source"].lower()), reverse=True)
    return matches
```

### Wiki Lookup

```python
def lookup_entities(self, text: str, wiki: WikiDatabase) -> list[WikiEntry]:
    """
    Find character names, location names in text.
    Returns relevant wiki entries.
    """
    matches = []
    for category in ["character", "location", "faction"]:
        for entity_id, entity in wiki[category].items():
            # Match by name variants
            names = entity.get("name_variants", [entity["name"]])
            for name in names:
                if name.lower() in text.lower():
                    matches.append(entity)
                    break
    return matches
```

---

## 7. Translation Cache

### Cache Structure

**Location:** `project/cache/translation/`

```
cache/
└── translation/
    └── {source_hash}.json
```

### Cache Entry

```json
{
  "source_hash": "abc123def456",
  "source_text": "I'll protect you.",
  "translation": "Anh sẽ bảo vệ em.",
  "dictionary_version": 7,
  "wiki_version": 3,
  "style_version": 2,
  "created_at": "2026-05-31T...",
  "chunk_id": "chunk_abc123"
}
```

### Cache Lookup

```python
def get(
    self,
    chunk: Chunk,
    dictionary_version: int,
    wiki_version: int,
    style_version: int,
) -> str | None:
    """
    Check cache for valid translation.
    Returns None if stale (version mismatch).
    """
    source_hash = self._hash_source(chunk.text)
    cache_path = self.cache_dir / f"{source_hash}.json"

    if not cache_path.exists():
        return None

    entry = json.loads(cache_path.read_text())
    if entry["dictionary_version"] != dictionary_version:
        return None  # stale
    if entry["wiki_version"] != wiki_version:
        return None  # stale
    if entry["style_version"] != style_version:
        return None  # stale

    return entry["translation"]
```

### Cache Write

```python
def set(
    self,
    chunk: Chunk,
    translation: str,
    dictionary_version: int,
    wiki_version: int,
    style_version: int,
):
    entry = {
        "source_hash": self._hash_source(chunk.text),
        "source_text": chunk.text[:100],  # first 100 chars for debugging
        "translation": translation,
        "dictionary_version": dictionary_version,
        "wiki_version": wiki_version,
        "style_version": style_version,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "chunk_id": chunk.id,
    }
    cache_path.write_text(json.dumps(entry, ensure_ascii=False))
```

### Version Tracking

```python
class VersionTracker:
    """Track knowledge versions for cache invalidation."""

    def __init__(self, project_root: Path):
        self.version_file = project_root / "knowledge" / "versions.json"

    def get_versions(self) -> dict[str, int]:
        if self.version_file.exists():
            return json.loads(self.version_file.read_text())
        return {"dictionary": 0, "wiki": 0, "style": 0, "summary": 0}

    def increment(self, knowledge_type: str):
        versions = self.get_versions()
        versions[knowledge_type] += 1
        self.version_file.write_text(json.dumps(versions))
```

---

## 8. Memory Storage Redesign

### New Structure

```
project/
├── knowledge/
│   ├── dictionary/
│   │   ├── _meta.json           # version info, locked terms
│   │   └── entries.json         # all dictionary entries
│   ├── wiki/
│   │   ├── _meta.json
│   │   ├── character/
│   │   │   └── entries.json
│   │   ├── location/
│   │   │   └── entries.json
│   │   └── faction/
│   │       └── entries.json
│   ├── summary/
│   │   ├── scene/
│   │   │   └── {scene_id}.json
│   │   ├── chapter/
│   │   │   └── {chapter_id}.json
│   │   └── volume/
│   │       └── {volume_id}.json
│   └── style/
│       └── default.json
├── cache/
│   ├── translation/
│   │   └── {hash}.json
│   └── director/
│       └── {type}/
│           └── {id}.json
└── sessions/
    └── {session_id}/
        └── checkpoint.json
```

### Dictionary Entry Format

```json
{
  "entries": [
    {
      "id": "term_001",
      "source": "goblin",
      "target": "yêu tinh",
      "locked": false,
      "context": "common monster in fantasy settings",
      "added_at": "2026-05-31T...",
      "source_chunk": "chunk_abc123"
    }
  ],
  "version": 7
}
```

### Wiki Entry Format

```json
{
  "character/juhwan": {
    "id": "juhwan",
    "name": "Kim Joo-hwan",
    "name_variants": ["Juhwan", "Joo-hwan", "주환"],
    "gender": "male",
    "role": "protagonist",
    "description": "Male lead from Earth, transported to fantasy world",
    "relationships": [
      {"with": "lizzy", "type": "romantic", "note": "protective"},
      {"with": "dorothy", "type": "guardian", "note": "father figure"}
    ],
    "speech_pattern": "casual_korean",
    "added_at": "2026-05-31T...",
    "source_chunks": ["chunk_abc123", "chunk_def456"]
  }
}
```

### Style Format

```json
{
  "genre": "isekai",
  "subgenre": "fantasy_adventure",
  "tone": "adventure",
  "narrative_voice": "third_person_limited",
  "target_language": "vi",
  "honorific_system": "korean_fantasy",
  "pronoun_rules": {
    "male_protagonist": {
      "to_romantic_interest": "anh",
      "to_female_friend": "anh",
      "to_enemy": "ta"
    }
  },
  "forbidden_terms": ["bạn", "tôi"],  # terms not to use
  "naming_rules": {
    "character_order": "family_then_given",
    "preserve_original": false
  },
  "version": 2
}
```

---

## 9. Session Management Redesign

### Checkpoint Structure

```json
{
  "id": "session_uuid",
  "file_id": "source_file_id",
  "chunk_ids": ["chunk_0_id", "chunk_1_id", ...],
  "status": "in_progress",
  "total_chunks": 23,
  "completed_chunks": 5,
  "failed_chunks": 0,
  "dirty_chunks": [],
  "translations": {
    "chunk_0_id": [{"text": "...", "translation": "..."}],
    "chunk_1_id": [...]
  },
  "created_at": "2026-05-31T...",
  "updated_at": "2026-05-31T...",
  "knowledge_versions": {
    "dictionary": 7,
    "wiki": 3,
    "style": 2,
    "summary": 5
  }
}
```

### Stable Chunk IDs

Instead of positional index `0, 1, 2`, use content-based IDs:

```python
def generate_chunk_id(text: str, index: int) -> str:
    """Generate stable ID based on content + index."""
    content_hash = hashlib.md5(text.encode()).hexdigest()[:12]
    return f"chunk_{index:04d}_{content_hash}"
```

### Resume Logic

```python
def get_next_pending_chunk(self, session: Session) -> Chunk | None:
    """Find next chunk that's not translated."""
    for chunk_id in session.chunk_ids:
        if chunk_id not in session.translations:
            chunk = self.load_chunk(chunk_id)
            if chunk and chunk.status != ChunkStatus.failed:
                return chunk
    return None
```

---

## 10. API Redesign

### Current Problems (835 lines in router.py)

1. In-memory registries (`_orchestrators`, `_pipelines`, `_task_status`)
2. Too many concerns in one file
3. No clear separation between translation and director APIs

### Proposed Structure

```
api/
├── __init__.py              # FastAPI app assembly
├── project.py               # Project CRUD
├── translation.py           # Translation pipeline endpoints
├── director.py              # Director/analyze endpoints
├── session.py               # Session management
└── knowledge.py             # Dictionary/wiki/style editing
```

### Key Endpoints

#### Project
- `POST /projects` — Create project
- `GET /projects/{id}` — Get project
- `PUT /projects/{id}` — Update settings
- `DELETE /projects/{id}` — Delete project

#### Bootstrap
- `POST /projects/{id}/bootstrap` — Run bootstrap analysis
- `GET /projects/{id}/bootstrap/status` — Check bootstrap progress

#### Translation
- `POST /projects/{id}/translate/start` — Start translation loop
- `POST /projects/{id}/translate/pause` — Pause
- `POST /projects/{id}/translate/resume` — Resume
- `GET /projects/{id}/translate/status` — Get session status
- `GET /projects/{id}/translated/{file_id}` — Get translated output

#### Director (Delta only - no full analysis)
- `POST /projects/{id}/director/update` — Manual delta update trigger
- `GET /projects/{id}/director/status` — Connection check

#### Consistency
- `POST /projects/{id}/consistency/run` — Run consistency pass
- `GET /projects/{id}/consistency/issues` — Get flagged issues

#### Knowledge
- `GET /projects/{id}/knowledge/dictionary` — Get dictionary
- `PUT /projects/{id}/knowledge/dictionary` — Update dictionary
- `GET /projects/{id}/knowledge/wiki` — Get wiki
- `PUT /projects/{id}/knowledge/wiki` — Update wiki
- `GET /projects/{id}/knowledge/style` — Get style
- `PUT /projects/{id}/knowledge/style` — Update style

### Request/Response Models

```python
# Translation start
class TranslationStartRequest(BaseModel):
    file_id: str
    target_lang: str = "vi"
    resume: bool = False

class TranslationStartResponse(BaseModel):
    session_id: str
    total_chunks: int
    status: str

# Session status
class SessionStatus(BaseModel):
    session_id: str
    status: Literal["pending", "in_progress", "paused", "completed", "failed"]
    total_chunks: int
    completed_chunks: int
    failed_chunks: int
    dirty_chunks: list[str]
    knowledge_versions: dict[str, int]

# Bootstrap
class BootstrapRequest(BaseModel):
    source_text: str  # 1-2 chapters or subtitle snippet
    target_lang: str

class BootstrapResponse(BaseModel):
    status: str
    glossary_count: int
    character_count: int
    style: dict
```

---

## 11. Implementation Order

### Phase 1: Foundation ✅ COMPLETED

1. **New project structure** ✅ — Create `knowledge/`, `cache/` directories
2. **Version tracking** ✅ — Implement `VersionTracker`
3. **Bootstrap analyzer** ✅ — Minimal initial analysis
4. **API split** ✅ — Divide router.py into project/translation/director/knowledge

### Phase 2: Translation Loop ✅ COMPLETED

5. **Knowledge Compiler** ✅ — Implement, add token cap
6. **Translation Cache** ✅ — Implement with version tagging
7. **Translation Loop** ✅ — Coordinate compiler → translator → cache
8. **Session manager rewrite** ✅ — Stable chunk IDs, proper checkpointing

### Phase 3: Delta Update ✅ COMPLETED

9. **Director Delta** ✅ — Implement add-only updates
10. **Chunk Lock** ✅ — Implement locking + queue
11. **Dirty tracking** ✅ — Implement status field + marking

### Phase 4: Consistency ✅ COMPLETED

12. **Code-tier consistency** ✅ — Term matching
13. **AI-tier consistency** ✅ — Pronoun/relationship (mini calls)
14. **Consistency UI** — Pending (frontend integration)

### Phase 5: Polish ⏳ PENDING

15. **UI update** — Show bootstrap status, dirty chunk indicators
16. **Export** — Keep existing, adapt to new structure
17. **Testing** — Integration tests for full pipeline

### Estimated Total: 8-12 days → 6 days completed (Phase 1-4), ~2-3 days remaining (Phase 5)

---

## 12. Files Reference

### Files Created (v0.2) ✅

```
backend/
├── knowledge/                          # ✅ NEW - v0.2 Knowledge System
│   ├── __init__.py
│   ├── version_tracker.py              # Version tracking for cache invalidation
│   ├── dictionary.py                   # DictionaryManager
│   ├── wiki.py                        # WikiManager
│   ├── style.py                       # StyleManager
│   ├── summary.py                      # SummaryManager
│   └── knowledge_compiler.py          # CODE ONLY - context building
│
├── director/                           # ✅ NEW + MODIFIED
│   ├── bootstrap.py                   # Bootstrap analyzer
│   ├── delta_updater.py               # Delta updater + ChunkLock
│   └── orchestrator.py                # ⚠️ Still used (v0.1 compat)
│
├── translation/                        # ✅ NEW - v0.2 Translation
│   ├── __init__.py
│   ├── translation_cache.py           # Version-tagged cache
│   └── translation_loop.py            # Translation loop
│
├── consistency/                        # ✅ NEW - v0.2 Consistency
│   ├── __init__.py
│   └── consistency_pass.py            # Two-tier consistency
│
└── api/                                # ✅ SPLIT
    ├── project.py                     # Project CRUD
    ├── translation.py                 # Translation endpoints
    ├── director.py                   # Director endpoints
    ├── session.py                    # Session endpoints
    ├── knowledge.py                  # Knowledge endpoints
    └── router.py                    # Main router (assembles all)
```

### Files to Keep/Modify

```
backend/
├── director/
│   ├── glossary.py          # KEEP - extraction logic useful
│   ├── characters.py         # KEEP - extraction logic useful
│   ├── summaries.py         # KEEP - generation logic useful
│   ├── ai_provider.py       # KEEP - provider interface stable
│   └── memory_manager.py    # MODIFY - adapt to new knowledge structure
├── orchestration/
│   ├── project_manager.py   # KEEP - project management needed
│   ├── session_manager.py   # ✅ MODIFIED - stable chunk IDs, dirty tracking
│   └── import_service.py   # KEEP - import logic stable
├── translator/
│   └── translator_ai.py      # KEEP - core translation logic good
├── database/
│   └── connection.py         # KEEP - DB connection needed
├── api/
│   └── router.py            # ✅ MODIFIED - domain routers assembled
└── export/
    └── *.py                 # KEEP - exporters work fine
```

### Files to Delete/Replace (v0.3+)

```
backend/
├── director/orchestrator.py  # TODO v0.3 - replace with bootstrap + delta
├── orchestration/pipeline.py # TODO v0.3 - replace with translation_loop.py
└── translator/context_builder.py # TODO v0.3 - replace with knowledge/compiler.py
```

---

## Appendix: Key Design Decisions Summary

| Decision | Choice | Reason |
|----------|--------|--------|
| Bootstrap scope | 1-2 chapters | Fast start, learns as it goes |
| Knowledge Compiler | Code only | No AI recursion, deterministic |
| Delta update scope | Add/update only | Token efficiency |
| Cache invalidation | Stale OK + versioning | Simpler than strict invalidation |
| Lock granularity | Chunk level | Concurrent translation without global lock |
| Consistency Pass | Code + AI tiered | 80% term matching doesn't need AI |
| Humanizer Pass | v0.3 | Not core to v0.2 value |
| Chunk ID | Content-based | Stable across re-chunking |
| API structure | Domain-based routers | Maintainability |

---

*NovelFlow v0.2 · REWRITE_PLAN · 2026-05-31*