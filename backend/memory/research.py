"""
Research Manager - manages historical/scientific/cultural reference facts.

Used for translation accuracy on stories with real-world historical or
scientific elements. Facts are matched into a chunk's context by keyword,
same pattern as WikiManager.find_entity — never dumped in full.

Storage: <project>/knowledge/research.json
"""

import json
import logging
import uuid
from pathlib import Path
from datetime import datetime, timezone

logger = logging.getLogger("novelflow.memory.research")

CATEGORIES = ["historical", "scientific", "cultural", "general"]


class ResearchManager:
    """Manages research/reference facts for a project."""

    def __init__(self, project_root: Path):
        self.project_root = project_root
        self.research_file = project_root / "knowledge" / "research.json"
        self._facts: dict[str, dict] | None = None

    # ─── CRUD ──────────────────────────────────────────────────

    def add_fact(
        self,
        topic: str,
        note: str,
        keywords: list[str] | None = None,
        category: str = "general",
    ) -> dict:
        """Add a new research fact. Returns the created fact."""
        self._ensure_loaded()
        fact_id = uuid.uuid4().hex[:12]
        now = datetime.now(timezone.utc).isoformat()
        fact = {
            "id": fact_id,
            "topic": topic,
            "note": note,
            "keywords": keywords or [topic],
            "category": category if category in CATEGORIES else "general",
            "created_at": now,
            "updated_at": now,
        }
        self._facts[fact_id] = fact
        self._save()
        logger.debug(f"Research: added fact '{topic}' ({category})")
        return fact

    def get(self, fact_id: str) -> dict | None:
        """Get a fact by ID."""
        self._ensure_loaded()
        return self._facts.get(fact_id)

    def list_all(self) -> list[dict]:
        """List all facts."""
        self._ensure_loaded()
        return list(self._facts.values())

    def update_fact(self, fact_id: str, **kwargs) -> dict | None:
        """Update a fact. Returns updated fact or None."""
        self._ensure_loaded()
        fact = self._facts.get(fact_id)
        if not fact:
            return None
        for key in ("topic", "note", "keywords", "category"):
            if key in kwargs:
                fact[key] = kwargs[key]
        fact["updated_at"] = datetime.now(timezone.utc).isoformat()
        self._save()
        return fact

    def delete_fact(self, fact_id: str) -> bool:
        """Delete a fact. Returns True if it existed."""
        self._ensure_loaded()
        if fact_id in self._facts:
            del self._facts[fact_id]
            self._save()
            return True
        return False

    # ─── Lookup ─────────────────────────────────────────────────

    def find_relevant(self, chunk_text: str, max_results: int = 5) -> list[dict]:
        """Find facts whose topic or keywords appear in chunk_text."""
        self._ensure_loaded()
        text_lower = chunk_text.lower()
        results = []
        for fact in self._facts.values():
            terms = fact.get("keywords") or [fact.get("topic", "")]
            if any(term.lower() in text_lower for term in terms if term):
                results.append(fact)
                if len(results) >= max_results:
                    break
        return results

    # ─── Internal ───────────────────────────────────────────────

    def _ensure_loaded(self):
        if self._facts is not None:
            return
        if self.research_file.exists():
            try:
                self._facts = json.loads(self.research_file.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                self._facts = {}
        else:
            self._facts = {}

    def _save(self):
        self.research_file.parent.mkdir(parents=True, exist_ok=True)
        self.research_file.write_text(
            json.dumps(self._facts, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
