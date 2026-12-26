"""
Director AI Orchestrator — coordinates the full Director AI pipeline.

Workflow:
1. Accept source chunks from import pipeline
2. For each chunk (or batch of chunks):
   a. Extract glossary terms
   b. Identify/extract characters
   c. Generate chapter summary
3. After all chunks processed:
   a. Generate arc/volume summaries
   b. Generate global story summary
   c. Update all memory files
4. Build translator context for each chunk
"""

import asyncio
import json
import logging
from pathlib import Path
from typing import Optional

from director.ai_provider import AiConfig, AiProvider, RoleConfig, create_provider_from_role
from director.glossary import GlossaryExtractor
from director.characters import CharacterExtractor
from director.summaries import SummaryGenerator
from director.memory_manager import MemoryManager
from memory.summary import SummaryManager

logger = logging.getLogger("novelflow.director.orchestrator")


class DirectorOrchestrator:
    """
    Main Director AI orchestrator.

    Coordinates all Director AI tasks: glossary, characters, summaries,
    and builds translator context.
    """

    def __init__(
        self,
        ai_config: AiConfig,
        project_root: Path,
        source_lang: str = "",
        target_lang: str = "vi",
    ):
        self.config = ai_config
        self.root = project_root
        self.source_lang = source_lang
        self.target_lang = target_lang

        # AI provider (use director role config)
        director_config = ai_config.get_role_config("director")
        self.provider: AiProvider = create_provider_from_role(director_config)

        # Sub-components
        self.glossary = GlossaryExtractor(self.provider)
        self.characters = CharacterExtractor(self.provider)
        self.summaries = SummaryGenerator(self.provider)
        self.memory = MemoryManager(project_root)
        self.summary_mgr = SummaryManager(project_root)  # hierarchical summaries

        # State
        self._chapter_summaries: list[dict] = []
        self._glossary_terms: list[dict] = []
        self._character_list: list[dict] = []
        self._errors: list[str] = []

    async def check_connection(self) -> bool:
        """Verify AI backend is reachable."""
        try:
            return await self.provider.check_connection()
        except Exception:
            return False

    async def analyze_chunk(
        self,
        chunk: dict,
        chunk_index: int,
        total_chunks: int,
    ) -> dict:
        """
        Analyze a single translation chunk.

        Performs:
        - Glossary extraction
        - Character detection
        - Summary generation (for first/last chunks)

        Args:
            chunk: Chunk dict from ChunkBuilder
            chunk_index: Index in the chunk list
            total_chunks: Total number of chunks

        Returns:
            {
                "glossary_new": [...],
                "characters_new": [...],
                "summary": {...} or None,
                "context": "compiled translator context string"
            }
        """
        # Collect all text from chunk items
        texts = [item.get("text", "") for item in chunk.get("items", [])]
        combined_text = "\n\n".join(texts)

        results: dict = {
            "glossary_new": [],
            "characters_new": [],
            "summary": None,
            "context": "",
            "errors": [],
        }

        # Run extractions concurrently
        glossary_task = self.glossary.extract_from_text(
            combined_text,
            self.source_lang,
            self.target_lang,
            self._glossary_terms,
        )

        char_task = self.characters.extract_from_text(
            combined_text,
            source=chunk.get("context", {}).get("chapter", f"Chunk {chunk_index + 1}"),
            existing_characters=self._character_list,
            target_lang=self.target_lang,
        )

        glossary_result, char_result = await asyncio.gather(
            glossary_task, char_task,
        )

        glossary_new = glossary_result.get("terms", [])
        if glossary_result.get("error"):
            results["errors"].append(f"Glossary: {glossary_result['error']}")
        if char_result.get("error"):
            results["errors"].append(f"Characters: {char_result['error']}")

        results["glossary_new"] = glossary_new
        results["characters_new"] = char_result.get("characters", [])

        # Merge into accumulated state
        self._glossary_terms = await self.glossary.merge_glossary(
            self._glossary_terms, glossary_new
        )
        self._character_list = self.characters.merge_characters(
            self._character_list, char_result.get("characters", [])
        )

        # Generate summary for first chunk, last chunk, or every N chunks
        is_chapter_end = chunk_index == total_chunks - 1 or (chunk_index + 1) % 5 == 0
        if chunk_index == 0 or is_chapter_end:
            prev_context = ""
            if self._chapter_summaries:
                prev = self._chapter_summaries[-1]
                prev_context = prev.get("summary", "")

            summary = await self.summaries.chapter_summary(
                combined_text,
                source=chunk.get("context", {}).get("chapter", f"Section {chunk_index + 1}"),
                previous_context=prev_context,
                target_lang=self.target_lang,
            )
            self._chapter_summaries.append(summary)
            results["summary"] = summary
            if summary.get("error"):
                results["errors"].append(f"Summary: {summary['error']}")

            # Update session state for translation continuity
            if summary:
                active_chars = summary.get("active_characters", [])
                self.memory.update_session_state(summary, active_chars)

        if results["errors"]:
            self._errors.extend(results["errors"])

        # Save memory after every few chunks
        if chunk_index % 3 == 0 or chunk_index == total_chunks - 1:
            await self._persist_memory()

        # Build translator context for this chunk
        results["context"] = self.memory.build_translator_context(
            chunk.get("context", {}),
        )

        logger.info(
            f"Analyzed chunk {chunk_index + 1}/{total_chunks}: "
            f"+{len(glossary_new)} terms, +{len(results['characters_new'])} chars"
        )

        return results

    async def finalize(self) -> dict:
        """
        Run after all chunks are analyzed.

        Generates:
        - Arc/volume summary (if multiple chapters)
        - Global story summary
        - Final memory files
        """
        results: dict = {
            "glossary_terms": len(self._glossary_terms),
            "characters": len(self._character_list),
            "chapter_summaries": len(self._chapter_summaries),
            "arc_summary": None,
            "global_summary": None,
            "errors": list(self._errors),
        }

        # Arc summary
        if len(self._chapter_summaries) >= 2:
            arc = await self.summaries.arc_summary(
                self._chapter_summaries,
                arc_title="Volume 1",
                target_lang=self.target_lang,
            )
            results["arc_summary"] = arc
            self._arc_summaries = [arc]
            if arc.get("error"):
                results["errors"].append(f"Arc summary: {arc['error']}")

            # Global summary
            global_summary = await self.summaries.global_summary(
                [arc],
                story_title=self.root.name,
                target_lang=self.target_lang,
            )
            results["global_summary"] = global_summary
            self._global_summary = global_summary
            if global_summary.get("error"):
                results["errors"].append(f"Global summary: {global_summary['error']}")

        # Write final memory files
        await self._persist_memory(final=True)

        logger.info(
            f"Director AI finalized: {results['glossary_terms']} terms, "
            f"{results['characters']} characters, "
            f"{results['chapter_summaries']} summaries"
        )

        return results

    async def _persist_memory(self, final: bool = False):
        """Save all accumulated memory to files."""
        # Glossary
        glossary_md = self.glossary.to_markdown(self._glossary_terms)
        self.memory.write_glossary(glossary_md)

        # Characters
        chars_md = self.characters.to_characters_markdown(self._character_list)
        self.memory.write_characters(chars_md)

        # Relationships
        rel_md = self.characters.to_relationship_markdown(self._character_list)
        self.memory.write_relationship(rel_md)

        # Summaries (write on final or periodically)
        if final and self._chapter_summaries:
            summaries_md = self.summaries.to_summaries_markdown(
                self._chapter_summaries,
                getattr(self, "_arc_summaries", []),
                getattr(self, "_global_summary", None),
            )
            self.memory.write_summaries(summaries_md)

            # Write hierarchical summary files (volume + chapter)
            global_sum = getattr(self, "_global_summary", None)
            arc_summaries = getattr(self, "_arc_summaries", [])

            # Volume summary
            if arc_summaries:
                for arc in arc_summaries:
                    self.summary_mgr.add_volume(
                        volume_id=arc.get("title", "vol1").replace(" ", "_"),
                        summary_text=arc.get("summary", ""),
                        arc_name=arc.get("title", ""),
                    )

            # Chapter summaries
            for idx, chapter in enumerate(self._chapter_summaries):
                chapter_id = f"ch_{idx:04d}"
                self.summary_mgr.add_chapter(
                    chapter_id=chapter_id,
                    summary_text=chapter.get("summary", ""),
                    characters=chapter.get("active_characters", []),
                )

            # Write story profile from global summary
            if global_sum:
                self.memory.write_story_profile(global_sum)

            # Write relationship timeline
            timeline_md = self.characters.to_relationship_timeline_markdown(self._character_list)
            self.memory.write_relationship_timeline(timeline_md)

            # Write translation rules (default template, user can edit)
            rules_md = self._default_translation_rules()
            self.memory.write_translation_rules(rules_md)

        logger.debug("Memory files persisted")

    async def close(self):
        """Clean up resources."""
        if hasattr(self.provider, "close"):
            await self.provider.close()

    # ─── Translator Context (for Translation Pipeline) ──────

    def get_translator_context(self, chunk_context: dict = None) -> str:
        """
        Get the current translator context for a chunk.
        Called by the translation pipeline before sending to Translator AI.
        """
        return self.memory.build_translator_context(chunk_context or {})

    def get_glossary_for_prompt(self, max_terms: int = 30) -> str:
        """Get glossary formatted for translator AI prompt."""
        terms = self._glossary_terms[:max_terms]
        if not terms:
            return ""
        lines = ["Key terms:"]
        for t in terms:
            lines.append(f"- {t['term']} → {t.get('translation', '?')}")
        return "\n".join(lines)

    def get_character_voices(self) -> str:
        """Get character speech profiles for translator prompt."""
        chars = self._character_list[:5]
        if not chars:
            return ""
        lines = ["Character speech styles:"]
        for c in chars:
            speech = c.get("speech_style", {})
            if speech:
                lines.append(
                    f"- {c['name']}: {speech.get('politeness', '?')}, "
                    f"{speech.get('emotional_expression', '?')}"
                )
        return "\n".join(lines)

    def _default_translation_rules(self) -> str:
        """Return default translation rules template."""
        return """# Translation Rules

*Auto-generated by Director AI — edit to customize*

## Preserve
- Character names (keep original romanization unless localized)
- Location names
- Attack/skill names (keep in original format)
- Cultural terms with no direct equivalent

## Honorifics
- Japanese: keep san, sama, kun, chan, etc. unless targeting casual audience
- Chinese: localize to appropriate Vietnamese equivalents (ông, bà, etc.)
- Korean: keep terms appropriate to setting

## Style
- Match the narrative voice (literary/casual/formal)
- Preserve emotional tone — don't neutralize intense scenes
- Keep dialogue character-appropriate (short sentences for terse characters, etc.)

## Avoid
- Gen Z slang or modern idioms unless setting warrants it
- Over-localization that breaks immersion
- Adding explanatory context not in original

## Special
- Maintain consistency with previously translated terms (check translation-memory.json)
- Preserve subtitle timing patterns if translating subtitles
"""
