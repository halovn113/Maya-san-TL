"""
Style Manager - manages translation style guide.

Structure:
- knowledge/style/default.json

Format:
{
  "genre": "isekai",
  "subgenre": "fantasy_adventure",
  "tone": "adventure",
  "narrative_voice": "third_person_limited",
  "target_language": "vi",
  "source_language": "en",
  "honorific_system": "korean_fantasy",
  "literary_register": "elevated",
  "han_viet_usage": "moderate",
  "dialogue_richness": "high",
  "pronoun_rules": {
    "male_protagonist": {
      "to_romantic_interest": "anh",
      "to_female_friend": "anh",
      "to_enemy": "ta"
    }
  },
  "forbidden_terms": ["bạn", "tôi"],
  "naming_rules": {
    "character_order": "family_then_given",
    "preserve_original": false
  },
  "version": 1
}
"""

import json
import logging
from pathlib import Path
import uuid
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger("novelflow.knowledge.style")


class StyleManager:
    """
    Manages style guide for a project.

    Provides:
    - get_style() - current style dict
    - update_style() - update style fields
    - get_prompt_snippet() - formatted style for translation prompt
    """

    def __init__(self, project_root: Path):
        self.project_root = project_root
        self.style_file = project_root / "knowledge" / "style" / "default.json"
        self._style: dict | None = None

    # ─── Read ──────────────────────────────────────────────────

    def get_style(self) -> dict:
        """Get current style configuration."""
        self._ensure_loaded()
        return dict(self._style)

    def get_for_prompt(self) -> str:
        """
        Get style as formatted string for translation prompt.
        Only includes fields relevant to translation.
        """
        self._ensure_loaded()
        parts = []

        for key, label in (("translation_style", "Translation style"), ("description_style", "Description style"), ("word_choice", "Word choice"), ("dialogue_style", "Dialogue and address"), ("setting_notes", "Setting and background")):
            value = self._style.get(key, "")
            if isinstance(value, str) and value.strip():
                parts.append(f"{label}: {value}")

        # Genre and tone
        genre = self._style.get("genre", "unknown")
        tone = self._style.get("tone", "neutral")
        parts.append(f"Genre: {genre}")
        parts.append(f"Tone: {tone}")

        # Setting type
        setting = self._style.get("setting_type", "other")
        if setting != "other":
            parts.append(f"Setting: {setting}")

        # Honorific system
        honorific = self._style.get("honorific_system", "none")
        parts.append(f"Honorifics: {honorific}")

        # Title convention
        title_conv = self._style.get("title_convention", "preserve")
        if title_conv != "preserve":
            parts.append(f"Title convention: {title_conv}")

        # Pronoun register
        pronoun_reg = self._style.get("pronoun_register", "mixed")
        if pronoun_reg != "mixed":
            parts.append(f"Pronoun register: {pronoun_reg}")

        # Pronoun rules
        pronouns = self._style.get("pronoun_rules", {})
        if pronouns:
            parts.append("Pronoun rules:")
            for context, mapping in pronouns.items():
                for role, pronoun in mapping.items():
                    parts.append(f"  - {context}/{role}: {pronoun}")

        # Forbidden terms
        forbidden = self._style.get("forbidden_terms", [])
        if forbidden:
            parts.append(f"Forbidden terms: {', '.join(forbidden)}")

        # Literary register
        register = self._style.get("literary_register", "")
        if register:
            parts.append(f"Literary register: {register}")

        # Hán Việt usage
        han_viet = self._style.get("han_viet_usage", "")
        if han_viet:
            parts.append(f"Hán Việt usage: {han_viet}")

        # Dialogue richness
        dialogue = self._style.get("dialogue_richness", "")
        if dialogue:
            parts.append(f"Dialogue richness: {dialogue}")

        # Source language
        src_lang = self._style.get("source_language", "")
        if src_lang:
            parts.append(f"Source language: {src_lang}")

        return "\n".join(parts)

    def get_honorific_rule(self) -> str:
        """Get honorific rule for translator prompt."""
        honorific = self._style.get("honorific_system", "preserve")
        if honorific == "none":
            return "no specific honorific system"

        # Map detailed honorific systems to human-readable descriptions
        honorific_descriptions = {
            "chinese_palace": "Chinese palace court: use Sino-Vietnamese court titles (công công, bệ hạ, nương nương, đại nhân). Titles follow surname+title pattern.",
            "chinese_wuxia": "Chinese wuxia: use martial arts conventions (sư phụ, sư huynh, chưởng môn, tiền bối).",
            "japanese": "Japanese: use Japanese honorific conventions (sensei, -san, -sama, -kun).",
            "korean": "Korean: use Korean honorific conventions (đại vương, vương phi, thái giám).",
            "western": "Western: use Western title conventions (ngài, lady, lord).",
            "preserve": "Preserve original honorifics as-is.",
        }
        return honorific_descriptions.get(honorific, honorific)

    # ─── Write ─────────────────────────────────────────────────

    def update_style(self, updates: dict) -> dict:
        """Update style fields. Returns updated style.

        Special merge behavior for list fields:
          - tags: new tags are merged (added to existing), duplicates removed.
          - forbidden_terms: replaced entirely (explicit list).
          - Other fields: replaced entirely.
        """
        self._ensure_loaded()

        # Merge tags instead of replacing
        if "tags" in updates and isinstance(updates["tags"], list):
            existing_tags = set(self._style.get("tags", []))
            new_tags = set(updates["tags"])
            merged = list(existing_tags | new_tags)  # union of sets
            self._style["tags"] = merged
            # Remove 'tags' from updates so it doesn't overwrite below
            del updates["tags"]

        self._style.update(updates)
        self._style["version"] = self._style.get("version", 0) + 1
        self._style["updated_at"] = datetime.now(timezone.utc).isoformat()
        self._save()
        logger.debug(f"Style updated: {list(updates.keys())}")
        return dict(self._style)

    def remove_tag(self, tag: str) -> bool:
        """Remove a specific tag. Returns True if tag existed."""
        self._ensure_loaded()
        tags = self._style.get("tags", [])
        if tag in tags:
            tags.remove(tag)
            self._style["tags"] = tags
            self._style["updated_at"] = datetime.now(timezone.utc).isoformat()
            self._save()
            return True
        return False

    def remove_forbidden_term(self, term: str) -> bool:
        """Remove a specific forbidden term. Returns True if term existed."""
        self._ensure_loaded()
        terms = self._style.get("forbidden_terms", [])
        if term in terms:
            terms.remove(term)
            self._style["forbidden_terms"] = terms
            self._style["updated_at"] = datetime.now(timezone.utc).isoformat()
            self._save()
            return True
        return False

    def set_genre(self, genre: str):
        """Set genre."""
        self.update_style({"genre": genre})

    def set_tone(self, tone: str):
        """Set tone."""
        self.update_style({"tone": tone})

    def add_pronoun_rule(self, context: str, role: str, pronoun: str):
        """Add a pronoun rule."""
        self._ensure_loaded()
        self._style.setdefault("pronoun_rules", {})
        self._style["pronoun_rules"].setdefault(context, {})[role] = pronoun
        self._style["updated_at"] = datetime.now(timezone.utc).isoformat()
        self._save()

    def add_forbidden_term(self, term: str):
        """Add a forbidden term."""
        self._ensure_loaded()
        self._style.setdefault("forbidden_terms", []).append(term)
        self._style["updated_at"] = datetime.now(timezone.utc).isoformat()
        self._save()

    def add_lesson(self, category: str, content: str, source: str = "",
                     scope_lang: str = "", scope_genre: str = "",
                     scope_chapter_from: int = 0, scope_chapter_to: int = 0):
        """Add a learned style lesson (from the Learning module).

        Lessons are stored with scope tags (language pair + genre) so that
        only relevant lessons are injected during translation.
        E.g., a lesson learned from zh→vi wuxia won't be injected when
        translating en→ko sci-fi.

        Args:
            category: lesson type (genre name, "pattern", "honorific handling", etc.)
            content: the lesson text
            source: origin ("learning:{session_id}" or "manual")
            scope_lang: language pair e.g. "zh→vi", "en→ko" (empty = global)
            scope_genre: genre e.g. "wuxia", "palace_drama" (empty = global)
            scope_chapter_from: apply from this chapter (0 = no lower bound)
            scope_chapter_to: apply until this chapter (0 = no upper bound)
        """
        self._ensure_loaded()
        lesson = {
            "id": uuid.uuid4().hex[:12],
            "category": category,
            "content": content,
            "source": source,
            "scope_lang": scope_lang,
            "scope_genre": scope_genre,
            "scope_chapter_from": scope_chapter_from,
            "scope_chapter_to": scope_chapter_to,
            "added_at": datetime.now(timezone.utc).isoformat(),
        }
        self._style.setdefault("learned_lessons", []).append(lesson)
        self._style["updated_at"] = datetime.now(timezone.utc).isoformat()
        self._save()
        logger.debug(f"Style lesson added: [{scope_lang}/{scope_genre}] {content[:60]}...")
        return lesson

    def get_lessons(self, category: str | None = None) -> list[dict]:
        """Get learned lessons, optionally filtered by category."""
        self._ensure_loaded()
        lessons = self._style.get("learned_lessons", [])
        if category is None:
            return list(lessons)
        return [l for l in lessons if l.get("category") == category]

    def remove_lesson(self, lesson_id: str) -> dict | None:
        """Remove a learned lesson by id. Returns removed lesson or None."""
        self._ensure_loaded()
        lessons = self._style.get("learned_lessons", [])
        for i, lesson in enumerate(lessons):
            if lesson.get("id") == lesson_id:
                removed = lessons.pop(i)
                self._style["updated_at"] = datetime.now(timezone.utc).isoformat()
                self._save()
                return removed
        return None
    def get_lessons_for_prompt(self, max_lessons: int = 10,
                               scope_lang: str = "", scope_genre: str = "",
                               current_chapter: int = 0) -> str:
        """Get learned lessons formatted for translation prompt.

        Filters by language pair and genre so only relevant lessons are injected.
        E.g., when translating zh→vi wuxia, only zh→vi + wuxia lessons appear.

        Args:
            max_lessons: maximum number of lessons to include
            scope_lang: filter by language pair (e.g. "zh→vi"). Empty = match all.
            scope_genre: filter by genre (e.g. "wuxia"). Empty = match all.
        """
        self._ensure_loaded()
        lessons = self._style.get("learned_lessons", [])
        if not lessons:
            return ""

        # Filter by scope: include lessons that match OR have no scope (global)
        def matches_scope(lesson: dict) -> bool:
            l_lang = lesson.get("scope_lang", "")
            l_genre = lesson.get("scope_genre", "")

            # Language match: exact OR empty filter
            lang_match = (not scope_lang
                          or l_lang == scope_lang
                          or l_lang == "")

            # Genre match: exact OR genre match OR empty filter
            # Also match if lesson genre is a parent genre (e.g. "chinese" matches "wuxia")
            genre_match = (not scope_genre
                           or l_genre == scope_genre
                           or l_genre == ""
                           or self._is_parent_genre(l_genre, scope_genre))

            # Chapter scope: current_chapter=0 means unknown -> match all
            cf = lesson.get("scope_chapter_from", 0)
            ct = lesson.get("scope_chapter_to", 0)
            chapter_ok = (current_chapter <= 0) or (
                (cf <= 0 or current_chapter >= cf) and
                (ct <= 0 or current_chapter <= ct)
            )

            return lang_match and genre_match and chapter_ok

        relevant = [l for l in lessons if matches_scope(l)]

        if not relevant:
            return ""

        # Take most recent relevant lessons
        recent = relevant[-max_lessons:]

        # Separate conventions from other lessons
        conventions: list[dict] = []
        other: list[dict] = []
        for lesson in recent:
            if lesson.get("category") == "convention":
                conventions.append(lesson)
            else:
                other.append(lesson)

        parts: list[str] = []

        # Conventions first — "MUST follow"
        if conventions:
            parts.append("## Address & Naming Conventions (MUST follow exactly)")
            for lesson in conventions:
                content = lesson.get("content", "")
                scope_tag = ""
                l_lang = lesson.get("scope_lang", "")
                l_genre = lesson.get("scope_genre", "")
                if l_lang or l_genre:
                    scope_tag = f" ({l_lang}/{l_genre})"
                cf = lesson.get("scope_chapter_from", 0)
                ct = lesson.get("scope_chapter_to", 0)
                chapter_tag = ""
                if cf > 0 or ct > 0:
                    ch_from = f"ch.{cf}" if cf > 0 else "ch.1"
                    ch_to = f"ch.{ct}" if ct > 0 else "end"
                    chapter_tag = f" ({ch_from}–{ch_to})"
                parts.append(f"- {content}{scope_tag}{chapter_tag}")

        # Remaining lessons grouped by category
        if other:
            by_category: dict[str, list[str]] = {}
            for lesson in other:
                cat = lesson.get("category", "general")
                content = lesson.get("content", "")
                scope_tag = ""
                l_lang = lesson.get("scope_lang", "")
                l_genre = lesson.get("scope_genre", "")
                if l_lang or l_genre:
                    scope_tag = f" ({l_lang}/{l_genre})"
                by_category.setdefault(cat, []).append(f"- {content}{scope_tag}")

            parts.append("Learned translation patterns (apply these consistently):")
            for cat, items in by_category.items():
                parts.append(f"  [{cat}]")
                parts.extend(f"    {item}" for item in items)

        return "\n".join(parts) if parts else ""

    @staticmethod
    def _is_parent_genre(parent: str, child: str) -> bool:
        """Check if 'parent' is a broader genre that contains 'child'.

        E.g., 'chinese' is parent of 'wuxia', 'palace_drama'.
        """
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

    # ─── Bootstrap ─────────────────────────────────────────────

    def apply_bootstrap(self, style_data: dict):
        """Apply style from bootstrap analysis."""
        self._ensure_loaded()
        self._style.update(style_data)
        self._style["version"] = 1
        self._style["created_at"] = datetime.now(timezone.utc).isoformat()
        self._style["updated_at"] = self._style["created_at"]
        self._save()
        logger.info(f"Style applied from bootstrap: {style_data.get('genre', 'unknown')}")

    # ─── Internal ─────────────────────────────────────────────

    def _ensure_loaded(self):
        """Load style from disk if not cached."""
        if self._style is not None:
            return

        if self.style_file.exists():
            try:
                self._style = json.loads(self.style_file.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                self._style = self._default_style()
        else:
            self._style = self._default_style()

    def _default_style(self) -> dict:
        return {
            "genre": "unknown",
            "subgenre": "",
            "tone": "neutral",
            "narrative_voice": "third_person",
            "target_language": "vi",
            "source_language": "",
            "honorific_system": "preserve",
            "literary_register": "",
            "han_viet_usage": "",
            "dialogue_richness": "",
            "setting_type": "other",
            "title_convention": "preserve",
            "pronoun_register": "mixed",
            "pronoun_rules": {},
            "forbidden_terms": [],
            "naming_rules": {
                "character_order": "original",
                "preserve_original": True,
            },
            "version": 0,
        }

    def _save(self):
        """Persist style to disk."""
        self.style_file.parent.mkdir(parents=True, exist_ok=True)
        self.style_file.write_text(
            json.dumps(self._style, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )