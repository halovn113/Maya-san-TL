"""
Knowledge Compiler - builds context for Translator AI.

CODE ONLY - no AI involved.

This is the core of the v0.2 architecture shift:
- Old: Director AI builds prompts (recursion problem)
- New: Code builds context, Director only extracts deltas

Interface:
  Input: chunk text + chunk_id + project_id
  Output: relevant dictionary, wiki, summary, style, kb snippets

Hard cap: 1500 tokens for relevant_dictionary + relevant_wiki
Priority when over cap:
  1. style_guide (always included)
  2. relevant_dictionary (critical for terminology)
  3. relevant_summary (context coherence)
  4. relevant_wiki (character/location context)
  5. kb_snippets (lowest priority)
"""

import logging
from pathlib import Path
from dataclasses import dataclass
from typing import Optional

from memory.dictionary import DictionaryManager
from memory.wiki import WikiManager
from memory.summary import SummaryManager
from memory.style import StyleManager
from memory.version_tracker import VersionTracker
from memory.timeline import TimelineManager
from memory.research import ResearchManager
from memory.worldbuilding import WorldManager

logger = logging.getLogger("novelflow.knowledge.compiler")

# Approximate token counts (chars / 4 for Vietnamese)
MAX_TOKENS = 1500
STYLE_TOKENS_ESTIMATE = 100  # style snippet is small


@dataclass
class CompilerInput:
    chunk_id: str
    chunk_text: str
    project_id: str


@dataclass
class CompilerOutput:
    relevant_dictionary: list[dict]  # terms appearing in chunk
    relevant_wiki: list[dict]         # entities appearing in chunk
    relevant_summary: str             # most recent chapter/scene summary
    style_guide: str                  # project style
    kb_snippets: list[str]            # from built-in KB
    versions: dict[str, int]          # current knowledge versions
    relevant_timeline: str = ""       # recent story events up to current chapter
    relevant_research: list[dict] = None   # research/reference facts matching chunk
    relevant_world: list[dict] = None      # world-building rules matching chunk

    def __post_init__(self):
        if self.relevant_research is None:
            self.relevant_research = []
        if self.relevant_world is None:
            self.relevant_world = []

    def total_tokens_estimate(self) -> int:
        """Rough token estimate for total output."""
        dict_tokens = len(str(self.relevant_dictionary)) // 4
        wiki_tokens = len(str(self.relevant_wiki)) // 4
        summary_tokens = len(self.relevant_summary) // 4
        style_tokens = len(self.style_guide) // 4
        kb_tokens = len(str(self.kb_snippets)) // 4
        return dict_tokens + wiki_tokens + summary_tokens + style_tokens + kb_tokens


class KnowledgeCompiler:
    """
    CODE ONLY - builds translator context from knowledge files.

    Responsibilities (all code, no AI):
    - glossary lookup (string matching)
    - wiki lookup (entity detection)
    - summary lookup (recent context)
    - style lookup (project style)
    - kb snippets (built-in knowledge)
    """

    def __init__(self, project_root: Path, target_lang: str = "vi", content_type: str = "novel", include_global_learning: bool = True):
        self.include_global_learning = include_global_learning
        self.dictionary = DictionaryManager(project_root, target_lang=target_lang)
        self.wiki = WikiManager(project_root)
        self.summary = SummaryManager(project_root)
        self.style = StyleManager(project_root)
        self.versions = VersionTracker(project_root)
        self.timeline = TimelineManager(project_root)
        self.research = ResearchManager(project_root)
        self.world = WorldManager(project_root)
        self._target_lang = target_lang
        self._content_type = content_type

    def build(self, chunk_text: str, chunk_id: str = "", current_chapter: int = 0) -> CompilerOutput:
        """
        Build context for translating a chunk.
        All code, no AI.
        """
        # 1. Dictionary lookup - find terms in chunk
        relevant_terms = self.dictionary.lookup_terms(chunk_text, max_results=15)

        # 2. Wiki lookup - find entities in chunk
        relevant_entities = self.wiki.find_entity(chunk_text)

        # 3. Summary lookup - get recent chapter context
        recent_summary = self.summary.get_chapter_context(max_chars=600)

        # 4. Style lookup - project style
        style_guide = self.style.get_for_prompt()

        # 5. KB snippets (placeholder - built-in knowledge)
        kb_snippets = self._get_kb_snippets(chunk_text)

        # 6. Get current versions for cache tagging
        current_versions = self.versions.get_versions()

        # Reload mutable memory so Director and user updates are visible in this run.
        self.timeline = TimelineManager(self.timeline.project_root)
        self.world = WorldManager(self.world.project_root)
        # 7. Timeline / research / world - matched deterministically, self-limited
        relevant_timeline = self.timeline.get_recent_context(current_chapter=current_chapter, max_chars=400)
        relevant_research = self.research.find_relevant(chunk_text, max_results=3)
        relevant_world = self.world.find_relevant(chunk_text, max_results=3)

        output = CompilerOutput(
            relevant_dictionary=relevant_terms,
            relevant_wiki=relevant_entities,
            relevant_summary=recent_summary,
            style_guide=style_guide,
            kb_snippets=kb_snippets,
            versions=current_versions,
            relevant_timeline=relevant_timeline,
            relevant_research=relevant_research,
            relevant_world=relevant_world,
        )

        # Apply hard cap if over limit
        output = self._apply_token_cap(output)

        logger.debug(
            f"KnowledgeCompiler: chunk={chunk_id[:12]}, "
            f"terms={len(relevant_terms)}, entities={len(relevant_entities)}, "
            f"tokens≈{output.total_tokens_estimate()}"
        )

        return output

    def build_for_prompt(self, chunk_text: str, chunk_id: str = "",
                           current_chapter: int = 0, *, file_id: str = '', current_chunk: int | None = None,
                           end_chunk: int | None = None) -> tuple[str, dict, CompilerOutput]:
        """
        Build full context string + metadata + raw compiler output for translator prompt.

        Returns:
            (context_string, metadata_dict, compiler_output)
        """
        output = self.build(chunk_text, chunk_id, current_chapter=current_chapter)

        parts = []
        confirmed = ''

        if file_id and current_chunk is not None:
            from knowledge.story_bible import compiled_context
            confirmed = compiled_context(getattr(self, 'story_root', self.style.project_root), file_id, self._target_lang, current_chunk,
                                         end_chunk if end_chunk is not None else current_chunk, chunk_text)
            if confirmed:
                parts.append(confirmed)

        # Style (always first, small)
        if output.style_guide:
            parts.append(f"## Translation Style\n{output.style_guide}")

        # Summary
        if output.relevant_summary:
            parts.append(f"## Previous Context\n{output.relevant_summary}")

        # Compact Scene State Card (~80 tokens, language-agnostic continuity for long novels)
        scene_state = self.summary.format_scene_state()
        if scene_state:
            parts.append(f"## Current Scene State\n{scene_state}")

        # KB snippets
        if output.kb_snippets:
            parts.append(f"## Built-in Knowledge\n" + "\n".join(output.kb_snippets))

        # Hán-Việt register suggestions (English source → elevate formal words).
        # The offline table only holds English literary words, so it self-gates:
        # a non-English chunk simply matches nothing. Gate on en / unknown source.
        try:
            _src = (self.style.get_style().get("source_language", "") or "").lower()
            if _src in ("en", ""):
                from knowledge.han_viet import scan_for_han_viet
                hv = scan_for_han_viet(chunk_text)
                if hv:
                    hv_lines = ["## Hán-Việt Suggestions (optional — elevate register where it fits)"]
                    for word, sugg in list(hv.items())[:8]:
                        hv_lines.append(f'- "{word}" → {"/".join(sugg)}')
                    parts.append("\n".join(hv_lines))
        except Exception:
            pass

        # Global learned knowledge (from past translation projects)
        # Injects relevant terminology and translation patterns scoped by genre+lang
        project_style = self.style.get_style()
        # If the project's source language is unknown (auto-detect projects leave it
        # blank), use an EMPTY scope_lang — the global store treats "" as match-all —
        # instead of "→vi", which is a non-empty string that matches NO stored entry
        # (every learned entry is scoped like "en→vi") and would hide all learning.
        _src = project_style.get('source_language', '') or ''
        scope_lang = f"{_src}→{self._target_lang}" if _src else ""
        scope_genre = project_style.get('genre', '')
        try:
            from knowledge import get_global_learning_manager
            gl_knowledge = get_global_learning_manager().get_relevant(scope_lang, scope_genre) if self.include_global_learning else {}

            gl_parts = []

            # Global learned terms (terms not in project memory)
            if gl_knowledge.get("terms"):
                gl_term_lines = ["## Previously Learned Terms (from other projects)"]
                for term in gl_knowledge["terms"][:10]:
                    src = term.get("source", "")
                    tgt = term.get("target", "")
                    cat = term.get("category", "")
                    conf = term.get("confidence", "medium")
                    tag = f" [{cat}]" if cat else ""
                    tag += f" ({conf})"
                    gl_term_lines.append(f"- {src} → {tgt}{tag}")
                gl_parts.append("\n".join(gl_term_lines))

            # Global learned patterns
            if gl_knowledge.get("patterns"):
                gl_pattern_lines = ["## Learned Translation Patterns (from other works)"]
                for pat in gl_knowledge["patterns"][:5]:
                    sp = pat.get("source_pattern", "")
                    tp = pat.get("target_pattern", "")
                    note = pat.get("note", "")
                    if sp:
                        line = f"- {sp}"
                        if tp:
                            line += f" → {tp}"
                        if note:
                            line += f": {note}"
                        gl_pattern_lines.append(line)
                gl_parts.append("\n".join(gl_pattern_lines))

            # Global learned styles
            if gl_knowledge.get("styles"):
                gl_style_lines = ["## Learned Style Observations (from other works)"]
                for sty in gl_knowledge["styles"][:5]:
                    aspect = sty.get("aspect", "")
                    content = sty.get("content", "")
                    if content:
                        tag = f" [{aspect}]" if aspect else ""
                        gl_style_lines.append(f"- {content}{tag}")
                gl_parts.append("\n".join(gl_style_lines))

            if gl_parts:
                parts.append("\n\n".join(gl_parts))
        except Exception as e:
            logger.debug(f"Failed to load global learning knowledge: {e}")

        # Learned lessons (from the Learning module — patterns extracted from translated works)
        # Filter by current project's language pair and genre
        lessons = self.style.get_lessons_for_prompt(
            scope_lang=scope_lang,
            scope_genre=scope_genre,
            current_chapter=current_chapter,
        )
        if lessons:
            parts.append(lessons)

        if output.relevant_timeline:
            parts.append(f"## Timeline (sự kiện trước đó)\n{output.relevant_timeline}")
        if output.relevant_research:
            lines = [f"- {f['topic']}: {f['note']}" for f in output.relevant_research]
            parts.append("## Research Facts\n" + "\n".join(lines))
        if output.relevant_world:
            lines = [f"- **{e['name']}**: " + "; ".join(e.get('rules') or [e.get('description', '')])
                     for e in output.relevant_world]
            parts.append("## World Rules\n" + "\n".join(lines))

        # Compact Pronoun Matrix for active characters in this chunk (~15 tokens/pair).
        # ponytail: relies on wiki entity relationships/pronouns fields; upgrade to dedicated graph when needed.
        pronoun_lines = self._build_pronoun_matrix(output.relevant_wiki)
        if pronoun_lines:
            parts.append("## Pronoun Matrix (active in this chunk)\n" + "\n".join(pronoun_lines))

        if confirmed:
            parts.append('Context precedence: locked glossary > user-confirmed scoped scene references > '
                         'legacy character/pronoun hints and project conventions > global defaults. '
                         'Unscoped address/pronoun hints are not scene facts; do not override the source.')
        context = "\n\n".join(parts)

        metadata = {
            "dictionary_version": output.versions.get("dictionary", 0),
            "wiki_version": output.versions.get("wiki", 0),
            "style_version": output.versions.get("style", 0),
            "summary_version": output.versions.get("summary", 0),
            "term_count": len(output.relevant_dictionary),
            "entity_count": len(output.relevant_wiki),
            "story_context": confirmed,
        }
        return context, metadata, output

    def _apply_token_cap(self, output: CompilerOutput) -> CompilerOutput:
        """Apply hard cap of MAX_TOKENS on dictionary + wiki."""
        current_tokens = (
            len(str(output.relevant_dictionary)) // 4 +
            len(str(output.relevant_wiki)) // 4
        )

        if current_tokens <= MAX_TOKENS:
            return output

        # Need to trim - reduce wiki first (lower priority)
        target_tokens = MAX_TOKENS

        # Try trimming wiki to 3 entities
        trimmed_wiki = output.relevant_wiki[:3]
        wiki_tokens = len(str(trimmed_wiki)) // 4
        dict_tokens = len(str(output.relevant_dictionary)) // 4

        if wiki_tokens + dict_tokens <= target_tokens:
            output.relevant_wiki = trimmed_wiki
            return output

        # Still over - trim dictionary
        trimmed_dict = output.relevant_dictionary[:10]
        dict_tokens = len(str(trimmed_dict)) // 4

        if dict_tokens <= target_tokens:
            output.relevant_dictionary = trimmed_dict
            output.relevant_wiki = []
            return output

        # Last resort - just truncate dictionary
        trimmed_dict = output.relevant_dictionary[:5]
        output.relevant_dictionary = trimmed_dict
        output.relevant_wiki = []
        logger.warning(f"KnowledgeCompiler: forced truncation, terms={len(trimmed_dict)}")

        return output

    def _get_kb_snippets(self, chunk_text: str) -> list[str]:
        """
        Get relevant built-in knowledge base snippets.

        Matches KB entries by:
        1. Genre match (from project style)
        2. Keyword match (from chunk text)
        3. Target language universal rules (e.g. Vietnamese pronouns)
        """
        from knowledge.kb_manager import get_kb_manager

        kb = get_kb_manager()

        # Get genre from project style
        genre = self.style.get_style().get("genre", "")

        # Get target language from compiler's state
        # (fall back to "vi" as default)
        target_lang = getattr(self, "_target_lang", "vi")

        return kb.get_snippets(
            chunk_text=chunk_text,
            genre=genre,
            target_lang=target_lang,
            content_type=getattr(self, "_content_type", "novel"),
            max_snippets=3,
            max_chars=800,
        )

    @staticmethod
    def _build_pronoun_matrix(entities: list[dict], max_pairs: int = 8) -> list[str]:
        """Extract compact speaker→listener pronoun pairs for characters active in the chunk."""
        lines: list[str] = []
        seen: set[str] = set()
        for ent in entities or []:
            name = (ent.get("name") or "").strip()
            if not name:
                continue
            rels = ent.get("relationships") or ent.get("relations") or []
            if isinstance(rels, list):
                for rel in rels:
                    if not isinstance(rel, dict):
                        continue
                    target = (rel.get("target") or rel.get("to") or rel.get("character") or "").strip()
                    p_self = (rel.get("pronoun_self") or rel.get("self") or "").strip()
                    p_other = (rel.get("pronoun_other") or rel.get("other") or "").strip()
                    addr = (rel.get("address") or "").strip()
                    pair = f"{p_self} / {p_other}" if (p_self and p_other) else (addr or p_self or p_other)
                    if target and pair:
                        line = f"- {name} → {target}: {pair}"
                        if line not in seen:
                            seen.add(line)
                            lines.append(line)
                            if len(lines) >= max_pairs:
                                return lines
            pron = ent.get("pronouns")
            if isinstance(pron, dict):
                p_self = (pron.get("self") or "").strip()
                p_other = (pron.get("other") or "").strip()
                pair = f"{p_self} / {p_other}" if (p_self and p_other) else (p_self or p_other)
                if pair:
                    line = f"- {name}: {pair}"
                    if line not in seen:
                        seen.add(line)
                        lines.append(line)
                        if len(lines) >= max_pairs:
                            return lines
        return lines

    def get_versions_for_cache(self) -> dict[str, int]:
        """Get current knowledge versions for cache tagging."""
        return self.versions.get_versions()
