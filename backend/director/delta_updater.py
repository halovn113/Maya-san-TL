"""
Director Delta Updater - v0.2 replaces old orchestrator for delta updates.

Key principle: NEVER rebuild, only ADD/UPDATE.

Allowed:
- Add term to dictionary
- Update term translation
- Add character to wiki
- Update relationship
- Add location
- Update summary

NOT Allowed:
- Rebuild dictionary
- Rebuild wiki
- Rebuild entire project
"""

import logging
import re
from pathlib import Path
from typing import Optional

logger = logging.getLogger("novelflow.director.delta")

_GENERIC_CHARACTER_NAMES = frozenset({
    # Vietnamese generic pronouns / unnamed descriptors
    "ta", "tôi", "mình", "ngươi", "bạn", "hắn", "y", "nàng", "cô", "anh", "chị", "em", "ông", "bà",
    "cô bé", "cậu bé", "đứa bé", "cô gái", "chàng trai", "người đàn ông", "người phụ nữ",
    "gã đàn ông", "lão già", "bà lão", "người kể chuyện", "nhân vật chính", "người dạy dỗ",
    "kẻ lạ mặt", "người lạ", "tên đó", "kẻ đó", "chúng ta", "bọn họ",
    # English generic pronouns / descriptors
    "i", "me", "you", "he", "she", "they", "we", "it",
    "the girl", "girl", "the boy", "boy", "the man", "man", "the woman", "woman",
    "old man", "old woman", "stranger", "narrator", "protagonist", "main character",
    "mc", "hero", "speaker", "unknown", "someone", "everyone",
    # CJK / JA / KO common pronouns
    "我", "你", "他", "她", "主角", "旁白", "少女", "少年", "男子", "女子",
    "私", "俺", "僕", "彼", "彼女", "主人公", "少女", "少年", "男", "女",
    "나", "너", "그", "그녀", "주인공", "소녀", "소년",
})


def _is_generic_character_name(name: str) -> bool:
    """Return True if *name* is a generic pronoun or unnamed descriptor rather than a real entity."""
    norm = re.sub(r"\s+", " ", (name or "").strip()).casefold()
    if not norm or len(norm) <= 1:
        return True
    if norm in _GENERIC_CHARACTER_NAMES:
        return True
    # Reject leading article + generic role ("a girl", "the stranger", "một cô gái")
    for prefix in ("the ", "a ", "an ", "một ", "người ", "kẻ ", "gã ", "tên "):
        if norm.startswith(prefix) and norm[len(prefix):] in _GENERIC_CHARACTER_NAMES:
            return True
    return False


DELTA_SYSTEM_PROMPT = """You are a knowledge extraction assistant for translation.

Given a translated text, extract NEW knowledge that was discovered during translation.
Extract only things that are NOT already in the existing glossary or character list.
NEVER extract generic pronouns or unnamed descriptors (e.g. "I", "Ta", "Tôi", "the girl", "Cô bé", "Người đàn ông", "narrator") as characters — only named characters or distinct titled figures.

Return valid JSON:
{{"new_terms": [{{"term": "name", "translation": "translated", "category": "general|specialized|phrase"}}], "new_characters": [{{"name": "char_name", "voice_profile": "", "self_term": "", "address_default": "", "relationships": [{{"target": "other_char", "type": "friend", "pronoun_self": "", "pronoun_other": "", "note": ""}}]}}], "key_events": ["event1"], "world_facts": [{{"category": "lore", "name": "", "description": "", "rules": [], "keywords": []}}]}}"""


class DirectorDelta:
    """
    Handles delta updates after translation.

    v0.2: This replaces the old DirectorOrchestrator.analyze_chunk() approach.
    Instead of full analysis, we only extract deltas:
    - New terms found in this chunk
    - New characters mentioned
    - New relationships
    - Summary updates

    This is AI-assisted but only for EXTRACTION, not for context building.
    """

    def __init__(self, project_root: Path, ai_config, project_id: str = "", target_lang: str = "vi"):
        self.project_root = project_root
        self.ai_config = ai_config
        self.project_id = project_id
        self.target_lang = target_lang or "vi"

        from memory import DictionaryManager, WikiManager, SummaryManager, VersionTracker
        self.dictionary = DictionaryManager(project_root, target_lang=self.target_lang)
        self.wiki = WikiManager(project_root)
        self.summary = SummaryManager(project_root)
        self.versions = VersionTracker(project_root)

        # Lazy-load AI provider
        self._provider = None

    @property
    def provider(self):
        if self._provider is None:
            from dataclasses import replace
            from director.ai_provider import create_provider_from_role
            director_config = self.ai_config.get_role_config("director")
            # Default enable_thinking=False when unset (None) so hybrid reasoning
            # models (e.g. DeepSeek V4/Flash) return compact JSON quickly instead of
            # burning ~900 reasoning tokens per delta call.
            if getattr(director_config, "enable_thinking", None) is None:
                try:
                    director_config = replace(director_config, enable_thinking=False)
                except TypeError:
                    pass
            self._provider = create_provider_from_role(director_config)
        return self._provider

    async def update(self, chunk: dict, translated_items: list[dict]) -> dict:
        """
        Update knowledge with delta from translated chunk.

        This is called AFTER translation, asynchronously.
        It extracts new knowledge and updates files.

        Args:
            chunk: The original chunk dict
            translated_items: List of translated items

        Returns:
            DeltaResult with counts of what was added
        """
        logger.debug(f"DirectorDelta: processing chunk {chunk.get('id', 'unknown')}")

        # Runs in its own asyncio task — set usage context so director token
        # usage is attributed to the project (and not mislabeled as translator).
        from usage.meter import UsageMeter
        UsageMeter.set_context(project_id=self.project_id, role="director")

        original_text = "\n".join(item.get("text", "") for item in chunk.get("items", []))
        translated_text = "\n".join(item.get("translation", "") for item in translated_items)
        chunk_id = chunk.get("id", "")
        chapter_id = chunk.get("context", {}).get("chapter", "chapter_001") if chunk.get("context") else "chapter_001"

        delta_result = {
            "terms_added": 0,
            "chars_added": 0,
            "locs_added": 0,
            "terms_updated": 0,
        }

        # AI-assisted extraction
        terms_found, chars_found, events, world_facts = await self._extract_with_ai(
            original_text, translated_text
        )

        # 1. Process terms
        for term in terms_found:
            existing = self.dictionary.find_term(term["term"])
            if existing:
                if existing.get("target") != term.get("translation"):
                    self.dictionary.update_entry(existing["id"], target=term.get("translation"))
                    delta_result["terms_updated"] += 1
            else:
                self.dictionary.add_entry(
                    source=term["term"],
                    target=term.get("translation", ""),
                    category=term.get("category", "general"),
                    source_chunk=chunk_id,
                )
                delta_result["terms_added"] += 1

        # 2. Process characters
        char_names: list[str] = []
        for char in chars_found:
            # Support both str (legacy) and dict (new with voice fields)
            if isinstance(char, str):
                char_name = char
                voice_profile = ""
                self_term = ""
                address_default = ""
                relationships = []
            else:
                char_name = char.get("name", "")
                voice_profile = char.get("voice_profile", "")
                self_term = char.get("self_term", "")
                address_default = char.get("address_default", "")
                relationships = char.get("relationships", [])

            if not char_name or _is_generic_character_name(char_name):
                continue
            char_names.append(char_name)

            existing = self.wiki.find_entity(char_name, category="character")
            if not existing:
                self.wiki.add_entry(
                    category="character",
                    name=char_name,
                    role="unknown",
                    voice_profile=voice_profile,
                    self_term=self_term,
                    address_default=address_default,
                    relationships=relationships,
                    source_chunk=chunk_id,
                )
                delta_result["chars_added"] += 1

        # 3. Update summary + compact Scene State Card (~80 tokens for long-novel continuity)
        if events:
            combined = "\n".join(events[:3])
            self.summary.update_from_delta(
                chunk_id=chunk_id,
                summary_text=combined,
                chapter_id=chapter_id,
                characters=char_names,
            )
        if char_names or events:
            pronoun_notes: list[str] = []
            for ch in chars_found:
                if isinstance(ch, dict):
                    cname = (ch.get("name") or "").strip()
                    if not cname or _is_generic_character_name(cname):
                        continue
                    added_for_char = False
                    for rel in (ch.get("relationships") or [])[:2]:
                        if isinstance(rel, dict):
                            rel_target = (rel.get("target") or rel.get("with") or "").strip()
                            if not rel_target:
                                continue
                            ps = (rel.get("pronoun_self") or rel.get("self") or ch.get("self_term") or "").strip()
                            po = (rel.get("pronoun_other") or rel.get("other") or ch.get("address_default") or "").strip()
                            if ps or po:
                                pronoun_notes.append(f"{cname} → {rel_target}: {ps}/{po}".strip("/"))
                                added_for_char = True
                    if not added_for_char:
                        st = (ch.get("self_term") or "").strip()
                        ad = (ch.get("address_default") or "").strip()
                        if st or ad:
                            pronoun_notes.append(f"{cname}: {st}/{ad}".strip("/"))
            self.summary.update_scene_state(
                active_chars=char_names or None,
                pronoun_notes=pronoun_notes or None,
                last_beat=(events[-1] if events and isinstance(events[-1], str) else ""),
            )

        # Add only new facts. Existing entries, including user edits, are never overwritten.
        from memory import TimelineManager, WorldManager
        timeline = TimelineManager(self.project_root)
        known_events = {e.get("title", "").strip().casefold() for e in timeline.list_events()}
        chapter_match = re.search(r"(?:chapter|ch(?:apter)?\.?|chương)\s*(\d+)", str(chapter_id), re.I)
        chapter_num = int(chapter_match.group(1)) if chapter_match else (int(chapter_id) if str(chapter_id).isdigit() else 0)
        event_count = 0
        for event in events[:3]:
            if not isinstance(event, str) or not event.strip() or event.strip().casefold() in known_events:
                continue
            title = event.strip()
            timeline.add_event(title=title, chapter=chapter_num, order=int(chunk.get("chunk_index", 0) or 0), characters=char_names, tags=["ai_delta"])
            known_events.add(title.casefold())
            event_count += 1

        world = WorldManager(self.project_root)
        world_count = 0
        for fact in world_facts[:5]:
            if not isinstance(fact, dict):
                continue
            category, name = fact.get("category"), fact.get("name")
            if category not in WorldManager.CATEGORIES or not isinstance(name, str) or not name.strip():
                continue
            name = name.strip()
            if any(str(e.get("name", "")).strip().casefold() == name.casefold() for e in world.get_all(category).values()):
                continue
            description = fact.get("description", "")
            rules = fact.get("rules", [])
            keywords = fact.get("keywords", [])
            world.add_entry(category, name, description=description if isinstance(description, str) else "",
                            rules=[r for r in rules if isinstance(r, str) and r.strip()] if isinstance(rules, list) else [],
                            keywords=[k for k in keywords if isinstance(k, str) and k.strip()] if isinstance(keywords, list) else [])
            world_count += 1
        delta_result["events_added"] = event_count
        delta_result["world_added"] = world_count
        if event_count:
            self.versions.increment("timeline")
        if world_count:
            self.versions.increment("world")

        # 4. Bump versions if we added anything
        if delta_result["terms_added"] > 0 or delta_result["terms_updated"] > 0:
            self.versions.increment("dictionary")
        if delta_result["chars_added"] > 0:
            self.versions.increment("wiki")
        if events:
            self.versions.increment("summary")

        logger.info(f"DirectorDelta: chunk {chunk_id} - added {delta_result['terms_added']} terms, {delta_result['chars_added']} chars")

        return delta_result

    async def _extract_with_ai(
        self,
        original_text: str,
        translated_text: str,
    ) -> tuple[list[dict], list, list[str], list[dict]]:
        """
        Use AI to extract delta knowledge from translated text.
        Returns (terms, characters, key_events).
        """
        prompt = f"""Original (first 2000 chars):
{original_text[:2000]}

Translated (first 2000 chars):
{translated_text[:2000]}

Write all human-readable descriptions, relationship types and notes, key events, world fact names, descriptions and rules, voice profiles, and translations in the target language: {self.target_lang}. Do not mix output languages. Preserve original-language entity names, original terms, exact quotations and matching keywords where needed. Keep JSON keys and category codes in English.

Extract new knowledge from the translated text. Look for:
1. NEW terms that appear 2+ times (names, technical terms, repeated phrases)
2. NEW characters (names that appear in dialogue or as subjects)
3. Relationships between characters (romantic, sibling, rival, master-servant, etc.)
4. Key events or plot developments
5. Explicit world facts and rules, only when supported by the text. Use category magic_system, geography, law, or lore. Do not infer or invent.

For each NEW character, include optional voice profile:
- voice_profile: tone and speech mannerism description (e.g. "lạnh lùng, nói trống không")
- self_term: how they refer to themselves (e.g. "ta", "tôi")
- address_default: how they address others by default (e.g. "ngươi", "cậu")
- relationships: list of {{"with": "other_name", "type": "friend", "note": "protective"}}

Return valid JSON:
{{"new_terms": [], "new_characters": [{{"name": "", "voice_profile": "", "self_term": "", "address_default": "", "relationships": []}}], "key_events": [], "world_facts": [{{"category": "lore", "name": "", "description": "", "rules": [], "keywords": []}}]}}"""

        try:
            response = await self.provider.generate(
                DELTA_SYSTEM_PROMPT,
                prompt,
                temperature=0.2,
                max_tokens=1536,
            )
            return self._parse_delta_response(response)
        except Exception as e:
            logger.warning(f"DirectorDelta AI extraction failed, falling back: {e}")
            return self._extract_simple_fallback(original_text)

    def _parse_delta_response(self, response: str) -> tuple[list[dict], list, list[str], list[dict]]:
        """Parse AI response into structured delta."""
        try:
            import json
            match = re.search(r'\{[\s\S]*\}', response)
            if not match:
                return [], [], [], []
            data = json.loads(match.group())
            # Support both legacy (list[str]) and new (list[dict]) character format
            chars = data.get("new_characters", [])
            if chars and isinstance(chars[0], str):
                # Legacy format — keep as list of strings
                pass
            return (
                data.get("new_terms", []),
                chars,
                [e for e in data.get("key_events", []) if isinstance(e, str)] if isinstance(data.get("key_events", []), list) else [],
                data.get("world_facts", []) if isinstance(data.get("world_facts", []), list) else [],
            )
        except Exception:
            return [], [], [], []

    def _extract_simple_fallback(self, text: str) -> tuple[list[dict], list, list[str], list[dict]]:
        """Simple fallback when AI is unavailable."""
        # Characters: capitalized words appearing 2+ times
        words = re.findall(r'\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*\b', text)
        seen_names = {}
        for name in words:
            if len(name) > 2:
                seen_names[name] = seen_names.get(name, 0) + 1
        characters = [n for n, count in seen_names.items() if count >= 2][:10]
        return [], characters, [], []


class ChunkLock:
    """
    Manages chunk-level locks for concurrent translation.

    Rule: Delta Update cannot write while Translator is processing that chunk.
    Lock at chunk level, not project level.
    """

    def __init__(self):
        from collections import defaultdict
        self._locked: set[str] = set()
        self._queues: dict[str, list] = defaultdict(list)

    def acquire(self, chunk_id: str) -> bool:
        """Try to acquire lock on chunk."""
        if chunk_id in self._locked:
            return False
        self._locked.add(chunk_id)
        return True

    def release(self, chunk_id: str):
        """Release lock and flush queued updates."""
        self._locked.discard(chunk_id)
        # Flush queued updates
        for update in self._queues.get(chunk_id, []):
            self._apply_update(update)
        self._queues[chunk_id].clear()

    def has_lock(self, chunk_id: str) -> bool:
        """Check if chunk is locked."""
        return chunk_id in self._locked

    def queue_update(self, chunk_id: str, update: dict):
        """Queue an update for a chunk that's being translated."""
        self._queues[chunk_id].append(update)

    def _apply_update(self, update: dict):
        """Apply a queued update."""
        # TODO: Apply the update to dictionary/wiki
        pass
