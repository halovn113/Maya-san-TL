"""
Wiki Manager - manages project wiki (characters, locations, factions).

Structure:
- knowledge/wiki/character/entries.json
- knowledge/wiki/location/entries.json
- knowledge/wiki/faction/entries.json
- knowledge/wiki/_meta.json

Entry format:
{
  "id": "juhwan",
  "name": "Kim Joo-hwan",
  "name_variants": ["Juhwan", "Joo-hwan", "주환"],
  "gender": "male",
  "role": "protagonist",
  "description": "...",
  "relationships": [
    {"with": "lizzy", "type": "romantic", "note": "protective"}
  ],
  "speech_pattern": "casual_korean",
  "voice_profile": "lạnh lùng, nói trống không",
  "self_term": "ta",
  "address_default": "ngươi",
  "added_at": "2026-05-31T...",
  "source_chunks": ["chunk_abc123"]
}
"""

import json
import logging
import uuid
from pathlib import Path
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger("novelflow.knowledge.wiki")


class WikiManager:
    """
    Manages wiki entries: characters, locations, factions.

    Provides:
    - add_entry, update_entry, delete_entry
    - lookup_entities(text) - find entities in text
    - get_all(category) - all entries in category
    - import_from_bootstrap() - initial entries
    """

    CATEGORIES = ["character", "location", "faction"]

    def __init__(self, project_root: Path):
        self.project_root = project_root
        self.wiki_dir = project_root / "knowledge" / "wiki"
        self._entries: dict[str, dict] = {}  # category -> id -> entry
        self._meta: dict | None = None

    # ─── Read ──────────────────────────────────────────────────

    def get_all(self, category: str) -> dict[str, dict]:
        """Get all wiki entries for a category."""
        self._ensure_loaded(category)
        return dict(self._entries.get(category, {}))

    def get(self, category: str, entity_id: str) -> dict | None:
        """Get a specific wiki entry."""
        self._ensure_loaded(category)
        return self._entries.get(category, {}).get(entity_id)

    def find_entity(self, text: str, category: str | None = None) -> list[dict]:
        """
        Find wiki entities appearing in text.
        Matches by name or name_variants.
        """
        results = []
        categories = [category] if category else self.CATEGORIES

        for cat in categories:
            self._ensure_loaded(cat)
            for entry in self._entries.get(cat, {}).values():
                names = entry.get("name_variants", [entry.get("name", "")])
                for name in names:
                    if name.lower() in text.lower():
                        results.append(entry)
                        break

        return results

    def get_character(self, entity_id: str) -> dict | None:
        """Get a character entry."""
        return self.get("character", entity_id)

    def get_characters_with_relationship(self, entity_id: str) -> list[dict]:
        """Get all characters that have relationship with entity_id."""
        self._ensure_loaded("character")
        related = []
        for entry in self._entries.get("character", {}).values():
            for rel in entry.get("relationships", []):
                if rel.get("with") == entity_id:
                    related.append(entry)
                    break
        return related

    # ─── Write ─────────────────────────────────────────────────

    def add_entry(
        self,
        category: str,
        name: str,
        name_variants: list[str] | None = None,
        gender: str = "",
        role: str = "",
        description: str = "",
        relationships: list[dict] | None = None,
        speech_pattern: str = "",
        voice_profile: str = "",
        self_term: str = "",
        address_default: str = "",
        source_chunk: str = "",
        extra: dict | None = None,
    ) -> dict:
        """Add a new wiki entry."""
        if category not in self.CATEGORIES:
            raise ValueError(f"Invalid category: {category}")

        self._ensure_loaded(category)

        # Check if entity already exists
        existing = self._find_by_name(name, category)
        if existing:
            logger.warning(f"Wiki entry '{name}' already exists in {category}")
            return existing

        entity_id = name.lower().replace(" ", "_").replace("-", "_")
        # Ensure unique ID
        base_id = entity_id
        counter = 1
        while entity_id in self._entries.get(category, {}):
            entity_id = f"{base_id}_{counter}"
            counter += 1

        now = datetime.now(timezone.utc).isoformat()

        entry = {
            "id": entity_id,
            "name": name,
            "name_variants": name_variants or [name],
            "gender": gender,
            "role": role,
            "description": description,
            "relationships": relationships or [],
            "speech_pattern": speech_pattern,
            "voice_profile": voice_profile,
            "self_term": self_term,
            "address_default": address_default,
            "added_at": now,
            "updated_at": now,
            "source_chunks": [source_chunk] if source_chunk else [],
        }

        if extra:
            entry.update(extra)

        self._entries.setdefault(category, {})[entity_id] = entry
        self._save(category)
        logger.debug(f"Wiki: added '{name}' to {category}")
        return entry

    def update_entry(
        self,
        category: str,
        entity_id: str,
        name: str | None = None,
        name_variants: list[str] | None = None,
        gender: str | None = None,
        role: str | None = None,
        description: str | None = None,
        relationships: list[dict] | None = None,
        speech_pattern: str | None = None,
        voice_profile: str | None = None,
        self_term: str | None = None,
        address_default: str | None = None,
        source_chunk: str | None = None,
    ) -> dict | None:
        """Update an existing wiki entry."""
        self._ensure_loaded(category)
        if entity_id not in self._entries.get(category, {}):
            return None

        entry = self._entries[category][entity_id]
        if name is not None:
            entry["name"] = name
        if name_variants is not None:
            entry["name_variants"] = name_variants
        if gender is not None:
            entry["gender"] = gender
        if role is not None:
            entry["role"] = role
        if description is not None:
            entry["description"] = description
        if relationships is not None:
            entry["relationships"] = relationships
        if speech_pattern is not None:
            entry["speech_pattern"] = speech_pattern
        if voice_profile is not None:
            entry["voice_profile"] = voice_profile
        if self_term is not None:
            entry["self_term"] = self_term
        if address_default is not None:
            entry["address_default"] = address_default
        if source_chunk is not None and source_chunk not in entry.get("source_chunks", []):
            entry.setdefault("source_chunks", []).append(source_chunk)

        entry["updated_at"] = datetime.now(timezone.utc).isoformat()
        self._save(category)
        return entry

    def add_relationship(
        self,
        category: str,
        entity_id: str,
        with_entity: str,
        rel_type: str,
        note: str = "",
    ) -> dict | None:
        """Add a relationship to an entity."""
        self._ensure_loaded(category)
        if entity_id not in self._entries.get(category, {}):
            return None

        entry = self._entries[category][entity_id]
        relationships = entry.get("relationships", [])

        # Check if relationship already exists
        for rel in relationships:
            if rel.get("with") == with_entity:
                rel["type"] = rel_type
                rel["note"] = note
                break
        else:
            relationships.append({"with": with_entity, "type": rel_type, "note": note})

        entry["relationships"] = relationships
        entry["updated_at"] = datetime.now(timezone.utc).isoformat()
        self._save(category)
        return entry

    def remove_relationship(
        self,
        category: str,
        entity_id: str,
        with_entity: str,
    ) -> dict | None:
        """Remove a relationship from an entity."""
        self._ensure_loaded(category)
        if entity_id not in self._entries.get(category, {}):
            return None

        entry = self._entries[category][entity_id]
        relationships = entry.get("relationships", [])
        entry["relationships"] = [r for r in relationships if r.get("with") != with_entity]
        entry["updated_at"] = datetime.now(timezone.utc).isoformat()
        self._save(category)
        return entry

    def delete_entry(self, category: str, entity_id: str) -> bool:
        """Delete a wiki entry."""
        self._ensure_loaded(category)
        if entity_id in self._entries.get(category, {}):
            del self._entries[category][entity_id]
            self._save(category)
            return True
        return False

    # ─── Import/Export ─────────────────────────────────────────

    def import_from_bootstrap(self, data: dict, origin: str = "ai_bootstrap") -> dict[str, int]:
        """
        Import wiki entries from bootstrap data.
        Returns count per category.

        origin: provenance tag stored on each entry ("ai_bootstrap" | "curated" | ...).
        """
        counts = {}
        for category in self.CATEGORIES:
            entries = data.get(category, [])
            count = 0
            for entry_data in entries:
                self.add_entry(
                    category=category,
                    name=entry_data.get("name", ""),
                    name_variants=entry_data.get("name_variants"),
                    gender=entry_data.get("gender", ""),
                    role=entry_data.get("role", ""),
                    description=entry_data.get("description", ""),
                    speech_pattern=entry_data.get("speech_pattern", ""),
                    voice_profile=entry_data.get("voice_profile", ""),
                    self_term=entry_data.get("self_term", ""),
                    address_default=entry_data.get("address_default", ""),
                    relationships=entry_data.get("relationships", []),
                    extra={"origin": origin},
                )
                count += 1
            counts[category] = count
        return counts

    def export_category(self, category: str) -> list[dict]:
        """Export all entries in a category as list."""
        self._ensure_loaded(category)
        return list(self._entries.get(category, {}).values())

    # ─── Internal ─────────────────────────────────────────────

    def _ensure_loaded(self, category: str):
        """Load entries for a category from disk."""
        if category not in self._entries:
            file_path = self.wiki_dir / category / "entries.json"
            if file_path.exists():
                try:
                    self._entries[category] = json.loads(file_path.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    self._entries[category] = {}
            else:
                self._entries[category] = {}

    def _find_by_name(self, name: str, category: str) -> dict | None:
        """Find entry by name (exact or variant match)."""
        self._ensure_loaded(category)
        name_lower = name.lower()
        for entry in self._entries.get(category, {}).values():
            if entry.get("name", "").lower() == name_lower:
                return entry
            if name_lower in [n.lower() for n in entry.get("name_variants", [])]:
                return entry
        return None

    def _save(self, category: str):
        """Persist category entries to disk."""
        file_path = self.wiki_dir / category / "entries.json"
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(
            json.dumps(self._entries.get(category, {}), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
