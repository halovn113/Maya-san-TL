"""
Global Learning Manager — persistent, app-wide knowledge learned from past projects.

Stores terminology, translation patterns, and style observations extracted
from learning sessions, scoped by language pair + genre.

Location: knowledge/global_learning/
  terms.json     — learned terminology (dictionary entries)
  patterns.json  — learned translation patterns
  styles.json    — learned style observations
  sessions.json  — metadata about source learning sessions

All data is CODE (pure JSON) — no AI involved in retrieval.
"""

import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

logger = logging.getLogger("novelflow.knowledge.global_learning")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class GlobalLearningManager:
    """
    Manages globally learned knowledge across all projects.

    Stores terminology, translation patterns, and style observations
    learned from past projects, scoped by language pair + genre.

    All entries are globally accessible regardless of which project
    generated them. The KnowledgeCompiler filters by scope_lang + scope_genre
    at translation time.
    """

    def __init__(self, data_dir: Path):
        self._data_dir = data_dir / "global_learning"
        self._data_dir.mkdir(parents=True, exist_ok=True)

        self._terms_file = self._data_dir / "terms.json"
        self._patterns_file = self._data_dir / "patterns.json"
        self._styles_file = self._data_dir / "styles.json"
        self._sessions_file = self._data_dir / "sessions.json"

        # In-memory cache — populated on first read
        self._terms: dict[str, dict] | None = None    # id → entry
        self._patterns: dict[str, dict] | None = None
        self._styles: dict[str, dict] | None = None
        self._sessions: dict[str, dict] | None = None

    # ─── Terms ─────────────────────────────────────────────────

    def add_term(self, entry: dict) -> str:
        """Add a learned term to the global store. Returns entry ID."""
        self._ensure_loaded("terms")
        entry_id = self._make_id(entry, "t")
        entry["id"] = entry_id
        entry["created_at"] = _now()
        entry.setdefault("usage_count", 0)
        entry.setdefault("last_verified", _now())
        self._terms[entry_id] = entry
        self._persist("terms")
        return entry_id

    def edit_term(self, entry_id: str, updates: dict) -> bool:
        """Edit a learned term. Returns True if found and updated."""
        self._ensure_loaded("terms")
        if entry_id not in self._terms:
            return False
        updates.pop("id", None)
        updates.pop("created_at", None)
        self._terms[entry_id].update(updates)
        self._terms[entry_id]["last_verified"] = _now()
        self._persist("terms")
        return True

    def remove_term(self, entry_id: str) -> bool:
        """Remove a learned term. Returns True if found."""
        self._ensure_loaded("terms")
        if entry_id not in self._terms:
            return False
        del self._terms[entry_id]
        self._persist("terms")
        return True

    def get_terms(self, scope_lang: str = "", scope_genre: str = "") -> list[dict]:
        """Get all terms, optionally filtered by scope."""
        self._ensure_loaded("terms")
        return list(self._filter_by_scope(self._terms.values(), scope_lang, scope_genre))

    # ─── Patterns ──────────────────────────────────────────────

    def add_pattern(self, entry: dict) -> str:
        """Add a learned translation pattern. Returns entry ID."""
        self._ensure_loaded("patterns")
        entry_id = self._make_id(entry, "p")
        entry["id"] = entry_id
        entry["created_at"] = _now()
        entry.setdefault("usage_count", 0)
        self._patterns[entry_id] = entry
        self._persist("patterns")
        return entry_id

    def edit_pattern(self, entry_id: str, updates: dict) -> bool:
        """Edit a learned pattern. Returns True if found and updated."""
        self._ensure_loaded("patterns")
        if entry_id not in self._patterns:
            return False
        updates.pop("id", None)
        updates.pop("created_at", None)
        self._patterns[entry_id].update(updates)
        self._persist("patterns")
        return True

    def remove_pattern(self, entry_id: str) -> bool:
        """Remove a learned pattern. Returns True if found."""
        self._ensure_loaded("patterns")
        if entry_id not in self._patterns:
            return False
        del self._patterns[entry_id]
        self._persist("patterns")
        return True

    def get_patterns(self, scope_lang: str = "", scope_genre: str = "") -> list[dict]:
        """Get all patterns, optionally filtered by scope."""
        self._ensure_loaded("patterns")
        return list(self._filter_by_scope(self._patterns.values(), scope_lang, scope_genre))

    # ─── Styles ────────────────────────────────────────────────

    def add_style(self, entry: dict) -> str:
        """Add a learned style observation. Returns entry ID."""
        self._ensure_loaded("styles")
        entry_id = self._make_id(entry, "s")
        entry["id"] = entry_id
        entry["created_at"] = _now()
        self._styles[entry_id] = entry
        self._persist("styles")
        return entry_id

    def edit_style(self, entry_id: str, updates: dict) -> bool:
        """Edit a learned style entry. Returns True if found and updated."""
        self._ensure_loaded("styles")
        if entry_id not in self._styles:
            return False
        updates.pop("id", None)
        updates.pop("created_at", None)
        self._styles[entry_id].update(updates)
        self._persist("styles")
        return True

    def remove_style(self, entry_id: str) -> bool:
        """Remove a learned style entry. Returns True if found."""
        self._ensure_loaded("styles")
        if entry_id not in self._styles:
            return False
        del self._styles[entry_id]
        self._persist("styles")
        return True

    def get_styles(self, scope_lang: str = "", scope_genre: str = "") -> list[dict]:
        """Get all style observations, optionally filtered by scope."""
        self._ensure_loaded("styles")
        return list(self._filter_by_scope(self._styles.values(), scope_lang, scope_genre))

    # ─── Combined queries ──────────────────────────────────────

    def get_all(self, scope_lang: str = "", scope_genre: str = "") -> dict:
        """Get all learned knowledge, optionally filtered."""
        return {
            "terms": self.get_terms(scope_lang, scope_genre),
            "patterns": self.get_patterns(scope_lang, scope_genre),
            "styles": self.get_styles(scope_lang, scope_genre),
        }

    def get_relevant(self, scope_lang: str, scope_genre: str) -> dict:
        """Get all learned knowledge matching a specific scope."""
        return {
            "terms": self.get_terms(scope_lang, scope_genre),
            "patterns": self.get_patterns(scope_lang, scope_genre),
            "styles": self.get_styles(scope_lang, scope_genre),
        }

    def update_usage(self, entry_type: str, entry_id: str, increment: int = 1):
        """Increment usage count for an entry. Tracks which knowledge is actually used."""
        store = getattr(self, f"_{entry_type}s", None)
        if store is None or entry_id not in store:
            return
        store[entry_id]["usage_count"] = store[entry_id].get("usage_count", 0) + increment
        self._persist(entry_type + "s")

    # ─── Session management ────────────────────────────────────

    def add_session(self, session_meta: dict) -> str:
        """Record a learning session that contributed to global knowledge."""
        self._ensure_loaded("sessions")
        session_id = session_meta.get("id", self._make_id(session_meta, "ls"))
        session_meta["id"] = session_id
        self._sessions[session_id] = session_meta
        self._persist("sessions")
        return session_id

    def delete_session(self, session_id: str) -> dict:
        """Delete a session and all its contributed entries. Returns stats."""
        self._ensure_loaded("sessions")
        self._ensure_loaded("terms")
        self._ensure_loaded("patterns")
        self._ensure_loaded("styles")

        removed = {"terms": 0, "patterns": 0, "styles": 0}

        # Remove entries tagged with this session
        for key, store in [("terms", self._terms), ("patterns", self._patterns), ("styles", self._styles)]:
            to_remove = [eid for eid, e in store.items() if e.get("source_session") == session_id]
            for eid in to_remove:
                del store[eid]
                removed[key] += 1
            self._persist(key)

        # Remove session metadata
        deleted = self._sessions.pop(session_id, None)
        if deleted:
            removed["session"] = 1
            self._persist("sessions")

        return removed

    def get_sessions(self) -> list[dict]:
        """List all learning sessions."""
        self._ensure_loaded("sessions")
        return sorted(self._sessions.values(), key=lambda s: s.get("applied_at", ""), reverse=True)

    # ─── Helpers ───────────────────────────────────────────────

    def _make_id(self, entry: dict, prefix: str) -> str:
        """Generate a stable ID based on scope + content."""
        key = f"{entry.get('scope_lang', 'global')}_{entry.get('scope_genre', 'all')}_{prefix}"
        return f"{key}_{uuid.uuid4().hex[:10]}"

    def _filter_by_scope(self, entries, scope_lang: str, scope_genre: str):
        """Filter entries by scope. Empty scope matches all."""
        for entry in entries:
            if scope_lang and entry.get("scope_lang", "") not in ("", scope_lang):
                continue
            if scope_genre and entry.get("scope_genre", "") not in ("", scope_genre):
                # Also match parent genre hierarchies
                if not self._is_parent_genre(entry.get("scope_genre", ""), scope_genre):
                    continue
            yield entry

    @staticmethod
    def _is_parent_genre(parent: str, child: str) -> bool:
        """Check if 'parent' is a broader genre that contains 'child'."""
        GENRE_HIERARCHY = {
            "chinese": ["wuxia", "xianxia", "palace_drama", "chinese_historical"],
            "japanese": ["isekai", "light_novel", "manga"],
            "korean": ["korean_historical", "korean_drama"],
            "western": ["western_fantasy", "sci_fi", "modern"],
            "asian": ["wuxia", "xianxia", "palace_drama", "isekai", "light_novel",
                      "korean_historical", "korean_drama", "chinese_historical"],
        }
        children = GENRE_HIERARCHY.get(parent, [])
        return child in children

    def _ensure_loaded(self, store_name: str):
        """Lazy-load a data store from disk."""
        store = getattr(self, f"_{store_name}", None)
        if store is not None:
            return

        file_map = {
            "terms": self._terms_file,
            "patterns": self._patterns_file,
            "styles": self._styles_file,
            "sessions": self._sessions_file,
        }
        default_map = {
            "terms": {},
            "patterns": {},
            "styles": {},
            "sessions": {},
        }

        path = file_map[store_name]
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, Exception):
                logger.warning(f"Corrupted global learning file: {path}, resetting.")
                data = default_map[store_name]
        else:
            data = default_map[store_name]

        setattr(self, f"_{store_name}", data)

    def _persist(self, store_name: str):
        """Persist a data store to disk."""
        store = getattr(self, f"_{store_name}", None)
        if store is None:
            return

        file_map = {
            "terms": self._terms_file,
            "patterns": self._patterns_file,
            "styles": self._styles_file,
            "sessions": self._sessions_file,
        }
        path = file_map[store_name]
        path.write_text(json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8")

    def get_stats(self) -> dict:
        """Get summary statistics about global learned knowledge."""
        self._ensure_loaded("terms")
        self._ensure_loaded("patterns")
        self._ensure_loaded("styles")
        self._ensure_loaded("sessions")

        # Count by scope
        scope_counts: dict[str, dict] = {}
        for store_name, store in [("terms", self._terms), ("patterns", self._patterns), ("styles", self._styles)]:
            for entry in store.values():
                key = f"{entry.get('scope_lang', 'global')}/{entry.get('scope_genre', 'all')}"
                if key not in scope_counts:
                    scope_counts[key] = {"terms": 0, "patterns": 0, "styles": 0}
                scope_counts[key][store_name] += 1

        return {
            "total_terms": len(self._terms),
            "total_patterns": len(self._patterns),
            "total_styles": len(self._styles),
            "total_sessions": len(self._sessions),
            "by_scope": scope_counts,
        }


# ─── Singleton ─────────────────────────────────────────────

_global_learning_instance: Optional[GlobalLearningManager] = None


def get_global_learning_manager() -> GlobalLearningManager:
    """Get the global learning manager singleton."""
    global _global_learning_instance
    if _global_learning_instance is None:
        from pathlib import Path
        path = Path(__file__).parent  # knowledge/
        _global_learning_instance = GlobalLearningManager(path)
    return _global_learning_instance
