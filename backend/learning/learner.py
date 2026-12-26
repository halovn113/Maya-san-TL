"""
Learning Service — extracts translation knowledge from already-translated works.

Two learning modes:
1. Monolingual: Single target-language file → extract style patterns, common phrases
2. Bilingual: Source + target files → align pairs → extract terminology, phrase translations

Knowledge is scoped by language pair and genre:
  - source_lang: zh, en, ja, ko, ... (auto-detected or user-specified)
  - target_lang: vi, en, zh, ... (user-specified)
  - genre: palace_drama, wuxia, isekai, romance, modern, ... (AI-detected or user-specified)
  - translation_style: literal, liberal, domesticating, foreignizing (AI-detected)

This ensures that when translating a Chinese wuxia novel to Vietnamese, only
lessons learned from similar zh→vi wuxia works are injected — not lessons from
English sci-fi translated to Korean.

Flow:
  1. Upload file(s) → parse into segments
  2. AI analysis: extract candidate knowledge + detect genre/style
  3. User reviews candidates (confirm / reject / edit)
  4. Confirmed items merge into project knowledge (dictionary, style, wiki)
     tagged with language pair + genre for scoped injection.
"""

import asyncio
import json
import logging
import hashlib
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .parser_adapters import parse_file, SUPPORTED_FORMATS

logger = logging.getLogger("novelflow.learning")

# ─── AI Prompts ──────────────────────────────────────────────

GENRE_DETECT_PROMPT = """You are analyzing a literary work to identify its genre and translation style.

Given these text passages, determine:

1. **Genre**: The work's genre (one of: palace_drama, wuxia, xianxia, isekai, romance, modern, sci_fi, fantasy, historical, slice_of_life, mystery, horror, other)
2. **Source language** (if bilingual): What language is the source text in?
3. **Translation style**: How the translator approaches the translation:
   - "literal": close word-for-word translation
   - "liberal": meaning-based, freer translation
   - "domesticating": adapts foreign concepts to target culture
   - "foreignizing": preserves foreign concepts and flavor
4. **Register**: Overall tone level (formal, casual, mixed)

Output valid JSON:
{
  "genre": "wuxia",
  "source_language": "zh",
  "translation_style": "domesticating",
  "register": "mixed",
  "confidence": "high"
}"""

MONOLINGUAL_EXTRACT_PROMPT = """You are analyzing a {lang} translation of a {genre} literary work to learn translation patterns.

Given these passages from the translation, extract:

1. **Style patterns**: How the translator handles narration vs dialogue, honorific conventions, register (formal/casual), sentence structure habits.
2. **Phrase conventions**: Common phrases, idioms, and how they are expressed in {lang}.
3. **Name conventions**: How character names, titles, and ranks are translated or transliterated.
4. **Pronoun patterns**: How pronouns are used (especially important for languages like Vietnamese, Chinese, Korean, Japanese where pronoun choice carries social meaning).

Output valid JSON:
{{
  "style_patterns": [
    {{"pattern": "description", "example": "quote from text", "note": "why this matters"}}
  ],
  "phrase_conventions": [
    {{"phrase": "common phrase in {lang}", "context": "when used", "note": "translation insight"}}
  ],
  "name_conventions": [
    {{"original_form": "how name appears in source script", "{lang}_form": "translated form", "type": "character|title|place|faction"}}
  ],
  "pronoun_patterns": [
    {{"context": "social situation", "{lang}_pronoun": "pronoun used", "note": "nuance"}}
  ]
}}"""

BILINGUAL_EXTRACT_PROMPT = """You are analyzing parallel texts (source in {source_lang}, translation in {target_lang}) of a {genre} work to extract translation knowledge.

Given these source-translation pairs, extract:

1. **Terminology**: Source terms and their established translations. Focus on proper nouns, titles, ranks, techniques, and specialized vocabulary.
2. **Translation patterns**: How the translator handles specific constructions (passive voice → active, long sentences → split, etc.).
3. **Phrase pairs**: Common phrases and their translations.
4. **Style observations**: Tone, register choices, omissions/additions the translator makes.

IMPORTANT: Only extract patterns that are CONSISTENT across multiple examples. Don't extract one-off choices.

Output valid JSON:
{{
  "terms": [
    {{"source": "original term", "target": "translated term", "category": "character|title|place|technique|faction|phrase|general", "confidence": "high|medium|low"}}
  ],
  "translation_patterns": [
    {{"source_pattern": "description of source construction", "target_pattern": "how it's translated", "examples": ["example 1", "example 2"], "note": "why this pattern matters"}}
  ],
  "style_observations": [
    {{"aspect": "narration style|dialogue style|honorific handling|register|tone", "description": "what the translator does", "example": "quote"}}
  ]
}}"""

BILINGUAL_ALIGN_PROMPT = """You are aligning parallel texts for a translation learning system.

Given a source text passage in {source_lang} and its {target_lang} translation, align the text segments (sentences or short passages) that correspond to each other.

Output valid JSON:
{{
  "pairs": [
    {{"source": "source text segment", "target": "corresponding {target_lang} translation"}}
  ]
}}

Rules:
- Align by meaning, not by line count. One source sentence may correspond to 0-2 target sentences.
- Skip headers, metadata, and non-content text.
- If a source segment has no clear translation, omit it.
- Prioritize accuracy over completeness. Better to have fewer high-quality pairs than many misaligned ones."""


# ─── Language names ───────────────────────────────────────────

LANG_NAMES = {
    "vi": "Vietnamese", "zh": "Chinese", "ja": "Japanese",
    "ko": "Korean", "en": "English", "fr": "French",
    "de": "German", "es": "Spanish", "pt": "Portuguese",
    "ru": "Russian", "th": "Thai", "id": "Indonesian",
    "ar": "Arabic", "hi": "Hindi", "it": "Italian",
}

def _lang_name(code: str) -> str:
    """Convert language code to display name."""
    return LANG_NAMES.get(code.lower(), code)


# ─── Learning Service ─────────────────────────────────────────

class LearningService:
    """
    Manages the learning pipeline: parse → detect genre → extract → review → apply.

    All learned knowledge is scoped by (source_lang, target_lang, genre) to ensure
    only relevant lessons are injected during translation.

    State is stored in project's `learning/` directory:
      learning/
        sessions/          — one JSON per learning session
          {session_id}.json — upload info, segments, genre, extracted knowledge, status
        staging/           — extracted knowledge awaiting user review
          {session_id}.json
    """

    def __init__(self, project_root: Path, ai_config=None):
        self.project_root = project_root
        self.ai_config = ai_config
        self._learning_dir = project_root / "learning"
        self._sessions_dir = self._learning_dir / "sessions"
        self._staging_dir = self._learning_dir / "staging"

        # Ensure directories exist
        self._sessions_dir.mkdir(parents=True, exist_ok=True)
        self._staging_dir.mkdir(parents=True, exist_ok=True)

    # ─── Session Management ───────────────────────────────────

    def create_session(
        self,
        source_file: str | None = None,
        target_file: str | None = None,
        source_lang: str = "",       # "zh", "en", "ja", "ko", "" = auto-detect
        target_lang: str = "vi",
        mode: str = "auto",  # "auto" | "monolingual" | "bilingual"
    ) -> dict:
        """Create a new learning session."""
        session_id = f"learn_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{hashlib.md5(str(source_file or '').encode()).hexdigest()[:6]}"

        # Determine mode
        if mode == "auto":
            mode = "bilingual" if source_file and target_file else "monolingual"

        session = {
            "id": session_id,
            "mode": mode,
            "source_lang": source_lang,    # empty = auto-detect during extraction
            "target_lang": target_lang,
            "genre": "",                   # auto-detected during extraction
            "translation_style": "",       # auto-detected during extraction
            "register": "",                # auto-detected during extraction
            "source_file": str(source_file) if source_file else None,
            "target_file": str(target_file) if target_file else None,
            "status": "uploaded",  # uploaded → parsed → extracting → extracted → reviewing → applied
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_segments": [],
            "target_segments": [],
            "aligned_pairs": [],
            "extracted": None,
            "stats": {},
        }

        # Save session
        self._save_session(session)
        logger.info(f"Created learning session: {session_id} (mode={mode}, lang={source_lang}→{target_lang})")
        return session

    def get_session(self, session_id: str) -> dict | None:
        """Load a learning session."""
        path = self._sessions_dir / f"{session_id}.json"
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def list_sessions(self) -> list[dict]:
        """List all learning sessions, sorted newest first."""
        sessions = []
        for path in sorted(self._sessions_dir.glob("*.json"), reverse=True):
            try:
                session = json.loads(path.read_text(encoding="utf-8"))
                sessions.append({
                    "id": session["id"],
                    "mode": session["mode"],
                    "status": session["status"],
                    "source_lang": session.get("source_lang", ""),
                    "target_lang": session.get("target_lang", "vi"),
                    "genre": session.get("genre", ""),
                    "translation_style": session.get("translation_style", ""),
                    "created_at": session["created_at"],
                    "stats": session.get("stats", {}),
                })
            except Exception as e:
                logger.warning(f"Failed to load session {path.name}: {e}")
        return sessions

    def delete_session(self, session_id: str) -> bool:
        """Delete a learning session and its staging data."""
        session_path = self._sessions_dir / f"{session_id}.json"
        staging_path = self._staging_dir / f"{session_id}.json"
        deleted = False
        if session_path.exists():
            session_path.unlink()
            deleted = True
        if staging_path.exists():
            staging_path.unlink()
            deleted = True
        return deleted

    # ─── Parsing ───────────────────────────────────────────────

    def parse_uploaded_files(self, session_id: str) -> dict:
        """Parse uploaded files into text segments."""
        session = self.get_session(session_id)
        if not session:
            raise ValueError(f"Session not found: {session_id}")

        result = {"source_segments": 0, "target_segments": 0}

        # Parse target file (always present)
        if session.get("target_file"):
            target_path = Path(session["target_file"])
            if not target_path.exists():
                # Try inside project source/
                target_path = self.project_root / "source" / target_path.name
            if target_path.exists():
                parsed = parse_file(target_path)
                session["target_segments"] = parsed["segments"]
                result["target_segments"] = len(parsed["segments"])
                result["target_format"] = parsed["format"]

        # Parse source file (bilingual mode)
        if session.get("source_file"):
            source_path = Path(session["source_file"])
            if not source_path.exists():
                source_path = self.project_root / "source" / source_path.name
            if source_path.exists():
                parsed = parse_file(source_path)
                session["source_segments"] = parsed["segments"]
                result["source_segments"] = len(parsed["segments"])
                result["source_format"] = parsed["format"]

        # Limit segments to avoid token overflow
        MAX_SEGMENTS = 500
        if len(session.get("source_segments", [])) > MAX_SEGMENTS:
            session["source_segments"] = session["source_segments"][:MAX_SEGMENTS]
            result["source_segments_truncated"] = True
        if len(session.get("target_segments", [])) > MAX_SEGMENTS:
            session["target_segments"] = session["target_segments"][:MAX_SEGMENTS]
            result["target_segments_truncated"] = True

        session["status"] = "parsed"
        session["stats"]["parsed_at"] = datetime.now(timezone.utc).isoformat()
        session["stats"].update(result)
        self._save_session(session)

        logger.info(f"Parsed session {session_id}: {result}")
        return result

    # ─── Genre & Style Detection ────────────────────────────────

    async def detect_genre_and_style(self, session_id: str) -> dict:
        """Detect genre, source language, and translation style from text segments."""
        session = self.get_session(session_id)
        if not session:
            raise ValueError(f"Session not found: {session_id}")

        provider = self._get_provider()

        # Use first 20 segments for genre detection
        segments = session.get("target_segments", [])[:20]
        if not segments:
            return {"genre": "other", "source_language": "", "translation_style": "liberal", "register": "mixed"}

        text = "\n".join(segments[:20])
        prompt = GENRE_DETECT_PROMPT
        user_msg = f"Analyze these passages from a translated work:\n\n{text}"

        try:
            # High max_tokens on purpose: DeepSeek V4 (thinking on by default) spends
            # the budget on its reasoning trace first; with the provider default the
            # content field came back empty/truncated → JSON parse failed → 0 terms
            # extracted (the whole learn feature silently produced nothing). Reserve
            # room for the trace + the JSON answer.
            response = await provider.generate(prompt, user_msg, max_tokens=8000)
            detected = self._parse_json_response(response, ["genre", "source_language", "translation_style", "register", "confidence"])

            # Update session with detected values
            session["genre"] = detected.get("genre", "other")
            session["source_lang"] = detected.get("source_language", session.get("source_lang", ""))
            session["translation_style"] = detected.get("translation_style", "liberal")
            session["register"] = detected.get("register", "mixed")
            self._save_session(session)

            return {
                "genre": session["genre"],
                "source_language": session["source_lang"],
                "translation_style": session["translation_style"],
                "register": session["register"],
            }
        except Exception as e:
            logger.warning(f"Genre detection failed: {e}")
            return {"genre": "other", "source_language": "", "translation_style": "liberal", "register": "mixed"}

    # ─── AI Extraction ─────────────────────────────────────────

    async def extract_knowledge(self, session_id: str) -> dict:
        """Run AI extraction on parsed segments. Returns extracted knowledge."""
        session = self.get_session(session_id)
        if not session:
            raise ValueError(f"Session not found: {session_id}")

        session["status"] = "extracting"
        self._save_session(session)

        try:
            # Auto-detect genre and style first (if not set)
            if not session.get("genre"):
                await self.detect_genre_and_style(session_id)
                session = self.get_session(session_id)  # reload

            if session["mode"] == "bilingual":
                extracted = await self._extract_bilingual(session)
            else:
                extracted = await self._extract_monolingual(session)

            # Tag all extracted items with the session's language pair + genre
            lang_pair = f"{session.get('source_lang', 'unk')}→{session['target_lang']}"
            genre = session.get("genre", "other")
            scope_tag = {"scope_lang": lang_pair, "scope_genre": genre}

            for key in ("terms", "translation_patterns", "style_patterns",
                        "style_observations", "name_conventions",
                        "phrase_conventions", "pronoun_patterns"):
                if key in extracted and isinstance(extracted[key], list):
                    for item in extracted[key]:
                        if isinstance(item, dict):
                            item.update(scope_tag)

            session["status"] = "extracted"
            session["extracted"] = extracted
            session["stats"]["extracted_at"] = datetime.now(timezone.utc).isoformat()
            session["stats"]["terms_found"] = len(extracted.get("terms", []))
            session["stats"]["patterns_found"] = len(extracted.get("translation_patterns", extracted.get("style_patterns", [])))
            session["stats"]["style_obs_found"] = len(extracted.get("style_observations", []))
            self._save_session(session)

            # Also save to staging for review
            self._save_staging(session_id, extracted)

            logger.info(
                f"Extracted knowledge from session {session_id} "
                f"[{lang_pair}/{genre}]: "
                f"{session['stats']['terms_found']} terms, "
                f"{session['stats']['patterns_found']} patterns"
            )
            return extracted

        except Exception as e:
            session["status"] = "error"
            session["stats"]["error"] = str(e)
            self._save_session(session)
            logger.error(f"Extraction failed for session {session_id}: {e}")
            raise

    async def _extract_monolingual(self, session: dict) -> dict:
        """Extract knowledge from a single target-language file."""
        provider = self._get_provider()

        target_lang = session["target_lang"]
        genre = session.get("genre", "other")
        segments = session.get("target_segments", [])

        # Process in batches of ~30 segments
        BATCH_SIZE = 30
        all_results = {"style_patterns": [], "phrase_conventions": [], "name_conventions": [], "pronoun_patterns": []}
        batches = [segments[i:i + BATCH_SIZE] for i in range(0, len(segments), BATCH_SIZE)]

        prompt = MONOLINGUAL_EXTRACT_PROMPT.format(lang=_lang_name(target_lang), genre=genre)

        async def run_batch(batch):
            text = "\n---\n".join(batch)
            user_msg = f"Here are {len(batch)} passages from a {genre} work translated into {_lang_name(target_lang)}:\n\n{text}"
            # High max_tokens: DeepSeek V4 spends the budget on its reasoning trace
            # first; too low and the JSON answer is truncated → empty parse.
            response = await provider.generate(prompt, user_msg, max_tokens=8000)
            return self._parse_json_response(response, all_results.keys())

        for parsed in await self._run_batches(batches, run_batch):
            for key in all_results:
                if key in parsed:
                    all_results[key].extend(parsed[key])

        # Deduplicate
        all_results = self._deduplicate(all_results)
        return all_results

    async def _extract_bilingual(self, session: dict) -> dict:
        """Extract knowledge from aligned source+target segments."""
        provider = self._get_provider()

        source_segments = session.get("source_segments", [])
        target_segments = session.get("target_segments", [])
        source_lang = session.get("source_lang", "unk")
        target_lang = session["target_lang"]
        genre = session.get("genre", "other")

        # Step 1: Align segments if both are available
        aligned_pairs = []
        if source_segments and target_segments:
            aligned_pairs = await self._align_segments(
                source_segments, target_segments, source_lang, target_lang, provider
            )
            session["aligned_pairs"] = aligned_pairs
            self._save_session(session)

        # Step 2: Extract knowledge from aligned pairs
        BATCH_SIZE = 15  # pairs per batch (larger context per pair)
        all_results = {"terms": [], "translation_patterns": [], "style_observations": []}

        prompt = BILINGUAL_EXTRACT_PROMPT.format(
            source_lang=_lang_name(source_lang),
            target_lang=_lang_name(target_lang),
            genre=genre,
        )
        batches = [aligned_pairs[i:i + BATCH_SIZE] for i in range(0, len(aligned_pairs), BATCH_SIZE)]

        async def run_batch(batch):
            pairs_text = ""
            for j, pair in enumerate(batch, 1):
                pairs_text += f"\n--- Pair {j} ---\nSOURCE: {pair['source']}\nTARGET: {pair['target']}\n"
            user_msg = f"Analyze these {len(batch)} {_lang_name(source_lang)}→{_lang_name(target_lang)} translation pairs from a {genre} work:\n{pairs_text}"
            response = await provider.generate(prompt, user_msg, max_tokens=8000)
            return self._parse_json_response(response, all_results.keys())

        for parsed in await self._run_batches(batches, run_batch):
            for key in all_results:
                if key in parsed:
                    all_results[key].extend(parsed[key])

        # Deduplicate
        all_results = self._deduplicate(all_results)
        return all_results

    async def _run_batches(self, batches: list, run_batch) -> list[dict]:
        """Run per-batch extraction concurrently (bounded) instead of one-at-a-time.

        A whole-book monolingual pass is ~17 sequential AI calls (2-3 min, looks
        stuck); fanning them out in small waves cuts wall-clock several-fold while
        staying under provider rate limits. A failed batch degrades to {} so one
        bad call doesn't sink the run.
        """
        if not batches:
            return []
        sem = asyncio.Semaphore(6)

        async def guarded(batch):
            async with sem:
                try:
                    return await run_batch(batch)
                except Exception as e:
                    logger.warning(f"Extraction batch failed: {e}; skipping")
                    return {}

        return await asyncio.gather(*[guarded(b) for b in batches])

    async def _align_segments(
        self, source_segments: list[str], target_segments: list[str],
        source_lang: str, target_lang: str, provider,
    ) -> list[dict]:
        """Align source and target segments into pairs using AI."""
        # For SRT/subtitles with same line count, try direct alignment first
        if len(source_segments) == len(target_segments) and abs(len(source_segments) - len(target_segments)) < 5:
            # Likely already aligned (common for subtitle files)
            pairs = []
            for s, t in zip(source_segments, target_segments):
                if s.strip() and t.strip():
                    pairs.append({"source": s.strip(), "target": t.strip()})
            if len(pairs) > len(source_segments) * 0.8:
                return pairs

        # AI alignment for mismatched segments
        max_pairs = min(len(source_segments), len(target_segments), 200)
        src_batch = source_segments[:max_pairs]
        tgt_batch = target_segments[:max_pairs]

        src_text = "\n".join(f"{i+1}. {s}" for i, s in enumerate(src_batch))
        tgt_text = "\n".join(f"{i+1}. {t}" for i, t in enumerate(tgt_batch))

        prompt = BILINGUAL_ALIGN_PROMPT.format(
            source_lang=_lang_name(source_lang),
            target_lang=_lang_name(target_lang),
        )
        user_msg = f"SOURCE TEXT ({_lang_name(source_lang)}):\n{src_text}\n\nTRANSLATION ({_lang_name(target_lang)}):\n{tgt_text}"

        try:
            # High max_tokens on purpose: DeepSeek V4 (thinking on by default) spends
            # the budget on its reasoning trace first; with the provider default the
            # content field came back empty/truncated → JSON parse failed → 0 terms
            # extracted (the whole learn feature silently produced nothing). Reserve
            # room for the trace + the JSON answer.
            response = await provider.generate(prompt, user_msg, max_tokens=8000)
            parsed = self._parse_json_response(response, ["pairs"])
            all_pairs = parsed.get("pairs", [])
        except Exception as e:
            logger.warning(f"AI alignment failed, falling back to direct: {e}")
            # Fallback: direct alignment
            all_pairs = []
            for i in range(min(len(src_batch), len(tgt_batch))):
                all_pairs.append({"source": src_batch[i], "target": tgt_batch[i]})

        return all_pairs

    # ─── Review & Apply ────────────────────────────────────────

    def get_staging(self, session_id: str) -> dict | None:
        """Get staged knowledge for review."""
        path = self._staging_dir / f"{session_id}.json"
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def apply_knowledge(
        self, session_id: str, selections: dict, confidence_threshold: str = "medium"
    ) -> dict:
        """
        Apply selected extracted knowledge to both project memory and global store.

        All applied items are tagged with the session's language pair + genre
        so that the KnowledgeCompiler can filter them during translation.

        Dual-apply strategy:
          1. Project memory — immediate use for the current project
          2. Global learning store — shared across all future projects with same scope

        Args:
            session_id: Learning session ID
            selections: {
                "terms": [index, ...] | "all",
                "patterns": [index, ...] | "all",
                "style": [index, ...] | "all",
            }
            confidence_threshold: minimum confidence to apply ("high" | "medium" | "low")

        Returns:
            {"applied_terms": int, "applied_patterns": int, "applied_style": int}
        """
        from memory import DictionaryManager, StyleManager
        from knowledge import get_global_learning_manager

        session = self.get_session(session_id)
        if not session:
            raise ValueError(f"Session not found: {session_id}")

        staging = self.get_staging(session_id)
        if not staging:
            raise ValueError(f"No staging data for session {session_id}")

        confidence_order = {"high": 3, "medium": 2, "low": 1}
        min_confidence = confidence_order.get(confidence_threshold, 2)

        # Scope tags — all items inherit from the session
        source_lang = session.get("source_lang", "unk")
        target_lang = session.get("target_lang", "vi")
        genre = session.get("genre", "other")
        lang_pair = f"{source_lang}→{target_lang}"

        # Get project info for session metadata
        source_project = "unknown"
        try:
            source_project = str(self.project_root.name)
        except Exception:
            pass

        result = {"applied_terms": 0, "applied_patterns": 0, "applied_style": 0}

        # ─── Global learning store ─────────────────────────────
        gl_mgr = get_global_learning_manager()
        # We'll collect applied entry IDs for the session metadata later
        global_term_ids: list[str] = []
        global_pattern_ids: list[str] = []
        global_style_ids: list[str] = []

        # ─── 1. Apply terms → Dictionary (tagged with scope) ───
        dict_mgr = DictionaryManager(self.project_root)
        terms = staging.get("terms", [])
        term_selections = selections.get("terms", "all")

        for i, term in enumerate(terms):
            if term_selections != "all" and i not in term_selections:
                continue
            conf = confidence_order.get(term.get("confidence", "medium"), 2)
            if conf < min_confidence:
                continue

            target_value = term.get("target", term.get(f"{target_lang}_form", ""))

            # Project memory apply
            existing = dict_mgr.find_term(term.get("source", ""))
            if existing:
                if conf >= confidence_order.get(existing.get("confidence", "low"), 1):
                    dict_mgr.update_entry(
                        existing["id"],
                        target=target_value,
                        origin="learning",
                        confidence=term.get("confidence", "medium"),
                    )
            else:
                dict_mgr.add_entry(
                    source=term.get("source", ""),
                    target=target_value,
                    category=term.get("category", "general"),
                    origin="learning",
                    confidence=term.get("confidence", "medium"),
                    extra={
                        "scope_lang": lang_pair,
                        "scope_genre": genre,
                    },
                )

            # Global store apply
            eid = gl_mgr.add_term({
                "source": term.get("source", ""),
                "target": target_value,
                "category": term.get("category", "general"),
                "scope_lang": lang_pair,
                "scope_genre": genre,
                "confidence": term.get("confidence", "medium"),
                "source_session": session_id,
                "source_project": source_project,
            })
            global_term_ids.append(eid)
            result["applied_terms"] += 1

        # ─── 2. Apply style patterns → Style guide + Global ─────
        style_mgr = StyleManager(self.project_root)
        patterns = staging.get("translation_patterns", staging.get("style_patterns", []))
        pattern_selections = selections.get("patterns", "all")

        for i, pattern in enumerate(patterns):
            if pattern_selections != "all" and i not in pattern_selections:
                continue

            note = pattern.get("note", pattern.get("description", ""))
            content = pattern.get('source_pattern', pattern.get('pattern', ''))
            if note:
                content = f"{content}: {note}" if content else note

            if content:
                # Project memory
                style_mgr.add_lesson(
                    category=genre,
                    content=content,
                    source=f"learning:{session_id}",
                    scope_lang=lang_pair,
                    scope_genre=genre,
                )
                # Global store
                eid = gl_mgr.add_pattern({
                    "aspect": "translation_pattern",
                    "source_pattern": pattern.get("source_pattern", pattern.get("pattern", "")),
                    "target_pattern": pattern.get("target_pattern", pattern.get("note", "")),
                    "note": note,
                    "scope_lang": lang_pair,
                    "scope_genre": genre,
                    "confidence": pattern.get("confidence", "medium"),
                    "source_session": session_id,
                    "source_project": source_project,
                })
                global_pattern_ids.append(eid)
            result["applied_patterns"] += 1

        # ─── 3. Apply style observations ────────────────────────
        observations = staging.get("style_observations", [])
        obs_selections = selections.get("style", "all")

        for i, obs in enumerate(observations):
            if obs_selections != "all" and i not in obs_selections:
                continue

            aspect = obs.get("aspect", "general")
            desc = obs.get("description", "")
            if desc:
                # Project memory
                style_mgr.add_lesson(
                    category=aspect,
                    content=desc,
                    source=f"learning:{session_id}",
                    scope_lang=lang_pair,
                    scope_genre=genre,
                )
                # Global store
                eid = gl_mgr.add_style({
                    "aspect": aspect,
                    "content": desc,
                    "note": obs.get("example", ""),
                    "scope_lang": lang_pair,
                    "scope_genre": genre,
                    "source_session": session_id,
                    "source_project": source_project,
                })
                global_style_ids.append(eid)
            result["applied_style"] += 1

        # ─── 4. Apply name conventions → Dictionary ─────────────
        names = staging.get("name_conventions", [])
        for name in names:
            source = name.get("original_form", "")
            # Same key-naming caveat as pronouns: prompt emits "{display_name}_form".
            target = (name.get(f"{_lang_name(target_lang)}_form")
                      or name.get(f"{target_lang}_form") or name.get("target", ""))
            if source and target:
                # Project memory
                existing = dict_mgr.find_term(source)
                if not existing:
                    dict_mgr.add_entry(
                        source=source,
                        target=target,
                        category=name.get("type", "general"),
                        origin="learning",
                        extra={
                            "scope_lang": lang_pair,
                            "scope_genre": genre,
                        },
                    )
                # Global store
                eid = gl_mgr.add_term({
                    "source": source,
                    "target": target,
                    "category": name.get("type", "general"),
                    "scope_lang": lang_pair,
                    "scope_genre": genre,
                    "confidence": "high",
                    "source_session": session_id,
                    "source_project": source_project,
                })
                global_term_ids.append(eid)
                result["applied_terms"] += 1

        # ─── 5. Apply pronoun patterns → Style (global) ─────────
        # Monolingual extraction yields how pronouns map to social context — the
        # single most valuable lesson for CJK/EN→Vietnamese. These have no per-item
        # UI toggle, so apply all (previously they were extracted then dropped).
        pronouns = staging.get("pronoun_patterns", [])
        lang_name = _lang_name(target_lang)  # extraction prompt keys by display name
        for pp in pronouns:
            context = pp.get("context", "")
            # Prompt emits "{display_name}_pronoun" (e.g. "Vietnamese_pronoun"), not
            # "vi_pronoun" — try both plus a plain fallback.
            pronoun = (pp.get(f"{lang_name}_pronoun") or pp.get(f"{target_lang}_pronoun")
                       or pp.get("pronoun", ""))
            if not (context and pronoun):
                continue
            note = pp.get("note", "")
            content = f'{context} → "{pronoun}"' + (f" ({note})" if note else "")
            style_mgr.add_lesson(
                category="pronoun_usage", content=content,
                source=f"learning:{session_id}", scope_lang=lang_pair, scope_genre=genre,
            )
            eid = gl_mgr.add_style({
                "aspect": "pronoun_usage", "content": content, "note": pronoun,
                "scope_lang": lang_pair, "scope_genre": genre,
                "source_session": session_id, "source_project": source_project,
            })
            global_style_ids.append(eid)
            result["applied_style"] += 1

        # ─── 6. Apply phrase conventions → Patterns (global) ────
        phrases = staging.get("phrase_conventions", [])
        for ph in phrases:
            phrase = ph.get("phrase", "")
            if not phrase:
                continue
            context = ph.get("context", "")
            note = ph.get("note", "")
            extra = " — ".join(x for x in (context, note) if x)
            content = f"{phrase}: {extra}" if extra else phrase
            style_mgr.add_lesson(
                category="phrase", content=content,
                source=f"learning:{session_id}", scope_lang=lang_pair, scope_genre=genre,
            )
            eid = gl_mgr.add_pattern({
                "aspect": "phrase_convention", "source_pattern": phrase,
                "target_pattern": "", "note": extra,
                "scope_lang": lang_pair, "scope_genre": genre,
                "confidence": "medium",
                "source_session": session_id, "source_project": source_project,
            })
            global_pattern_ids.append(eid)
            result["applied_patterns"] += 1

        # ─── Record global session metadata ─────────────────────
        gl_mgr.add_session({
            "id": session_id,
            "source_project": source_project,
            "source_lang": source_lang,
            "target_lang": target_lang,
            "genre": genre,
            "translation_style": session.get("translation_style", ""),
            "register": session.get("register", "mixed"),
            "terms_applied": result["applied_terms"],
            "patterns_applied": result["applied_patterns"],
            "styles_applied": result["applied_style"],
            "applied_at": datetime.now(timezone.utc).isoformat(),
            "status": "applied",
        })

        # Mark session as applied
        session["status"] = "applied"
        session["stats"]["applied_at"] = datetime.now(timezone.utc).isoformat()
        session["stats"]["applied_to_global"] = True
        session["stats"].update(result)
        self._save_session(session)

        logger.info(
            f"Applied knowledge from session {session_id} "
            f"[{lang_pair}/{genre}]: "
            f"{result['applied_terms']} terms, "
            f"{result['applied_patterns']} patterns, "
            f"{result['applied_style']} style observations "
            f"(dual-applied to project memory + global store)"
        )
        return result

    # ─── Helpers ───────────────────────────────────────────────

    def _get_provider(self):
        """Get AI provider for extraction."""
        from director.ai_provider import create_provider_from_role
        director_config = self.ai_config.get_role_config("director")
        return create_provider_from_role(director_config)

    def _parse_json_response(self, response: str, expected_keys) -> dict:
        """Parse JSON from AI response, handling markdown code blocks."""
        # Try to extract JSON from markdown code blocks
        json_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", response, re.DOTALL)
        if json_match:
            response = json_match.group(1).strip()

        # Try direct parse
        try:
            parsed = json.loads(response)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

        # Try to find JSON object in the response
        start = response.find("{")
        end = response.rfind("}") + 1
        if start != -1 and end > start:
            try:
                parsed = json.loads(response[start:end])
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                pass

        logger.warning(f"Failed to parse AI response as JSON, returning empty dict")
        return {key: [] for key in expected_keys}

    def _deduplicate(self, results: dict) -> dict:
        """Remove duplicate entries from extracted knowledge."""
        for key, items in results.items():
            if not isinstance(items, list):
                continue
            seen = set()
            unique = []
            for item in items:
                # Create a hashable key from the item
                if isinstance(item, dict):
                    dedup_key = (
                        item.get("source", item.get("pattern", "")),
                        item.get("target", item.get("phrase", "")),
                    )
                else:
                    dedup_key = (str(item),)

                if dedup_key not in seen:
                    seen.add(dedup_key)
                    unique.append(item)
            results[key] = unique
        return results

    def _save_session(self, session: dict):
        """Save session to disk."""
        path = self._sessions_dir / f"{session['id']}.json"
        path.write_text(json.dumps(session, ensure_ascii=False, indent=2), encoding="utf-8")

    def _save_staging(self, session_id: str, extracted: dict):
        """Save extracted knowledge to staging for review."""
        path = self._staging_dir / f"{session_id}.json"
        path.write_text(json.dumps(extracted, ensure_ascii=False, indent=2), encoding="utf-8")