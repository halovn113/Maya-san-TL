"""
Consistency Pass - checks translation consistency across chunks.

Two-tier approach:
- Tier 1 (Code): Term consistency - string matching, no AI
- Tier 2 (AI): Pronoun/relationship - mini AI calls for dirty chunks

Only runs on dirty chunks (affected by dictionary/wiki updates).
"""

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

logger = logging.getLogger("novelflow.consistency")


@dataclass
class ConsistencyIssue:
    """A consistency issue found during checking."""
    chunk_id: str
    issue_type: str  # "term" | "naming" | "pronoun" | "relationship"
    severity: str    # "error" | "warning"
    original: str
    expected: str
    actual: str
    suggested_fix: str


class ConsistencyPass:
    """
    Checks translation consistency across chunks.

    v0.2: Two-tier approach
    - Tier 1 (Code): 80% of cases - term consistency by string matching
    - Tier 2 (AI): 20% of cases - pronoun/relationship consistency

    Only checks dirty chunks (affected by recent delta updates).
    """

    def __init__(self, project_root: Path, ai_config=None, target_lang: str | None = None):
        self.project_root = project_root
        self.ai_config = ai_config

        from memory import DictionaryManager, WikiManager
        from translation import TranslationCache
        if target_lang is None:
            try:
                import json
                target_lang = json.loads((project_root / "config.json").read_text(encoding="utf-8")).get("target_lang")
            except (OSError, ValueError):
                pass
        self.dictionary = DictionaryManager(project_root, target_lang=target_lang)
        self.wiki = WikiManager(project_root)
        self.cache = TranslationCache(project_root)

        self._provider = None

    async def run(self, session_id: str, dirty_chunk_ids: list[str]) -> list[ConsistencyIssue]:
        """
        Run consistency check on dirty chunks.

        Args:
            session_id: Session to check
            dirty_chunk_ids: List of chunk IDs to check

        Returns:
            List of ConsistencyIssues found
        """
        from orchestration.session_manager import SessionManager

        sm = SessionManager(self.project_root)
        session = sm.get_session(session_id)
        if not session:
            return []

        translations = sm.get_translated_chunks(session_id)
        chunk_ids = session.get("chunk_ids", [])

        issues = []

        # Get original chunks for source text
        # Note: original chunks would be loaded from session or re-loaded

        # Tier 1: Term consistency (code - fast)
        term_issues = self._check_term_consistency(
            session, translations, chunk_ids
        )
        issues.extend(term_issues)

        # Tier 2: Pronoun/relationship (AI - only for relevant chunks)
        if self.ai_config and dirty_chunk_ids:
            pronoun_issues = await self._check_pronoun_consistency(
                session, translations, chunk_ids, dirty_chunk_ids
            )
            issues.extend(pronoun_issues)

        logger.info(f"ConsistencyPass: found {len(issues)} issues in {len(dirty_chunk_ids)} dirty chunks")
        return issues

    def _check_term_consistency(
        self,
        session: dict,
        translations: dict,
        chunk_ids: list[str],
    ) -> list[ConsistencyIssue]:
        """
        Check term consistency using string matching.
        No AI needed - code only.
        """
        import re
        issues = []
        all_terms = self.dictionary.get_all()

        # Precompile term patterns: Latin/ASCII terms require word boundaries so
        # e.g. "red" never false-matches "tired" / "remembered" / "hundred".
        compiled_terms = []
        for term_id, term in all_terms.items():
            if not term.get("locked", False):
                continue
            source = (term.get("source") or "").strip()
            expected_target = (term.get("target") or "").strip()
            if len(source) < 2 or not expected_target:
                continue
            is_latin = source.isascii() and any(c.isalnum() for c in source)
            pattern = (
                re.compile(rf"(?<![A-Za-z0-9_]){re.escape(source)}(?![A-Za-z0-9_])", re.IGNORECASE)
                if is_latin
                else None
            )
            compiled_terms.append((source, source.lower(), expected_target, expected_target.lower(), pattern))

        if not compiled_terms:
            return issues

        for chunk_id in chunk_ids:
            translated_items = translations.get(chunk_id, [])
            if not translated_items:
                continue

            for item in translated_items:
                source_text = item.get("text", "")
                translated_text = item.get("translation", "")

                if not source_text or not translated_text:
                    continue

                source_lower = source_text.lower()
                translated_lower = translated_text.lower()

                for source, source_l, expected_target, expected_l, pattern in compiled_terms:
                    matched = bool(pattern.search(source_text)) if pattern is not None else (source_l in source_lower)
                    if matched and expected_l not in translated_lower:
                        issues.append(ConsistencyIssue(
                            chunk_id=chunk_id,
                            issue_type="term",
                            severity="warning",
                            original=source_l,
                            expected=expected_target,
                            actual=self._extract_actual_translation(translated_text, source_l),
                            suggested_fix=f"Use '{expected_target}' instead",
                        ))

        return issues

    async def _check_pronoun_consistency(
        self,
        session: dict,
        translations: dict,
        chunk_ids: list[str],
        dirty_chunk_ids: list[str],
    ) -> list[ConsistencyIssue]:
        """
        Check pronoun/relationship consistency using AI.
        Only for dirty chunks with character interactions.
        """
        issues = []

        # For each dirty chunk with character interactions
        for chunk_id in dirty_chunk_ids:
            translated_items = translations.get(chunk_id, [])
            if not translated_items:
                continue

            # Combine text for context
            combined_source = "\n".join(item.get("text", "") for item in translated_items)
            combined_translation = "\n".join(item.get("translation", "") for item in translated_items)

            # Check if chunk has character dialogue (likely pronoun issues)
            has_dialogue = self._has_character_dialogue(combined_source)
            if not has_dialogue:
                continue

            # Get characters mentioned in this chunk
            characters = self._get_chunk_characters(combined_source, chunk_ids)
            if len(characters) < 2:
                continue  # Need at least 2 characters for relationship check

            # Use mini AI call for pronoun consistency
            try:
                pronoun_issues = await self._check_pronoun_with_ai(
                    combined_source,
                    combined_translation,
                    characters,
                    chunk_id,
                )
                issues.extend(pronoun_issues)
            except Exception as e:
                logger.warning(f"Pronoun check failed for chunk {chunk_id}: {e}")

        return issues

    async def _check_pronoun_with_ai(
        self,
        source: str,
        translation: str,
        characters: list[dict],
        chunk_id: str,
    ) -> list[ConsistencyIssue]:
        """
        Use AI to check pronoun consistency in translation.
        Mini call - only for chunks with character interactions.
        """
        # Build prompt
        char_names = ", ".join(c.get("name", "") for c in characters)
        prompt = f"""Check pronoun consistency in this translation:

SOURCE ({len(source)} chars):
{source[:500]}...

TRANSLATION ({len(translation)} chars):
{translation[:500]}...

CHARACTERS: {char_names}

Check ONLY for pronoun inconsistencies where:
- Character A calls Character B differently in translation vs source
- Expected pronouns don't match actual usage

Report issues in format:
ISSUE: char1|char2|expected_pronoun|actual_pronoun|severity

If no issues, respond: OK"""

        try:
            # Use mini AI call with the translator-role provider (thinking OFF to save tokens)
            if self._provider is None:
                from dataclasses import replace
                from director.ai_provider import create_provider_from_role
                rc = self.ai_config.get_role_config("translator")
                if getattr(rc, "enable_thinking", None) is None:
                    try:
                        rc = replace(rc, enable_thinking=False)
                    except TypeError:
                        pass
                self._provider = create_provider_from_role(rc)
            provider = self._provider

            result = await provider.generate(
                system_prompt="You are a consistency checker. Check pronoun usage only.",
                user_prompt=prompt,
                temperature=0.1,
                max_tokens=256,
            )

            issues = []
            for line in result.split("\n"):
                if line.startswith("ISSUE:"):
                    parts = line.split("|")
                    if len(parts) >= 5:
                        issues.append(ConsistencyIssue(
                            chunk_id=chunk_id,
                            issue_type="pronoun",
                            severity=parts[4],
                            original=f"{parts[0]}→{parts[1]}",
                            expected=parts[2],
                            actual=parts[3],
                            suggested_fix=f"Use '{parts[2]}' for {parts[0]}→{parts[1]}",
                        ))

            return issues

        except Exception as e:
            logger.warning(f"AI pronoun check failed: {e}")
            return []

    # ─── Helpers ─────────────────────────────────────────────

    def _has_character_dialogue(self, text: str) -> bool:
        """Check if text contains character dialogue (likely pronoun usage)."""
        # Simple heuristic: dialogue markers
        dialogue_markers = ['"', "'", "—", "–", '"', '"', "'", '"']
        for marker in dialogue_markers:
            if marker in text:
                return True
        return False

    def _get_chunk_characters(self, text: str, chunk_ids: list[str]) -> list[dict]:
        """Get characters mentioned in a chunk."""
        all_chars = self.wiki.get_all("character")
        mentioned = []

        for char_id, char in all_chars.items():
            names = char.get("name_variants", [char.get("name", "")])
            for name in names:
                if name.lower() in text.lower():
                    mentioned.append(char)
                    break

        return mentioned[:5]  # Limit to 5 characters

    def _extract_actual_translation(self, translation_text: str, original_term: str) -> str:
        """Extract what the original term was translated to."""
        # Simple: just return first occurrence
        term_lower = original_term.lower()
        idx = translation_text.lower().find(term_lower)
        if idx == -1:
            return "[not found]"

        # Get surrounding context
        start = max(0, idx - 10)
        end = min(len(translation_text), idx + len(original_term) + 10)
        return translation_text[start:end].strip()

    def apply_fixes(self, session_id: str, issues: list[ConsistencyIssue]) -> dict:
        """
        Apply fixes for term issues the v0.2 way: invalidate the cached translations
        for the affected term and mark the affected chunks dirty so they get
        re-translated with the (now locked/correct) dictionary entry.

        Returns a summary: {invalidated_terms, dirty_chunks}.
        """
        from orchestration.session_manager import SessionManager

        sm = SessionManager(self.project_root)
        invalidated_terms = set()
        dirty_chunks = set()

        for issue in issues:
            if issue.issue_type != "term":
                continue  # Only term issues are auto-fixable via re-translation
            # Invalidate cache entries that used the inconsistent term
            self.cache.invalidate_for_term(issue.original)
            invalidated_terms.add(issue.original)
            dirty_chunks.add(issue.chunk_id)

        if dirty_chunks:
            sm.mark_chunk_dirty(session_id, list(dirty_chunks))

        logger.info(
            f"ConsistencyPass.apply_fixes: invalidated {len(invalidated_terms)} terms, "
            f"marked {len(dirty_chunks)} chunks dirty for re-translation"
        )
        return {
            "invalidated_terms": sorted(invalidated_terms),
            "dirty_chunks": sorted(dirty_chunks),
        }