"""
Memory Manager — coordinates memory layers for context injection.

Memory layers (from PRODUCT_DOCUMENT.md):
- Global: glossary.md, characters.md, world.md, relationships.md, summaries.md
- Volume/Arc: vol1-summary.md, vol2-summary.md, ...
- Chapter/Episode: ch1-summary.md, ep1-3-summary.md, ...
- Session: temporary runtime state (recent_events, active_characters, current_scene)

Key principle: NEVER inject entire project memory. Only inject relevant layers.
"""

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

logger = logging.getLogger("novelflow.director.memory_manager")


class MemoryManager:
    """
    Manages multi-layer memory for context injection.

    Determines which memory layers are relevant for a given translation task.
    """

    def __init__(self, project_root: Path, project_manager=None):
        self.root = project_root
        self.memory_dir = project_root / "memory"
        self.pm = project_manager
        # Per-batch cache to avoid disk I/O every chunk
        self._cache: dict[str, str] = {}
        self._cache_dirty = True

    def refresh_cache(self):
        """Mark cache as dirty so next build_translator_context reloads from disk."""
        self._cache_dirty = True

    def _ensure_cache(self):
        """Load all memory files into cache once per batch."""
        if not self._cache_dirty:
            return
        self._cache["glossary.md"] = self._read_file("glossary.md")
        self._cache["characters.md"] = self._read_file("characters.md")
        self._cache["summaries.md"] = self._read_file("summaries.md")
        tm_path = self.memory_dir / "translation-memory.json"
        if tm_path.exists():
            try:
                self._cache["translation-memory.json"] = tm_path.read_text(encoding="utf-8")
            except Exception:
                self._cache["translation-memory.json"] = "{}"
        else:
            self._cache["translation-memory.json"] = "{}"
        self._cache_dirty = False

    # ─── Read ────────────────────────────────────────────────

    def read_glossary(self) -> list[dict]:
        """Read glossary as structured list."""
        content = self._read_md("glossary.md")
        return _parse_glossary_markdown(content)

    def read_characters(self) -> list[dict]:
        """Read characters as structured list."""
        content = self._read_md("characters.md")
        return _parse_characters_markdown(content)

    def read_summaries(self) -> dict:
        """Read summaries and return structured data."""
        content = self._read_md("summaries.md")
        return {"raw": content}

    def read_translation_memory(self) -> dict:
        """Read translation memory JSON."""
        self._ensure_cache()
        try:
            return json.loads(self._cache.get("translation-memory.json", "{}"))
        except json.JSONDecodeError:
            return {}

    def read_global_summary(self) -> str:
        """Read the global story summary (bird-eye view)."""
        content = self._read_md("summaries.md")
        # Extract the "Global Overview" section
        lines = content.split("\n")
        in_global = False
        result = []
        for line in lines:
            if line.startswith("## Global Overview"):
                in_global = True
                continue
            if in_global:
                if line.startswith("## ") and not line.startswith("### "):
                    break
                result.append(line)
        return "\n".join(result).strip()

    def read_story_profile(self) -> dict:
        """Read story-profile.json."""
        path = self.memory_dir / "story-profile.json"
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                return {}
        return {}

    def read_session_state(self) -> dict:
        """Read session-state.json (runtime state for translation continuity)."""
        path = self.memory_dir / "session-state.json"
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                return {}
        return {"recent_events": [], "active_characters": [], "current_scene": "", "emotional_state": ""}

    def write_session_state(self, data: dict):
        """Write session-state.json."""
        path = self.memory_dir / "session-state.json"
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        logger.debug("Session state written")

    def update_session_state(self, chunk_summary: dict, active_chars: list[str]):
        """Update session state after a chunk is processed."""
        state = self.read_session_state()
        now = datetime.now(timezone.utc).isoformat()

        events = state.get("recent_events", [])
        if chunk_summary.get("key_events"):
            for event in chunk_summary["key_events"][:2]:
                if event not in events:
                    events.append(event)
            # Keep last 5 events
            state["recent_events"] = events[-5:]

        state["active_characters"] = active_chars[:5]
        state["current_scene"] = chunk_summary.get("title", "")
        state["emotional_state"] = chunk_summary.get("emotional_tone", "neutral")
        state["updated_at"] = now

        self.write_session_state(state)

    def read_translation_rules(self) -> str:
        """Read translation-rules.md."""
        return self._read_md("translation-rules.md")

    def _read_file(self, filename: str) -> str:
        """Read a markdown memory file directly from disk (no cache)."""
        path = self.memory_dir / filename
        if path.exists():
            try:
                return path.read_text(encoding="utf-8")
            except Exception:
                return ""
        return ""

    def _read_md(self, filename: str) -> str:
        """Read a markdown memory file (cached)."""
        self._ensure_cache()
        return self._cache.get(filename, "")

    # ─── Write ───────────────────────────────────────────────

    def write_glossary(self, markdown: str):
        self._write_md("glossary.md", markdown)

    def write_characters(self, markdown: str):
        self._write_md("characters.md", markdown)

    def write_relationship(self, markdown: str):
        self._write_md("relationship.md", markdown)

    def write_wikipedia(self, markdown: str):
        """Write wikipedia.md (the World Wiki tab: characters/locations/factions)."""
        self._write_md("wikipedia.md", markdown)

    def write_relationship_timeline(self, markdown: str):
        """Write relationship-timeline.md tracking evolution over episodes."""
        self._write_md("relationship-timeline.md", markdown)

    def write_summaries(self, markdown: str):
        self._write_md("summaries.md", markdown)

    def write_translation_rules(self, markdown: str):
        """Write translation-rules.md."""
        self._write_md("translation-rules.md", markdown)

    def write_story_profile(self, data: dict):
        """Write story-profile.json with full metadata."""
        path = self.memory_dir / "story-profile.json"
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        self._cache["story-profile.json"] = json.dumps(data, ensure_ascii=False)
        logger.info("Story profile written")

    def write_translation_memory(self, data: dict):
        path = self.memory_dir / "translation-memory.json"
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def _write_md(self, filename: str, content: str):
        path = self.memory_dir / filename
        path.write_text(content, encoding="utf-8")
        # Update cache so subsequent reads get the new content
        self._cache[filename] = content
        logger.info(f"Memory file written: {filename}")

    # ─── Context Injection ───────────────────────────────────

    def build_translator_context(
        self,
        chunk_context: dict,
        max_tokens_estimate: int = 1500,
    ) -> str:
        """
        Build a compact context string for the Translator AI.

        Only injects RELEVANT memory — never the entire project.

        Priority:
        1. Active glossary terms present in this chunk
        2. Active character speech profiles
        3. Recent chapter summary
        4. Translation rules
        5. Translation memory matches
        """
        parts: list[str] = []

        # 1. Recent summary (most recent 1-2 chapters)
        summaries = self.read_summaries()
        recent = self._extract_recent_summary(summaries.get("raw", ""), 2)
        if recent:
            parts.append(f"## Previous Story Context\n{recent}")

        # 2. Active characters (limit to main cast)
        characters = self.read_characters()
        main_chars = [c for c in characters if c.get("speech_style")][:5]
        if main_chars:
            char_lines = ["## Character Speech Profiles"]
            for c in main_chars:
                speech = c.get("speech_style", {})
                if speech:
                    char_lines.append(
                        f"- **{c['name']}**: {speech.get('politeness', '?')} speech, "
                        f"{speech.get('emotional_expression', '?')}"
                    )
            parts.append("\n".join(char_lines))

        # 3. Translation memory (similar sentences already translated)
        tm = self.read_translation_memory()
        if tm:
            parts.append("## Translation Memory (translate consistently)")
            for entry in list(tm.values())[:3]:
                if isinstance(entry, dict):
                    parts.append(f"- \"{entry.get('source', '')}\" → \"{entry.get('target', '')}\"")

        # 4. Global tone
        global_summary = self.read_global_summary()
        if global_summary:
            # Extract just the key metadata (tone, style)
            tone_lines = [l for l in global_summary.split("\n") if "**" in l][:3]
            if tone_lines:
                parts.insert(0, "## Story Setting\n" + "\n".join(tone_lines))

        context = "\n\n".join(parts)
        logger.debug(f"Built translator context: {len(context)} chars")
        return context

    def _extract_recent_summary(self, summaries_md: str, count: int = 2) -> str:
        """Extract the most recent chapter summaries."""
        chapters = summaries_md.split("### ")
        recent = chapters[-count:] if len(chapters) > count else chapters[1:]  # skip header
        return "\n### ".join(recent).strip()


# ─── Markdown parsers (lightweight, no AI needed) ────────────

def _parse_glossary_markdown(content: str) -> list[dict]:
    """Parse glossary.md into structured terms."""
    if not content:
        return []
    terms = []
    for line in content.split("\n"):
        # Format: - **term** → translation
        if line.strip().startswith("- **"):
            # Extract term between **...**
            parts = line.split("**")
            if len(parts) >= 3:
                term = parts[1]
                rest = line.split("→")[-1].strip() if "→" in line else ""
                terms.append({"term": term, "translation": rest})
    return terms


def _parse_characters_markdown(content: str) -> list[dict]:
    """Parse characters.md into structured data."""
    if not content:
        return []
    characters = []
    current: dict | None = None
    in_speech_style = False
    in_relationships = False

    for line in content.split("\n"):
        if line.startswith("## ") and not line.startswith("### "):
            if current:
                characters.append(current)
            name = line.replace("## ", "").strip()
            if name and name not in ("Characters", "Character Speech Profiles"):
                current = {"name": name, "relationships": [], "speech_style": {}}
            else:
                current = None
            in_speech_style = False
            in_relationships = False
        elif current and line.startswith("- **Role**:"):
            current["role"] = line.split(":", 1)[1].strip()
            in_speech_style = False
            in_relationships = False
        elif current and line.startswith("- **Description**:"):
            current["description"] = line.split(":", 1)[1].strip()
            in_speech_style = False
            in_relationships = False
        elif current and line.startswith("- **Speech Style**:"):
            in_speech_style = True
            in_relationships = False
        elif current and line.startswith("- **Relationships**:"):
            in_relationships = True
            in_speech_style = False
        elif current and in_speech_style and line.startswith("  - "):
            key_value = line.strip()[2:]
            if ":" in key_value:
                key, value = key_value.split(":", 1)
                current.setdefault("speech_style", {})[key.strip()] = value.strip()
        elif current and in_relationships and line.startswith("  - "):
            rel_value = line.strip()[2:]
            if ":" in rel_value:
                who, note = rel_value.split(":", 1)
                current.setdefault("relationships", []).append(
                    {"with": who.strip(), "note": note.strip()}
                )

    if current:
        characters.append(current)
    return characters
