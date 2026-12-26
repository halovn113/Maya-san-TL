"""
Works Database Manager - local curated knowledge for known works.

Loads pre-built work profiles from works_db/ directory.
When a work is identified (by title, author, or content fingerprint),
its knowledge is injected into the project's dictionary, wiki, and style.

This is ZERO-TOKEN — all data is local JSON, no AI calls needed.

Structure per work file:
{
  "id": "unique_id",
  "titles": ["original title", "english title", "vietnamese title", ...],
  "type": "novel|drama|anime|donghua|manhua",
  "genre": "chinese_palace|xianxia|...",
  "author": "author name",
  "description": "...",
  "characters": [...],    → injected into wiki on match
  "glossary": [...],      → injected into dictionary on match
  "pronoun_rules": {...}, → injected into style on match
  "title_conventions": "surname_title|...",
  "notes": "..."
}
"""

import json
import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger("novelflow.knowledge.works_db")

WORKS_DB_DIR = Path(__file__).parent / "works_db"


class WorksDBManager:
    """
    Manages curated work profiles for known novels, dramas, anime, etc.

    When the user imports a file, bootstrap can identify the work
    and load pre-built knowledge — zero AI tokens needed.
    """

    def __init__(self):
        self._works: list[dict] | None = None

    def _ensure_loaded(self):
        """Load all work files from disk (lazy, cached)."""
        if self._works is not None:
            return

        self._works = []
        if not WORKS_DB_DIR.exists():
            logger.warning(f"Works DB directory not found: {WORKS_DB_DIR}")
            return

        for work_file in sorted(WORKS_DB_DIR.glob("*.json")):
            try:
                data = json.loads(work_file.read_text(encoding="utf-8"))
                data["_file"] = work_file.stem
                self._works.append(data)
            except Exception as e:
                logger.warning(f"Failed to load work file {work_file}: {e}")

        logger.info(f"Loaded {len(self._works)} curated works")

    def identify_work(
        self,
        text: str,
        title_hint: str = "",
        genre: str = "",
    ) -> Optional[dict]:
        """
        Try to match the source text against known works.

        Matching priority:
        1. Exact title match (case-insensitive)
        2. Partial title match
        3. Character name match (if text contains known character names)
        4. Genre + keyword combination

        Returns the matched work dict, or None.
        """
        self._ensure_loaded()

        if not self._works:
            return None

        text_lower = text.lower()
        title_lower = title_hint.lower() if title_hint else ""

        best_match: Optional[dict] = None
        best_score: int = 0

        for work in self._works:
            score = 0

            # 1. Exact title match
            for title in work.get("titles", []):
                title_lower_i = title.lower()
                if title_lower_i == title_lower or title_lower_i in text_lower:
                    score += 50  # Very strong match
                # Partial title match
                elif title_lower and title_lower_i in title_lower:
                    score += 30
                # Title words in text
                elif any(w in text_lower for w in title_lower_i.split() if len(w) > 2):
                    score += 10

            # 2. Character name match (strong signal). Schema-agnostic: read the
            #    source identity + every per-target render, plus legacy name/name_vi.
            for char in work.get("characters", []):
                names = [char.get("source", ""), char.get("name", ""), char.get("name_vi", "")]
                render = char.get("render")
                if isinstance(render, dict):
                    names.extend(str(v) for v in render.values())
                # Count each character at most once, regardless of how many aliases hit.
                if any(n and n.lower() in text_lower for n in names):
                    score += 15

            # 3. Genre match
            work_genre = work.get("genre", "")
            if genre and work_genre and (genre in work_genre or work_genre in genre):
                score += 5

            # 4. Glossary term match (weaker signal)
            for term in work.get("glossary", []):
                source = term.get("source", "").lower()
                if source and source in text_lower:
                    score += 3

            # Minimum threshold 40: a title match (+50) qualifies on its own, otherwise
            # several distinct character names are needed (3 × +15). This avoids injecting
            # a work's curated knowledge into an unrelated story that merely shares the genre
            # and one generic name (e.g. "太子/Thái Tử" appears in almost every palace drama).
            if score > best_score and score >= 40:
                best_match = work
                best_score = score

        return best_match

    def get_work_by_id(self, work_id: str) -> Optional[dict]:
        """Get a work by its ID."""
        self._ensure_loaded()
        for work in self._works:
            if work.get("id") == work_id:
                return work
        return None

    def list_works(self) -> list[dict]:
        """List all available works (id, titles, genre, type)."""
        self._ensure_loaded()
        return [
            {
                "id": w.get("id", ""),
                "titles": w.get("titles", []),
                "genre": w.get("genre", ""),
                "type": w.get("type", ""),
                "author": w.get("author", ""),
            }
            for w in self._works
        ]


# Singleton
_works_db: Optional[WorksDBManager] = None


def get_works_db() -> WorksDBManager:
    """Get the global works DB manager instance."""
    global _works_db
    if _works_db is None:
        _works_db = WorksDBManager()
    return _works_db