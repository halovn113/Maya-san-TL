"""
Version Tracker - tracks knowledge versions for cache invalidation.

Cache invalidation strategy: optimistic versioning.
If cache version != current version → stale → re-translate.
"""

import json
import logging
from pathlib import Path
from datetime import datetime, timezone

logger = logging.getLogger("novelflow.knowledge.version")


class VersionTracker:
    """
    Tracks version numbers for dictionary, wiki, style, summary.

    Used by Translation Cache to determine if a cached translation is stale.
    """

    def __init__(self, project_root: Path):
        self.project_root = project_root
        self.knowledge_dir = project_root / "knowledge"
        self.version_file = self.knowledge_dir / "_versions.json"
        self._cache: dict[str, int] | None = None

    # ─── Version Access ─────────────────────────────────────────

    def get_versions(self) -> dict[str, int]:
        """Get all current knowledge versions."""
        self._cache = None
        self._ensure_loaded()
        return dict(self._cache)

    def get(self, knowledge_type: str) -> int:
        """Get version for a specific knowledge type."""
        self._ensure_loaded()
        return self._cache.get(knowledge_type, 0)

    # ─── Version Increment ──────────────────────────────────────

    def increment(self, knowledge_type: str) -> int:
        """
        Increment version for a knowledge type after delta update.
        Returns new version number.
        """
        self._cache = None
        self._ensure_loaded()
        old = self._cache.get(knowledge_type, 0)
        new = old + 1
        self._cache[knowledge_type] = new
        self._save()
        logger.info(f"Version bump: {knowledge_type} {old} → {new}")
        return new

    def increment_all(self) -> dict[str, int]:
        """Increment all knowledge versions (used after consistency pass)."""
        self._ensure_loaded()
        for knowledge_type in self._cache:
            self._cache[knowledge_type] += 1
        self._save()
        return dict(self._cache)

    # ─── Cache Invalidation Helpers ────────────────────────────

    def is_stale(self, cached_versions: dict[str, int], current_versions: dict[str, int] | None = None) -> bool:
        """Check if cached versions are stale vs current knowledge."""
        if current_versions is None:
            current_versions = self._cache
        for key, cached_val in cached_versions.items():
            current_val = current_versions.get(key, 0)
            if cached_val < current_val:
                return True
        return False

    # ─── Internal ───────────────────────────────────────────────

    def _ensure_loaded(self):
        """Load versions from disk if not cached."""
        if self._cache is not None:
            return
        if self.version_file.exists():
            try:
                self._cache = json.loads(self.version_file.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                self._cache = self._default_versions()
        else:
            self._cache = self._default_versions()

    def _default_versions(self) -> dict[str, int]:
        return {
            "dictionary": 0,
            "wiki": 0,
            "style": 0,
            "summary": 0,
            "kb": 0,  # built-in knowledge base (read-only, never increments)
            "timeline": 0,
            "research": 0,
            "world": 0,
        }

    def _save(self):
        """Persist version file to disk."""
        self.knowledge_dir.mkdir(parents=True, exist_ok=True)
        self.version_file.write_text(
            json.dumps(self._cache, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    # ─── Bootstrap ─────────────────────────────────────────────

    def initialize(self):
        """
        Initialize knowledge directory structure.
        Called when creating new project or migrating existing.
        """
        self.knowledge_dir.mkdir(parents=True, exist_ok=True)

        # Create subdirectories
        for subdir in ["dictionary", "wiki/character", "wiki/location", "wiki/faction",
                       "summary/scene", "summary/chapter", "summary/volume", "style", "cache/translation",
                       "world/magic_system", "world/geography", "world/law", "world/lore"]:
            (self.knowledge_dir / subdir).mkdir(parents=True, exist_ok=True)

        self._cache = self._default_versions()
        self._save()
        logger.info(f"Knowledge directory initialized at {self.knowledge_dir}")