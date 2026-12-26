"""
Knowledge Base Manager - built-in translation knowledge.

Loads genre-specific KB files from kb/ directory and provides
relevant snippets based on genre and chunk content.

KB structure per file:
{
  "name": "Human-readable name",
  "genre_match": ["genre1", "genre2"],   // matched against project style.genre
  "keywords": ["keyword1", ...],          // matched against chunk text
  "title_conventions": { ... },
  "pronoun_map": { ... },
  "common_terms": { ... }
}

The KB is CODE - no AI involved. Pure string matching and JSON lookup.
"""

import json
import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger("novelflow.knowledge.kb")

# KB directory
KB_DIR = Path(__file__).parent / "kb"


class KnowledgeBaseManager:
    """
    Manages built-in translation knowledge base.

    Loads KB files once (lazy) and provides relevant snippets
    based on genre and chunk text content.
    """

    def __init__(self):
        self._kb_files: list[dict] | None = None

    def _ensure_loaded(self):
        """Load all KB files from disk (lazy, cached)."""
        if self._kb_files is not None:
            return

        self._kb_files = []
        if not KB_DIR.exists():
            logger.warning(f"KB directory not found: {KB_DIR}")
            return

        for kb_file in sorted(KB_DIR.glob("*.json")):
            try:
                data = json.loads(kb_file.read_text(encoding="utf-8"))
                data["_file"] = kb_file.stem
                self._kb_files.append(data)
            except Exception as e:
                logger.warning(f"Failed to load KB file {kb_file}: {e}")

        logger.info(f"Loaded {len(self._kb_files)} KB files")

    def get_snippets(
        self,
        chunk_text: str,
        genre: str = "",
        target_lang: str = "vi",
        content_type: str = "novel",
        max_snippets: int = 3,
        max_chars: int = 1500,
    ) -> list[str]:
        """
        Get relevant KB snippets for a chunk.

        Matching priority:
        1. Content type match (subtitle/drama rules)
        2. Genre match (project style.genre matches KB genre_match)
        3. Keyword match (chunk text contains KB keywords)
        4. Target language universal rules (e.g. Vietnamese pronouns)

        Returns list of formatted snippet strings, capped by max_chars total.
        """
        self._ensure_loaded()

        if not self._kb_files:
            return []

        scored: list[tuple[int, dict]] = []  # (score, kb_data)

        chunk_lower = chunk_text.lower()

        for kb in self._kb_files:
            score = 0

            # 0. Content type match (subtitle rules always apply for subtitle content)
            applies_to_content = kb.get("applies_to_content_type", [])
            if applies_to_content and content_type in applies_to_content:
                score += 15  # Highest priority for content type

            # 1. Genre match (highest priority for genre-specific rules)
            genre_matches = kb.get("genre_match", [])
            if genre_matches and genre:
                # Exact match
                if genre in genre_matches:
                    score += 10
                # Partial match (e.g. "chinese_palace" matches "historical")
                for gm in genre_matches:
                    if gm in genre or genre in gm:
                        score += 7
                        break

            # 2. Keyword match
            keywords = kb.get("keywords", [])
            keyword_hits = sum(1 for kw in keywords if kw.lower() in chunk_lower)
            if keyword_hits > 0:
                score += min(keyword_hits * 2, 10)  # cap at +10

            # 3. Universal language rules (always relevant for target lang)
            applies_to = kb.get("applies_to_target_lang", [])
            if target_lang in applies_to:
                score += 3

            if score > 0:
                scored.append((score, kb))

        # Sort by score descending
        scored.sort(key=lambda x: x[0], reverse=True)

        # Format snippets up to limits
        snippets = []
        total_chars = 0

        for _, kb in scored[:max_snippets]:
            snippet = self._format_snippet(kb, target_lang)
            if not snippet:
                continue
            if total_chars + len(snippet) <= max_chars:
                snippets.append(snippet)
                total_chars += len(snippet)
            else:
                # Truncate to fit
                remaining = max_chars - total_chars
                if remaining > 100:
                    snippets.append(snippet[:remaining] + "...")
                break

        return snippets

    def _format_snippet(self, kb: dict, target_lang: str = "vi") -> str:
        """
        Format a KB entry into a concise prompt snippet for the given target language.

        A+B schema: rendering blocks live under kb["render"][target_lang]. Falls back to
        the "vi" render, then to the legacy flat shape (rendering keys at the top level)
        so older KB files keep working.
        """
        parts = []
        name = kb.get("name", "Unknown genre")
        parts.append(f"[{name}]")

        # Resolve the rendering block for THIS target only — no cross-language fallback.
        # If a target has no render block, contribute nothing (let the translator render
        # natively) rather than leak another language's conventions into the prompt.
        if isinstance(kb.get("render"), dict):
            block = kb["render"].get(target_lang) or {}
        elif target_lang == "vi":
            block = kb  # legacy flat shape is implicitly Vietnamese data
        else:
            block = {}

        # Title conventions (most important for translation)
        tc = block.get("title_conventions", {})
        if tc:
            desc = tc.get("description", "")
            if desc:
                parts.append(desc)
            rules = tc.get("rules", [])
            if rules:
                parts.append("Title rules:")
                for rule in rules[:8]:  # cap at 8 rules
                    parts.append(f"  - {rule}")

        # Common terms (compact format)
        terms = block.get("common_terms", {})
        if terms:
            term_lines = [f"{k} → {v}" for k, v in list(terms.items())[:10]]
            parts.append("Common terms: " + " | ".join(term_lines))

        # Pronoun map (compact, only most relevant)
        pronouns = block.get("pronoun_map", {})
        if pronouns:
            pronoun_lines = [f"{k} → {v}" for k, v in list(pronouns.items())[:6]]
            parts.append("Pronouns: " + " | ".join(pronoun_lines))

        # Vietnamese-specific pronoun rules
        pr = block.get("pronoun_rules", {})
        if pr:
            desc = pr.get("description", "")
            if desc:
                parts.append(desc)
            hierarchy = pr.get("hierarchy", [])
            if hierarchy:
                parts.append("Pronoun hierarchy: " + " | ".join(hierarchy[:8]))

        # Subtitle-specific rules (for SRT/ASS/VTT content)
        sub_rules = block.get("subtitle_rules", {})
        if sub_rules:
            parts.append(f"Max {sub_rules.get('max_lines', 2)} lines, {sub_rules.get('max_chars_per_line', 42)} chars/line")
            note = sub_rules.get("conciseness", "")
            if note:
                parts.append(note)

        # Only the "[name]" header and no actual rules → not worth a snippet slot.
        if len(parts) <= 1:
            return ""
        return "\n".join(parts)


# Singleton
_kb_manager: Optional[KnowledgeBaseManager] = None


def get_kb_manager() -> KnowledgeBaseManager:
    """Get the global KB manager instance."""
    global _kb_manager
    if _kb_manager is None:
        _kb_manager = KnowledgeBaseManager()
    return _kb_manager