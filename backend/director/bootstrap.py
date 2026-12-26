"""
Bootstrap Analyzer - initial analysis to bootstrap knowledge.

Phase 0 of the v0.2 pipeline:
- Read 1-2 chapters or 5-10 minutes of subtitle
- Extract: initial dictionary, wiki (characters/locations), style
- NOT: full analysis, not complete knowledge

The goal is FAST start - user sees results in seconds.
Bootstrap only extracts what ACTUALLY appears in text.
No prediction, no assumption. Incomplete is acceptable.
"""

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from director.ai_provider import AiConfig
from memory.dictionary import DictionaryManager
from memory.wiki import WikiManager
from memory.style import StyleManager
from memory.summary import SummaryManager
from knowledge.works_db_manager import get_works_db

logger = logging.getLogger("novelflow.director.bootstrap")


def _is_latin(text: str) -> bool:
    """True if the string is just ASCII letters/spaces/punctuation (e.g. a pinyin
    or romaji passthrough like "Yongle") — i.e. NOT an actual Vietnamese reading
    (no diacritics, no CJK)."""
    t = text.strip()
    return bool(t) and all(ord(c) < 128 for c in t) and any(c.isalpha() for c in t)


@dataclass
class BootstrapResult:
    """Output from bootstrap analysis."""
    status: str  # "success" | "partial" | "failed"
    dictionary_count: int = 0
    character_count: int = 0
    location_count: int = 0
    faction_count: int = 0
    style: dict = field(default_factory=dict)
    identified_work: dict = field(default_factory=dict)  # matched work from curated DB
    errors: list[str] = field(default_factory=list)

    @property
    def total_entries(self) -> int:
        return self.dictionary_count + self.character_count + self.location_count + self.faction_count


class BootstrapAnalyzer:
    """
    Runs initial analysis to bootstrap knowledge.

    Reads minimal text (1-2 chapters) to generate:
    - Initial dictionary entries
    - Initial character/location/faction wiki
    - Initial style guide (genre, tone, honorifics)

    IMPORTANT:
    - Bootstrap only extracts what ACTUALLY appears
    - No prediction, no assumption
    - Incomplete knowledge is ACCEPTABLE at this stage
    - Knowledge grows through delta updates during translation
    """

    def __init__(self, project_root: Path, ai_config: AiConfig, target_lang: str = "vi",
                 source_lang: str = ""):
        self.project_root = project_root
        self.ai_config = ai_config
        self.target_lang = target_lang
        self.source_lang = source_lang

        # Knowledge managers
        self.dictionary = DictionaryManager(project_root, target_lang=target_lang)
        self.wiki = WikiManager(project_root)
        self.style = StyleManager(project_root)
        self.summary = SummaryManager(project_root)

        # AI provider for extraction
        self._provider = None

    @property
    def provider(self):
        """Lazy-load the director-role AI provider for extraction.

        Defaults enable_thinking=False when unset (None) so hybrid reasoning models
        (e.g. DeepSeek V4/Flash) return compact JSON in ~10-15s instead of burning
        thousands of reasoning tokens on structured extraction.
        """
        if self._provider is None:
            from dataclasses import replace
            from director.ai_provider import create_provider_from_role
            rc = self.ai_config.get_role_config("director")
            if getattr(rc, "enable_thinking", None) is None:
                try:
                    rc = replace(rc, enable_thinking=False)
                except TypeError:
                    pass
            self._provider = create_provider_from_role(rc)
        return self._provider

    def _is_chinese_source(self, sample_text: str = "") -> bool:
        """Is the source Chinese (so per-char Hán-Việt name readings are valid)?

        Japanese kanji names must NOT be read Sino-Vietnamese (山田 = "Yamada",
        not "Sơn Điền"), so require either an explicit zh source_lang, or — when
        source_lang is unset/auto — a sample that has Han chars but NO kana.
        """
        sl = (self.source_lang or "").lower()
        if sl.startswith("zh"):
            return True
        if sl and sl not in ("auto", "unknown"):
            return False  # explicit non-Chinese (ja/ko/en/…)
        has_han = any("一" <= c <= "鿿" for c in sample_text)
        has_kana = any("぀" <= c <= "ヿ" for c in sample_text)  # hiragana+katakana
        return has_han and not has_kana

    @staticmethod
    def _parse_json(response: str) -> Optional[dict]:
        """Extract the first JSON object from an AI response, tolerant of prose."""
        import json
        import re
        match = re.search(r'\{[\s\S]*\}', response)
        if not match:
            return None
        try:
            return json.loads(match.group())
        except Exception:
            return None

    async def run(
        self,
        source_text: str,
        on_progress: Optional[Callable[[str], None]] = None,
    ) -> BootstrapResult:
        """
        Run bootstrap analysis on source text.

        Args:
            source_text: 1-2 chapters or subtitle snippet (5-10 minutes)
            on_progress: Optional callback invoked before each AI phase.

        Returns:
            BootstrapResult with extracted knowledge
        """
        logger.info(f"Bootstrap: starting analysis ({len(source_text)} chars)")

        result = BootstrapResult(status="success", errors=[])

        def progress(step: str) -> None:
            if on_progress:
                on_progress(step)

        try:
            # Fast single-call unified bootstrap (1 LLM call instead of 3: -65% input tokens, ~3x faster).
            # Falls back to 3-step extraction if a test monkeypatched an individual phase or unified parse fails.
            custom_phases = any(
                name in self.__dict__
                for name in ("_identify_style", "_extract_terms", "_extract_wiki_entities")
            )
            unified = None
            if not custom_phases:
                progress("Analyzing story, terms & characters (1/1)")
                unified = await self._analyze_unified(source_text)

            if unified is not None:
                style_data = unified.get("style") or {}
                if style_data:
                    self.style.apply_bootstrap(style_data)
                    result.style = style_data
                    logger.info(f"Bootstrap: identified style {style_data.get('genre', 'unknown')}")

                terms = unified.get("terms") or []
                if terms:
                    count = self.dictionary.batch_add(terms)
                    result.dictionary_count = count
                    logger.info(f"Bootstrap: extracted {count} terms")

                wiki_data = unified.get("wiki") or {}
            else:
                # Fallback 3-step path
                progress("Analyzing style (1/3)")
                style_data = await self._identify_style(source_text)
                if style_data:
                    self.style.apply_bootstrap(style_data)
                    result.style = style_data
                    logger.info(f"Bootstrap: identified style {style_data.get('genre', 'unknown')}")

                progress("Extracting terms (2/3)")
                terms = await self._extract_terms(source_text)
                if terms:
                    count = self.dictionary.batch_add(terms)
                    result.dictionary_count = count
                    logger.info(f"Bootstrap: extracted {count} terms")

                progress("Extracting entities (3/3)")
                wiki_data = await self._extract_wiki_entities(source_text)

            if wiki_data.get("characters"):
                char_count = self.wiki.import_from_bootstrap({"character": wiki_data["characters"]})
                result.character_count = char_count.get("character", 0)

            if wiki_data.get("locations"):
                loc_count = self.wiki.import_from_bootstrap({"location": wiki_data["locations"]})
                result.location_count = loc_count.get("location", 0)

            if wiki_data.get("factions"):
                fac_count = self.wiki.import_from_bootstrap({"faction": wiki_data["factions"]})
                result.faction_count = fac_count.get("faction", 0)

            logger.info(f"Bootstrap: extracted {result.character_count} chars, {result.location_count} locs")

            # 3. Identify work from curated DB (zero-token, local lookup)
            work_data = self._identify_work(source_text, result.style)
            if work_data:
                result.identified_work = work_data
                self._inject_work_knowledge(work_data)
                logger.info(f"Bootstrap: identified work '{work_data.get('id', 'unknown')}' - injected curated knowledge")
            else:
                logger.info("Bootstrap: no curated work matched, using extracted knowledge only")

            # 4. Create initial summary from bootstrap text
            # A source excerpt is not a summary; Director Delta adds summaries
            # from translated chunks in the target language.

            logger.info(f"Bootstrap: completed - {result.total_entries} entries")

        except Exception as e:
            logger.error(f"Bootstrap failed: {e}")
            result.status = "failed"
            result.errors.append(str(e))

        return result

    async def close(self) -> None:
        """Release the lazily-created provider client."""
        if self._provider and hasattr(self._provider, "close"):
            await self._provider.close()
            self._provider = None

    async def _analyze_unified(self, text: str) -> dict | None:
        """Single-call unified bootstrap: style + terms + characters (with pronoun pairs) + locations + factions.

        Cuts bootstrap input tokens ~65% and wall-clock time ~3x vs 3 sequential LLM calls.
        Returns None on parse/API error so caller cleanly falls back to the 3-step path.
        """
        system = (
            "You are a literary translation director. Analyze the source excerpt and extract "
            "style metadata, recurring glossary terms, characters (with target-language pronoun pairs), "
            "locations, and factions in ONE concise JSON object. Only include items present in the text."
        )
        prompt = f"""Target language: {self.target_lang}

Source excerpt:
{text[:6500]}

Rules:
1. Genre detection: recognize Japanese Light Novel / Isekai works even when the source is translated into English (use genre "isekai" or "light_novel" when anime/LN tropes like Magic University, adventurers, Sword/North God Style, demon tribes appear).
2. Terms (up to 25):
   - Preserve Western/Japanese character names, hero aliases, race and kingdom names intact (e.g. "Cheddar-Man" → "Cheddar-Man", "Superd" → "Superd", "Ranoa" → "Ranoa") — NEVER translate superhero aliases or proper names literally.
   - Standardize recurring nouns/titles consistently into {self.target_lang} (e.g. "adventurer" → "mạo hiểm giả", "Magic University" → "Học viện Ma thuật").
   - Register consistency: pick ONE consistent target-language register per recurring fantasy/title root family across the entire glossary (e.g. in Vietnamese, if using Sino-Vietnamese for a root such as a dragon/demon/sword realm or clan, use that same register across all related titles and realms instead of mixing native and Sino-Vietnamese).
3. Characters: ONLY extract named characters or distinct titled figures (NEVER generic pronouns/nouns like "I", "the girl", "narrator", "Cô bé", "Người đàn ông"). For each character who interacts with another, include `relationships` with exact {self.target_lang} pronouns (`pronoun_self`, `pronoun_other`, e.g. {{"target": "older sister", "pronoun_self": "em", "pronoun_other": "chị"}} or {{"target": "Sieg", "pronoun_self": "ta", "pronoun_other": "cháu"}}).

Return ONLY valid JSON:
{{
  "style": {{
    "genre": "isekai|light_novel|fantasy|wuxia|xianxia|palace_drama|modern|romance|sci_fi",
    "subgenre": "<short>",
    "tone": "casual|adventure|formal|dramatic|humorous",
    "narrative_voice": "first_person|third_person",
    "honorific_system": "japanese|chinese|korean|western|preserve",
    "pronoun_register": "casual|formal|period",
    "target_language": "{self.target_lang}"
  }},
  "terms": [{{"source": "...", "target": "...", "category": "name|place|title|technique|faction|general"}}],
  "characters": [{{
    "name": "...",
    "aliases": [],
    "role": "protagonist|mentor|family|ally|antagonist|supporting",
    "description": "<1 short sentence>",
    "relationships": [{{"target": "...", "pronoun_self": "...", "pronoun_other": "..."}}]
  }}],
  "locations": [{{"name": "...", "description": "<short>"}}],
  "factions": [{{"name": "...", "description": "<short>"}}]
}}"""
        try:
            response = await self.provider.generate(system, prompt, temperature=0.2, max_tokens=8192)
            data = self._parse_json(response)
            if not isinstance(data, dict) or not (data.get("style") or data.get("terms") or data.get("characters")):
                logger.info("Unified bootstrap returned unparseable/empty JSON (len=%d); falling back", len(response or ""))
                return None

            style = data.get("style") if isinstance(data.get("style"), dict) else {}
            style.setdefault("target_language", self.target_lang)

            terms = []
            for t in data.get("terms") or []:
                if not isinstance(t, dict):
                    continue
                src = (t.get("source") or "").strip()
                tgt = (t.get("target") or "").strip()
                if src and tgt:
                    terms.append({
                        "source": src,
                        "target": tgt,
                        "category": t.get("category", "general"),
                        "locked": t.get("category") in ("name", "place", "faction"),
                        "origin": "ai_bootstrap",
                    })

            wiki = {
                "characters": [c for c in (data.get("characters") or []) if isinstance(c, dict) and c.get("name")],
                "locations": [l for l in (data.get("locations") or []) if isinstance(l, dict) and l.get("name")],
                "factions": [f for f in (data.get("factions") or []) if isinstance(f, dict) and f.get("name")],
            }
            return {"style": style, "terms": terms, "wiki": wiki}
        except Exception as e:
            logger.warning(f"Unified bootstrap failed ({e}); falling back to 3-step extraction")
            return None

    async def _extract_terms(self, text: str) -> list[dict]:
        """Extract dictionary terms from text using AI (language-agnostic)."""
        # Determine genre hint from style if available
        style = self.style.get_style()
        genre = style.get("genre", "unknown")
        honorific_system = style.get("honorific_system", "preserve")
        subgenre = style.get("subgenre", "")

        genre_hint = ""
        if "palace" in genre.lower() or "court" in genre.lower() or "historical" in genre.lower():
            genre_hint = "This is a Chinese palace/court drama. Titles like Eunuch/Chamberlain must be translated as Sino-Vietnamese court titles (e.g. Chamberlain Li = 'Lý công công'), NOT literally (NOT 'Thám giám Lý')."
        elif genre in ("wuxia", "xianxia"):
            genre_hint = "This is a Chinese wuxia/xianxia work. Use wuxia conventions: Master/Teacher = 'sư phụ', Sect Leader = 'chưởng môn', Senior disciple = 'sư huynh/sư tỷ'."
        elif "isekai" in genre.lower() or "fantasy" in genre.lower():
            genre_hint = "This is fantasy/isekai. Translate titles contextually: use appropriate Vietnamese conventions for the setting."
        elif honorific_system == "japanese":
            genre_hint = "This is a Japanese setting. Use Japanese-Vietnamese conventions: Sensei = 'giáo sư' or keep 'sensei', -sama/-dono = 'ngài'."
        elif honorific_system == "korean":
            genre_hint = "This is a Korean setting. Use Korean-Vietnamese conventions: King = 'đại vương', Eunuch = 'thái giám'."

        system = (
            "You are a terminology extractor for a translation project. "
            "Extract proper nouns and recurring specialised terms (names, places, "
            "titles, techniques, factions) that need consistent translation. "
            "Only extract terms that ACTUALLY appear in the text. Do not invent."
        )
        prompt = f"""Source text:
{text[:6000]}

Extract up to 30 important recurring terms. For each, give its translation into {self.target_lang}.

IMPORTANT: Translate titles, ranks, and honorifics according to the work's genre and setting, NOT literally.
{genre_hint}

Examples of correct genre-aware translations:
- "Chamberlain Li" (Chinese palace drama) → "Lý công công" (NOT "Thám giám Lý")
- "General Wang" (Chinese palace drama) → "Vương tướng quân" (NOT "Tướng Wang")
- "Master Zhang" (wuxia) → "Trương sư phụ" (NOT "Sư Zhang")
- "King Sejong" (Korean historical) → "Thế Tông đại vương"

Rules:
- For Chinese palace/court dramas: Title + Surname → "Surname + title" in Vietnamese (e.g. "Chamberlain Li" = "Lý công công")
- For wuxia: use wuxia conventions (sư phụ, sư huynh, chưởng môn)
- For Korean: use Korean-Vietnamese conventions
- Names: preserve the original name or use accepted Vietnamese transliteration. For Fantasy / Isekai / Light Novel, ALWAYS keep Western/Japanese character names, hero aliases, and race/kingdom proper names intact (e.g. "Cheddar-Man" → "Cheddar-Man", "Superd" → "Superd", "Ranoa" → "Ranoa") — NEVER translate character names or superhero aliases literally.
- Category must be one of: name, place, title, technique, faction, general

Return ONLY valid JSON:
{{"terms": [{{"source": "<original term>", "target": "<{self.target_lang} translation>", "category": "name|place|title|technique|faction|general"}}]}}"""
        try:
            # max_tokens high on purpose: DeepSeek V4 (thinking on by default) spends the
            # budget on its reasoning trace first; at 1500 the content field came back EMPTY
            # (→ zero terms/entities). Reserve enough headroom for the trace + the JSON answer.
            response = await self.provider.generate(system, prompt, temperature=0.2, max_tokens=6000)
            data = self._parse_json(response) or {}
            # Rescue-only Hán-Việt: ONLY for Chinese source (kanji names from
            # Japanese must NOT be read Sino-Vietnamese), ONLY for name-like terms
            # where the LLM gave no Vietnamese reading (empty or latin/pinyin
            # passthrough). Never overrides a real Vietnamese reading. Unlocked.
            cn_source = self._is_chinese_source(text)
            terms = []
            for t in data.get("terms", []):
                src = (t.get("source") or "").strip()
                tgt = (t.get("target") or "").strip()
                cat = t.get("category", "general")
                origin = "ai_bootstrap"
                if (cn_source and cat in ("name", "place", "faction", "title")
                        and (not tgt or _is_latin(tgt))):
                    try:
                        from memory.hanviet import to_hanviet
                        hv = to_hanviet(src)
                    except Exception:
                        hv = ""
                    if hv:
                        tgt = hv
                        origin = "hanviet_auto"
                if src and tgt:
                    terms.append({
                        "source": src, "target": tgt,
                        "category": cat, "origin": origin,
                    })
            return terms
        except Exception as e:
            logger.warning(f"Bootstrap term extraction failed: {e}")
            return []

    async def _extract_wiki_entities(self, text: str) -> dict:
        """Extract characters, locations, factions from text using AI (language-agnostic)."""
        # Determine genre hint from style if available
        style = self.style.get_style()
        genre = style.get("genre", "unknown")
        honorific_system = style.get("honorific_system", "preserve")

        genre_context = ""
        if "palace" in genre.lower() or "court" in genre.lower() or "historical" in genre.lower():
            genre_context = "This is a Chinese palace/court drama. Character roles (eunuch, emperor, concubine, minister) should use Sino-Vietnamese court terminology. speech_pattern should reflect the court register (e.g. 'court_formal', 'eunuch_humble')."
        elif genre in ("wuxia", "xianxia"):
            genre_context = "This is a wuxia/xianxia work. Character speech should use martial arts conventions (sư phụ, đệ tử, tiền bối)."
        elif honorific_system == "japanese":
            genre_context = "This is a Japanese setting. Use Japanese honorific conventions."

        system = (
            "You are an entity extractor for a translation project. "
            "Identify named characters, locations and factions that ACTUALLY appear. "
            "Do not invent entities. Quality over quantity."
        )
        prompt = f"""Source text:
{text[:6000]}

Extract named entities. {genre_context}
Write human-readable descriptions, roles, relationship types and notes, and voice profiles in the target language: {self.target_lang}. Keep original entity names and fixed JSON keys. Do not mix languages.

For characters, include:
- role: their social role/position in the story (e.g. "eunuch", "emperor", "concubine", "minister", "general", "disciple")
- speech_pattern: how they speak (e.g. "court_formal", "eunuch_humble", "royal_decree", "casual", "martial_formal")
- voice_profile: tone and speech mannerism description (e.g. "lạnh lùng, nói trống không", "lễ phép, dùng nhiều kính ngữ", "thô lỗ, hay chửi thề")
- self_term: how they refer to themselves (e.g. "ta", "bổn cung", "tôi", "trẫm", "thiếp")
- address_default: how they address others by default (e.g. "ngươi", "khanh", "cậu", "sư phụ")

For Chinese palace dramas, use proper court role names:
- Eunuch/Chamberlain → "thái giám" or "công công" role
- Emperor → "hoàng đế" role
- Empress → "hoàng hậu" role
- Concubine → "phi tần" role

Return ONLY valid JSON:
{{"characters": [{{"name": "", "gender": "", "role": "", "description": "", "speech_pattern": "", "voice_profile": "", "self_term": "", "address_default": "", "relationships": [{{"with": "", "type": "", "note": ""}}]}}],
  "locations": [{{"name": "", "description": ""}}],
  "factions": [{{"name": "", "description": ""}}]}}"""
        try:
            # max_tokens high on purpose: DeepSeek V4 (thinking on by default) spends the
            # budget on its reasoning trace first; at 1500 the content field came back EMPTY
            # (→ zero terms/entities). Reserve enough headroom for the trace + the JSON answer.
            response = await self.provider.generate(system, prompt, temperature=0.2, max_tokens=6000)
            data = self._parse_json(response) or {}
            return {
                "characters": [c for c in data.get("characters", []) if c.get("name")],
                "locations": [l for l in data.get("locations", []) if l.get("name")],
                "factions": [f for f in data.get("factions", []) if f.get("name")],
            }
        except Exception as e:
            logger.warning(f"Bootstrap entity extraction failed: {e}")
            return {"characters": [], "locations": [], "factions": []}

    async def _identify_style(self, text: str) -> dict:
        """Identify genre/tone/honorifics/voice from text using AI."""
        system = (
            "You are a literary style analyst. Identify the style of the source text "
            "to guide translation. Base your answer only on the text provided."
        )
        prompt = f"""Source text:
{text[:4000]}

Identify the style. Return ONLY valid JSON:
{{"genre": "chinese_palace|chinese_historical|wuxia|xianxia|isekai|fantasy|historical|romance|scifi|modern|other",
  "subgenre": "",
  "tone": "adventure|dark|romantic|comedic|neutral|epic|court_intrigue",
  "narrative_voice": "first_person|third_person|mixed",
  "honorific_system": "chinese_palace|chinese_wuxia|japanese|korean|western|preserve",
  "setting_type": "palace|military|school|modern|fantasy_world|historical|other",
  "title_convention": "surname_title|title_surname|western_title|preserve",
  "pronoun_register": "court_formal|honorific_formal|martial_formal|casual|mixed"}}

Genre breakdown:
- "chinese_palace": Chinese palace/court drama (提延前廓). Titles = surname + công công, họ + đại nhân.
- "chinese_historical": Chinese historical (not palace). Titles = họ + chức vụ.
- "wuxia": Martial arts. Titles = sư phụ, sư huynh, chưởng môn.
- "xianxia": Cultivation fantasy. Similar to wuxia but with immortal/martial sect terms.
- "isekai": Transported to another world. Mix of conventions.
- "fantasy": General fantasy. Context-dependent.

honorific_system breakdown:
- "chinese_palace": Court titles use Sino-Vietnamese: công công, bệ hạ, nương nương, đại nhân.
- "chinese_wuxia": Martial arts honorifics: sư phụ, tiền bối, đệ tử.
- "japanese": Japanese honorifics: sensei, -san, -sama, -kun.
- "korean": Korean honorifics: đại vương, vương phi.
- "western": Western titles: ngài, lord, lady.
- "preserve": Keep original titles as-is.

title_convention:
- "surname_title": Vietnamese convention "Họ + Chức danh" (e.g. Lý công công, Vương đại nhân).
- "title_surname": "Chức danh + Họ" (English style: Chamberlain Li).
- "western_title": Western naming (Sir Lancelot).
- "preserve": Keep original."""
        try:
            # See note above: thinking trace eats the budget; 500 left content empty
            # (→ genre 'unknown'). Give the JSON answer room to survive.
            response = await self.provider.generate(system, prompt, temperature=0.2, max_tokens=4000)
            data = self._parse_json(response) or {}
            return {
                "genre": data.get("genre", "unknown"),
                "subgenre": data.get("subgenre", ""),
                "tone": data.get("tone", "neutral"),
                "narrative_voice": data.get("narrative_voice", "third_person"),
                "honorific_system": data.get("honorific_system", "preserve"),
                "setting_type": data.get("setting_type", "other"),
                "title_convention": data.get("title_convention", "preserve"),
                "pronoun_register": data.get("pronoun_register", "mixed"),
                "target_language": self.target_lang,
            }
        except Exception as e:
            logger.warning(f"Bootstrap style identification failed: {e}")
            return {
                "genre": "unknown", "subgenre": "", "tone": "neutral",
                "narrative_voice": "third_person", "honorific_system": "preserve",
                "setting_type": "other", "title_convention": "preserve",
                "pronoun_register": "mixed", "target_language": self.target_lang,
            }

    def _create_initial_summary(self, text: str):
        """Create initial scene/chapter summary from bootstrap text."""
        # Extract first ~500 chars as initial summary
        summary_text = text[:500] if len(text) > 500 else text

        self.summary.add_chapter(
            chapter_id="chapter_001",
            summary_text=f"[Bootstrap] {summary_text}",
        )

    # ─── Work Identification & Curated DB ─────────────────────

    def _identify_work(self, source_text: str, style_data: dict) -> dict | None:
        """
        Try to identify the work from curated database.

        Zero-token operation — pure string matching against local JSON.
        If matched, inject pre-built knowledge into dictionary/wiki/style.

        Args:
            source_text: The source text to match against
            style_data: Style data (genre, etc.) from _identify_style()

        Returns:
            Matched work dict, or None if no match.
        """
        try:
            works_db = get_works_db()
            genre = style_data.get("genre", "") if style_data else ""

            work = works_db.identify_work(
                text=source_text,
                genre=genre,
            )
            return work
        except Exception as e:
            logger.warning(f"Work identification failed: {e}")
            return None

    def _inject_work_knowledge(self, work_data: dict):
        """
        Inject curated work knowledge into the project's dictionary, wiki, and style.

        This is the core benefit of work identification:
        pre-built, accurate knowledge injected with ZERO AI tokens.
        """
        tgt = self.target_lang

        def _render(obj: dict, legacy_key: str) -> str:
            """Resolve a target rendering from the A+B `render` map for THIS target only.
            No cross-language fallback: if the target has no render, return "" so the term
            is skipped (translator renders natively) rather than injecting another language.
            A legacy flat field is treated as Vietnamese data."""
            render = obj.get("render")
            if isinstance(render, dict):
                return render.get(tgt, "")
            return obj.get(legacy_key, "") if tgt == "vi" else ""

        # 1. Inject glossary terms
        glossary = work_data.get("glossary", [])
        added_terms = 0
        for term in glossary:
            source = term.get("source", "")
            target = _render(term, "target")
            category = term.get("category", "general")
            if source and target:
                existing = self.dictionary.find_term(source)
                if not existing:
                    self.dictionary.add_entry(
                        source=source,
                        target=target,
                        category=category,
                        # Concept is target-independent context; helps the translator and
                        # any future target language.
                        context=term.get("concept", ""),
                        # Not locked: curated terms are high-priority but stay editable so the
                        # user (or Director console) can correct a wrong match without fighting a lock.
                        locked=False,
                        origin="curated",
                        confidence="high",
                    )
                    added_terms += 1
        if added_terms:
            logger.info(f"Work DB: injected {added_terms} curated glossary terms")

        # 2. Inject characters into wiki
        characters = work_data.get("characters", [])
        added_chars = 0
        for char in characters:
            # `source` is the canonical (source-language) identity; legacy files use `name`.
            source_name = char.get("source") or char.get("name", "")
            local_name = _render(char, "name_vi") or source_name
            name_variants = [n for n in dict.fromkeys([source_name, local_name]) if n]
            if source_name and not self.wiki._find_by_name(source_name, "character"):
                self.wiki.add_entry(
                    category="character",
                    name=local_name,
                    name_variants=name_variants,
                    gender=char.get("gender", ""),
                    role=char.get("role", ""),
                    description=char.get("description", ""),
                    speech_pattern=char.get("speech_pattern", ""),
                    voice_profile=char.get("voice_profile", ""),
                    self_term=char.get("self_term", ""),
                    address_default=char.get("address_default", ""),
                    extra={"origin": "curated"},
                )
                added_chars += 1
        if added_chars:
            logger.info(f"Work DB: injected {added_chars} curated characters")

        # 3. Inject title conventions into style
        title_conv = work_data.get("title_conventions", "")
        if title_conv and isinstance(title_conv, str):
            self.style.update_style({"title_convention": title_conv})
        elif title_conv and isinstance(title_conv, dict):
            # title_conventions is the full object
            self.style.update_style({"title_convention": title_conv.get("title_convention", "surname_title")})

        # Update genre if work has a better one
        work_genre = work_data.get("genre", "")
        if work_genre:
            self.style.update_style({"genre": work_genre})

        logger.info(f"Work DB: injected knowledge for '{work_data.get('id', 'unknown')}'")

    # ─── Bootstrap Prompt (for reference) ─────────────────────

    @staticmethod
    def get_bootstrap_prompt_rules() -> str:
        """
        Returns the bootstrap prompt rules for AI extraction.
        This is documentation for what the AI should follow.
        """
        return """
## Bootstrap Extraction Rules

1. **Only extract what ACTUALLY appears in text**
   - Do NOT predict characters that haven't appeared
   - Do NOT assume locations that aren't mentioned
   - Do NOT invent terms not in the text

2. **Incomplete knowledge is ACCEPTABLE**
   - Missing characters is OK - will be added during delta updates
   - Missing terms is OK - will be extracted during translation
   - Focus on what's actually present

3. **Quality over quantity**
   - One confirmed character is better than 5 guessed
   - One accurate term translation is better than 10 uncertain

4. **Track source chunk**
   - Note which chunk each entry came from
   - This helps with delta updates later
        """

    # ─── AI Work Identification (optional, for better accuracy) ──────

    async def _identify_work_with_ai(self, source_text: str) -> dict | None:
        """
        Use AI to identify the work when local DB doesn't match.
        This is a ONE-TIME call (~200 tokens) during bootstrap.

        Returns identified work info, or None.
        """
        system = (
            "You are a work identification assistant for translation projects. "
            "Identify the source work (novel, drama, anime, manga, etc.) from the text. "
            "Return the title in the original language, English, and any well-known alternative titles. "
            "If you cannot identify the work with confidence, return null."
        )
        prompt = f"""Source text (first 2000 chars):
{source_text[:2000]}

Identify this work. Return ONLY valid JSON:
{{"title_original": "", "title_english": "", "title_alternatives": [], "author": "", "genre": "", "confidence": "high|medium|low"}}

If you cannot identify the work confidently, return: {{"identified": false}}"""
        try:
            # Thinking-budget headroom (see _extract_terms note): 300 tokens left content empty.
            response = await self.provider.generate(system, prompt, temperature=0.1, max_tokens=4000)
            data = self._parse_json(response) or {}
            if data.get("identified") is False or not data.get("title_original"):
                return None
            # Check local DB with the identified title
            works_db = get_works_db()
            titles = [data.get("title_original", "")] + data.get("title_alternatives", [])
            text_for_match = " ".join(titles)
            match = works_db.identify_work(text=text_for_match, genre=data.get("genre", ""))
            if match:
                return match
            # No local match but AI identified — return AI result for reference
            return {
                "id": "ai_identified",
                "titles": titles,
                "genre": data.get("genre", ""),
                "author": data.get("author", ""),
                "confidence": data.get("confidence", "low"),
                "_source": "ai",
            }
        except Exception as e:
            logger.warning(f"AI work identification failed: {e}")
            return None
