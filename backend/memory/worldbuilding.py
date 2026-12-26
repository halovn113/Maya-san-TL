"""
World Manager - manages structured world-building rules.

Distinct from the free-text world_notes.md (knowledge/world_notes.md, UI-only,
never injected into the translation prompt). This is structured lore data
(magic systems, geography, world law) matched into a chunk's context by
keyword, same pattern as WikiManager.find_entity.

Storage:
- knowledge/world/magic_system/entries.json
- knowledge/world/geography/entries.json
- knowledge/world/law/entries.json
- knowledge/world/lore/entries.json
"""

import json
import logging
from pathlib import Path
from datetime import datetime, timezone

logger = logging.getLogger("novelflow.memory.worldbuilding")


class WorldManager:
    """Manages structured world-building entries for a project."""

    CATEGORIES = ["magic_system", "geography", "law", "lore"]

    def __init__(self, project_root: Path):
        self.project_root = project_root
        self.world_dir = project_root / "knowledge" / "world"
        self._entries: dict[str, dict] = {}  # category -> id -> entry

    # ─── Read ──────────────────────────────────────────────────

    def get_all(self, category: str) -> dict[str, dict]:
        """Get all world entries for a category."""
        self._ensure_loaded(category)
        return dict(self._entries.get(category, {}))

    def get(self, category: str, entry_id: str) -> dict | None:
        """Get a specific world entry."""
        self._ensure_loaded(category)
        return self._entries.get(category, {}).get(entry_id)

    def find_relevant(self, chunk_text: str, max_results: int = 5) -> list[dict]:
        """Find world entries whose name or keywords appear in chunk_text."""
        text_lower = chunk_text.lower()
        results = []
        for category in self.CATEGORIES:
            self._ensure_loaded(category)
            for entry in self._entries.get(category, {}).values():
                terms = [entry.get("name", "")] + (entry.get("keywords") or [])
                if any(term and term.lower() in text_lower for term in terms):
                    results.append(entry)
                    if len(results) >= max_results:
                        return results
        return results

    # ─── Write ─────────────────────────────────────────────────

    def add_entry(
        self,
        category: str,
        name: str,
        description: str = "",
        rules: list[str] | None = None,
        keywords: list[str] | None = None,
    ) -> dict:
        """Add a new world entry."""
        if category not in self.CATEGORIES:
            raise ValueError(f"Invalid category: {category}")

        self._ensure_loaded(category)

        entry_id = name.lower().replace(" ", "_").replace("-", "_")
        base_id = entry_id
        counter = 1
        while entry_id in self._entries.get(category, {}):
            entry_id = f"{base_id}_{counter}"
            counter += 1

        now = datetime.now(timezone.utc).isoformat()
        entry = {
            "id": entry_id,
            "category": category,
            "name": name,
            "description": description,
            "rules": rules or [],
            "keywords": keywords or [],
            "created_at": now,
            "updated_at": now,
        }

        self._entries.setdefault(category, {})[entry_id] = entry
        self._save(category)
        logger.debug(f"World: added '{name}' to {category}")
        return entry

    def update_entry(self, category: str, entry_id: str, **kwargs) -> dict | None:
        """Update an existing world entry."""
        self._ensure_loaded(category)
        entry = self._entries.get(category, {}).get(entry_id)
        if not entry:
            return None
        for key in ("name", "description", "rules", "keywords"):
            if key in kwargs:
                entry[key] = kwargs[key]
        entry["updated_at"] = datetime.now(timezone.utc).isoformat()
        self._save(category)
        return entry

    def delete_entry(self, category: str, entry_id: str) -> bool:
        """Delete a world entry."""
        self._ensure_loaded(category)
        if entry_id in self._entries.get(category, {}):
            del self._entries[category][entry_id]
            self._save(category)
            return True
        return False

    # ─── Internal ─────────────────────────────────────────────

    def _ensure_loaded(self, category: str):
        if category not in self._entries:
            file_path = self.world_dir / category / "entries.json"
            if file_path.exists():
                try:
                    self._entries[category] = json.loads(file_path.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    self._entries[category] = {}
            else:
                self._entries[category] = {}

    def _save(self, category: str):
        file_path = self.world_dir / category / "entries.json"
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(
            json.dumps(self._entries.get(category, {}), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
