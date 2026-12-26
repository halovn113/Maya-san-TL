"""
Summaries generation for Director AI.

All outputs should follow the project's target language so downstream
translation context stays aligned with the requested output language.
"""

import json
import logging
import re

logger = logging.getLogger("novelflow.director.summaries")

SUMMARY_SYSTEM_PROMPT = """You are a literary analyst for translation purposes.

CRITICAL: Write ALL output in target language: {target_lang}

Create a summary for translation continuity:
1. Key events and plot progression
2. Active characters and current state
3. Important dialogue or revelations
4. Emotional tone and atmosphere
5. Foreshadowing or setup

Be concise but thorough."""

CHAPTER_SUMMARY_PROMPT = """Write a chapter summary for translation continuity.

Target language: {target_lang}
Source: {source}
Previous context: {previous_context}

Text:
{text}

Output valid JSON in {target_lang}:
{{"title": "...", "summary": "...", "key_events": [...], "active_characters": [...], "new_terms": [...], "emotional_tone": "...", "foreshadowing": "..."}}"""

ARC_SUMMARY_PROMPT = """Create an arc/volume summary from chapter summaries.

Target language: {target_lang}
Chapters:
{chapter_summaries}

Output valid JSON in {target_lang}:
{{"title": "...", "summary": "...", "major_events": [...], "character_development": {{...}}, "themes": [...], "unresolved_threads": [...]}}"""

GLOBAL_SUMMARY_PROMPT = """Create a GLOBAL story summary.

Title: {story_title}
Target language: {target_lang}
Arcs:
{arc_summaries}

Output valid JSON in {target_lang}:
{{"title": "...", "genre": ["genre"], "themes": ["theme"], "overall_tone": "atmosphere", "summary": "bird-eye overview", "target_demographic": "shounen | seinen | etc", "writing_style": "literary | casual | etc", "dialogue_style": "formal | casual | etc", "localization_level": "keep honorifics | localize all", "violence_level": "low | medium | high", "humor_style": "dry | comedic | dramatic | etc", "atmosphere": "dark | light | oppressive | etc", "narrative_voice": "description"}}"""


class SummaryGenerator:
    def __init__(self, ai_provider):
        self.ai = ai_provider

    async def chapter_summary(
        self,
        text: str,
        source: str = "Chapter 1",
        previous_context: str = "",
        target_lang: str = "vi",
    ) -> dict:
        prompt = CHAPTER_SUMMARY_PROMPT.format(
            source=source,
            target_lang=target_lang,
            previous_context=previous_context or "(first chapter)",
            text=text[:8000],
        )
        try:
            response = await self.ai.generate(
                SUMMARY_SYSTEM_PROMPT.format(target_lang=target_lang),
                prompt,
                temperature=0.3,
            )
            return _parse_json(
                response,
                {
                    "title": source,
                    "summary": response[:500] if response else "",
                    "key_events": [],
                    "active_characters": [],
                    "new_terms": [],
                    "emotional_tone": "neutral",
                    "foreshadowing": None,
                },
            )
        except Exception as e:
            logger.error(f"Chapter summary failed: {e}")
            return {"title": source, "summary": f"[Failed: {e}]", "error": str(e)}

    async def arc_summary(
        self,
        chapter_summaries: list[dict],
        arc_title: str = "Volume 1",
        target_lang: str = "vi",
    ) -> dict:
        formatted = [
            f"**{s.get('title', '?')}**: {s.get('summary', '')[:300]}"
            for s in chapter_summaries
        ]
        prompt = ARC_SUMMARY_PROMPT.format(
            target_lang=target_lang,
            chapter_summaries="\n".join(formatted),
        )
        try:
            response = await self.ai.generate(
                SUMMARY_SYSTEM_PROMPT.format(target_lang=target_lang),
                prompt,
                temperature=0.3,
                max_tokens=1500,
            )
            return _parse_json(
                response,
                {
                    "title": arc_title,
                    "summary": response[:500] if response else "",
                    "major_events": [],
                    "character_development": {},
                    "themes": [],
                    "unresolved_threads": [],
                },
            )
        except Exception as e:
            logger.error(f"Arc summary failed: {e}")
            return {"title": arc_title, "summary": f"[Failed: {e}]", "error": str(e)}

    async def global_summary(
        self,
        arc_summaries: list[dict],
        story_title: str = "Untitled",
        target_lang: str = "vi",
    ) -> dict:
        formatted: list[str] = []
        for summary in arc_summaries:
            formatted.append(f"**{summary.get('title', '?')}**: {summary.get('summary', '')[:200]}")
            if summary.get("themes"):
                formatted.append(f"  Themes: {', '.join(summary['themes'])}")

        prompt = GLOBAL_SUMMARY_PROMPT.format(
            story_title=story_title,
            target_lang=target_lang,
            arc_summaries="\n".join(formatted),
        )
        try:
            response = await self.ai.generate(
                SUMMARY_SYSTEM_PROMPT.format(target_lang=target_lang),
                prompt,
                temperature=0.4,
                max_tokens=1500,
            )
            return _parse_json(
                response,
                {"title": story_title, "summary": response[:500] if response else ""},
            )
        except Exception as e:
            logger.error(f"Global summary failed: {e}")
            return {"title": story_title, "summary": f"[Failed: {e}]", "error": str(e)}

    def to_summaries_markdown(
        self,
        chapters: list[dict],
        arcs: list[dict],
        global_summary: dict | None = None,
    ) -> str:
        lines = ["# Story Summaries\n", "*Auto-generated by Director AI*\n"]
        if global_summary:
            lines.append("\n## Global Overview\n")
            lines.append(f"**Genre**: {', '.join(global_summary.get('genre', ['?']))}")
            lines.append(f"**Tone**: {global_summary.get('overall_tone', '?')}")
            lines.append(f"**Style**: {global_summary.get('writing_style', '?')}")
            lines.append(f"\n{global_summary.get('summary', '')}")
        if arcs:
            lines.append("\n## Arc Summaries\n")
            for arc in arcs:
                lines.append(f"\n### {arc.get('title', '?')}\n{arc.get('summary', '')}")
        if chapters:
            lines.append("\n## Chapter Summaries\n")
            for chapter in chapters:
                lines.append(
                    f"\n### {chapter.get('title', '?')}\n*Tone: {chapter.get('emotional_tone', '?')}*\n{chapter.get('summary', '')}"
                )
                if chapter.get("key_events"):
                    lines.append("\n**Key Events:**")
                    for event in chapter["key_events"]:
                        lines.append(f"- {event}")
        return "\n".join(lines)


def _parse_json(response: str, default: dict) -> dict:
    match = re.search(r'\{[\s\S]*\}', response)
    if not match:
        return default
    try:
        return json.loads(match.group())
    except json.JSONDecodeError:
        return default
