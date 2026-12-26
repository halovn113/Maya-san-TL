"""
Translation Loop - main translation orchestration.

v0.2 replaces the old pipeline.py with a cleaner design:

OLD (pipeline.py):
  - Session management (duplicated)
  - Context building (AI-based)
  - Complex fallback chains

NEW (translation_loop.py):
  - Simple loop: compiler → cache → translator → delta
  - Knowledge Compiler is CODE (no AI recursion)
  - Translation Cache with version tagging
  - Session management is separate (session_manager.py)

Flow:
  for each chunk:
    1. KnowledgeCompiler.build()      → context (CODE, no AI)
    2. TranslationCache.get()         → check cache (stale OK)
    3. if miss: TranslatorAI.translate()
    4. TranslationCache.set()          → store result
    5. DirectorDelta.update()          → async delta (AI only for new knowledge)
    6. SessionManager.save_checkpoint() → persist progress
"""

import asyncio
import logging
import re
import httpx
from usage.meter import track_usage
from usage.runtime import track_processing
from translator.text_guards import POLICY_VERSION, is_translatable, minimal_route, translation_error, visible_text
from pathlib import Path
from typing import Optional, Callable

logger = logging.getLogger("novelflow.translation_loop")


class TranslationLoop:
    """
    Main translation loop - coordinates KnowledgeCompiler, Translator, Cache, Delta.

    v0.2 design:
    - KnowledgeCompiler: CODE only, builds context
    - TranslationCache: version-tagged, stale OK
    - TranslatorAI: translates (existing, works fine)
    - DirectorDelta: extracts delta from translated chunk (AI)
    """

    def __init__(
        self,
        project_root: Path,
        ai_config,  # AiConfig
        target_lang: str = "vi",
        on_progress: Optional[Callable] = None,
        enable_delta: bool = True,
        content_type: str = "novel",
        prev_context_lines: int | None = None,
        rule_id: str = "",
        project_id: str = "",
        delta_dense_first: int = 4,
        delta_every: int = 6,
        max_parallel: int = 1,
        source_lang: str = "",
        retry_backoff_seconds: Optional[list[int]] = None,
        content_type_prompting_enabled: bool = True,
        quality_guard_level: str = "balanced",
    ):
        self.project_root = project_root
        self.project_id = project_id
        self.ai_config = ai_config
        self.target_lang = target_lang
        self.source_lang = source_lang
        self._prompt_fp = ""  # set in translate_chunks; folds into the cache key
        self.on_progress = on_progress
        # Translate up to N chunks concurrently. The caller decides the default:
        # max_parallel=1 must remain serial; only None means "derive automatically".
        if max_parallel is None:
            rc = ai_config.get_role_config("translator")
            is_local = rc.is_local if hasattr(rc, 'is_local') else False
            self.max_parallel = 1 if is_local else 4
        else:
            self.max_parallel = max(1, min(8, max_parallel))
        # Delta taper: new terms/characters are discovered densely at the start,
        # rarely later. Run delta on the first N chunks, then only every Kth chunk.
        self.delta_dense_first = delta_dense_first
        self.delta_every = max(1, delta_every)
        self.enable_delta = enable_delta
        self.content_type = content_type
        self.content_type_prompting_enabled = content_type_prompting_enabled
        self._prompt_content_type = content_type if content_type_prompting_enabled else ""
        self.retry_backoff_seconds = (
            retry_backoff_seconds
            if retry_backoff_seconds is not None
            else [1, 3, 7]
        )
        self.quality_guard_level = quality_guard_level
        self.prev_context_lines = prev_context_lines
        # Previous-translation tail: subtitle chunks are shorter, so pull more
        # lines (3). Novel chunks are longer, so 2 lines suffice.
        if prev_context_lines is None:
            self.prev_context_lines = 3 if content_type == "subtitle" else 2

        # Running context: last N translated lines from previous chunks
        # This creates a "chain of continuity" so the AI maintains consistent
        # tone, pronouns, and terminology across chunks.
        self._prev_translations: list[str] = []
        self._custom_rule = ""
        # Checkpoint lock: protects session manager writes when concurrency > 1.
        # Wave-based processing already serializes saves within a wave, but this
        # lock adds safety against future refactors or delta task races.
        self._checkpoint_lock = asyncio.Lock()
        if rule_id:
            try:
                from memory.rules import RuleManager
                rm = RuleManager(project_root, target_lang=target_lang)
                rule = rm.get(rule_id)
                if rule:
                    self._custom_rule = rm.compile(rule)
            except Exception:
                pass

        # Import components. Import orchestration first to resolve the pre-existing
        # translator<->orchestration circular import regardless of caller order.
        from orchestration.session_manager import SessionManager
        from knowledge import KnowledgeCompiler
        from memory import VersionTracker
        from translation import TranslationCache
        from translator.translator_ai import TranslatorAI
        from director.delta_updater import DirectorDelta

        self.compiler = KnowledgeCompiler(project_root, target_lang=target_lang, content_type=self.content_type)
        self.cache = TranslationCache(project_root)
        self.versions = VersionTracker(project_root)
        self.translator = TranslatorAI(ai_config)
        self.delta_updater = DirectorDelta(project_root, ai_config, project_id=project_id, target_lang=target_lang)
        self.session_manager = SessionManager(project_root)

        # State
        self._running = False
        self._was_paused = False
        self._session_id: Optional[str] = None
        # Project genre (read once at translate start, after bootstrap) — drives the
        # genre-specific prompt block and keeps the system prompt stable for caching.
        self._genre: str = ""

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def was_paused(self) -> bool:
        return self._was_paused

    # ─── Main Loop ─────────────────────────────────────────────

    @track_usage
    @track_processing
    async def translate_chunks(
        self,
        chunks: list[dict],
        file_id: str,
        content_type: str = "novel",
        session_id: str = "",
        chapter_indices: list[int] | None = None,
    ) -> dict:
        """
        Translate chunks in a loop. Supports resume and chapter filtering.

        Args:
            session_id: Resume from an existing session (skips already-translated chunks)
            chapter_indices: Optional list of 1-indexed chapter numbers to translate (empty = all)

        Returns:
            { session_id, total_chunks, completed_chunks, failed_chunks, cached_chunks }
        """
        # Filter by chapter if specified
        if chapter_indices:
            wanted = set(chapter_indices)
            chunk_filter = [(i, c) for i, c in enumerate(chunks) if self._chunk_chapter(c) in wanted]
            if not chunk_filter:
                logger.warning("chapter_indices %s matched no chunks", chapter_indices)
                return {"session_id": "", "total_chunks": 0, "completed_chunks": 0, "failed_chunks": 0, "cached_chunks": 0}
            filtered_indices = [p[0] for p in chunk_filter]
            working_chunks = [p[1] for p in chunk_filter]
        else:
            filtered_indices = list(range(len(chunks)))
            working_chunks = chunks

        self._file_id = file_id
        # Resume or create session
        existing_translations: dict = {}
        if session_id:
            session = self.session_manager.get_session(session_id)
            if session:
                self._session_id = session_id
                existing_translations = self.session_manager.get_translated_chunks(session_id)
                logger.info(f"Resuming session {session_id[:8]} ({len(existing_translations)} chunks done)")
            else:
                session_id = ""

        if not self._session_id or not session_id:
            session = self.session_manager.create_session(
                file_id=file_id,
                total_chunks=len(working_chunks),
                content_type=content_type,
                chunk_data=working_chunks,
            )
            self._session_id = session["id"]

        chunk_ids = session.get("chunk_ids", [])
        self._running = True
        # Read genre once (after any bootstrap) — stable for the whole run.
        # Prefer explicit project metadata.genre[0] (from config.json) so specialized
        # tags like game/subtitle/technical/romance/sci_fi aren't collapsed by GENRE_TO_KB.
        self._genre = ""
        try:
            cfg_path = self.project_root / "config.json"
            if cfg_path.exists():
                import json as _json
                from orchestration.genres import pick_primary_genre
                cfg_data = _json.loads(cfg_path.read_text(encoding="utf-8"))
                md_genres = (cfg_data.get("metadata") or {}).get("genre") or []
                picked = pick_primary_genre(md_genres)
                if picked:
                    self._genre = picked
            if not self._genre:
                self._genre = (self.compiler.style.get_style() or {}).get("genre", "") or ""
        except Exception:
            self._genre = ""

        # Fingerprint the static translator prompt so any prompt change (genre,
        # source_lang, naturalness rules, style guide, template) auto-invalidates
        # cached translations. Computed once — it's project-stable for the run.
        try:
            from translator.translator_ai import prompt_fingerprint
            self._prompt_fp = prompt_fingerprint(
                target_lang=self.target_lang, genre=self._genre, source_lang=self.source_lang,
                honorific_rule=self.compiler.style.get_honorific_rule(),
                style_guide=self._format_style_guide(), custom_rule=self._custom_rule,
                content_type=self._prompt_content_type,
            )
        except Exception:
            self._prompt_fp = ""
        self._prompt_fp += f":{POLICY_VERSION}:{getattr(self.translator, 'model', '')}"
        existing_translations = {
            cid: items for cid, items in existing_translations.items()
            if items and all(not item.get("error") and not translation_error(item.get("text", ""), item.get("translation", ""), item.get("node_kind", "")) for item in items)
        }

        completed = 0
        failed = 0
        cached = 0
        consecutive_failures = 0
        processed = 0  # monotonic progress counter (never jumps backward)
        delta_tasks: list[asyncio.Task] = []
        failed_items: list[tuple] = []  # (chunk, chunk_id, original_idx) to retry once at end

        logger.info(f"TranslationLoop: {'resuming' if session_id else 'starting'} {len(working_chunks)} chunks (delta={self.enable_delta})")
        prev_lines: list[str] = []  # continuity seed, re-seeded between waves
        # On resume, rebuild continuity from the last translated chunk.
        # Resume uses validated prose only, without parser/index prefixes.
        if existing_translations and chunk_ids:
            chunk_ids_sorted = sorted(existing_translations.keys())
            last_chunk_id = chunk_ids_sorted[-1]
            try:
                last_pos = chunk_ids.index(last_chunk_id)
            except ValueError:
                last_pos = len(chunk_ids_sorted)
            last_items = existing_translations[last_chunk_id]
            last_lines = [
                visible_text(it.get('translation', '').strip())
                for idx, it in enumerate(last_items)
                if it.get("translation", "").strip() and is_translatable(it.get('text', '')) and not it.get('protected') and not minimal_route(it.get("text", ""), it.get("node_kind", ""), self._prompt_content_type)
            ]
            n = self.prev_context_lines
            prev_lines = last_lines[-n:] if n > 0 else []

        # Build the to-do list (skip already-translated chunks on resume).
        todo: list[tuple[int, int, str, dict]] = []  # (pos, original_idx, chunk_id, chunk)
        for i, chunk in enumerate(working_chunks):
            original_idx = filtered_indices[i]
            chunk_id = chunk_ids[i] if i < len(chunk_ids) else f"chunk_{original_idx:04d}"
            if chunk_id in existing_translations:
                completed += 1
                if self.on_progress:
                    self.on_progress(completed, len(chunks), "cached", chunk_id=chunk_id)
                continue
            todo.append((i, original_idx, chunk_id, chunk))

        logger.info(f"TranslationLoop: {len(todo)} chunk(s) to do (parallel={self.max_parallel})")

        try:
            # Translate in ordered waves of max_parallel: chunks within a wave run
            # concurrently (the slow LLM calls), then results are saved SERIALLY in
            # source order — so session checkpoints never race, and continuity is
            # re-seeded from each wave's output for the next wave.
            K = self.max_parallel
            for wave_start in range(0, len(todo), K):
                if not self._running:
                    logger.info("TranslationLoop: paused")
                    self.session_manager.pause_session(self._session_id)
                    break

                wave = todo[wave_start:wave_start + K]
                seed = list(prev_lines)  # snapshot — every chunk in this wave sees the same recent context

                async def _run(wave_idx, item, _seed=seed):
                    chunk_seed = list(_seed)
                    # Parallel wave lookbehind: give chunks 1..K-1 the last 4 source lines
                    # of the immediately preceding chunk so cross-chunk pronouns stay accurate
                    # without sacrificing parallel speed.
                    if wave_idx > 0 and self.prev_context_lines > 0:
                        prev_src_items = wave[wave_idx - 1][3].get("items", [])
                        tail_src = [
                            it.get("text", "").strip()
                            for it in prev_src_items[-4:]
                            if it.get("text", "").strip()
                        ]
                        if tail_src:
                            chunk_seed.extend(
                                f"[Prev source — reference only, do NOT translate]: {s}"
                                for s in tail_src
                            )
                    try:
                        res = await self._translate_with_backoff(item[3], item[1], chunk_seed)
                        return (item, res, None)
                    except Exception as e:  # noqa: BLE001 — recorded per-chunk below
                        return (item, None, e)

                wave_results = await asyncio.gather(*[_run(idx, it) for idx, it in enumerate(wave)])

                fatal_error = next((error for _, _, error in wave_results
                                    if isinstance(error, httpx.HTTPStatusError)
                                    and error.response.status_code in {400, 401, 402, 403, 404, 422}), None)
                # Process IN SOURCE ORDER: serial saves (no race) + delta + continuity.
                for (pos, original_idx, chunk_id, chunk), res, err in wave_results:
                    processed += 1
                    if err is not None:
                        logger.error(f"Chunk {original_idx} failed: {err}")
                        failed += 1
                        consecutive_failures += 1
                        if not isinstance(err, ValueError):
                            failed_items.append((chunk, chunk_id, original_idx))
                        async with self._checkpoint_lock:
                            self.session_manager.mark_chunk_failed(self._session_id, chunk_id, str(err))
                        if self.on_progress:
                            self.on_progress(processed, len(chunks), f"failed: {err}", chunk_id=chunk_id)
                        continue

                    consecutive_failures = 0

                    if res.get("cached"):
                        cached += 1
                    else:
                        completed += 1

                    async with self._checkpoint_lock:
                        self.session_manager.save_chunk_translation(self._session_id, chunk_id, res["items"])

                    if self.enable_delta and not res.get("cached"):
                        # Skip redundant Delta on chunks 0..2 when Bootstrap already populated
                        # the project dictionary from the opening sample.
                        bootstrapped = len(self.compiler.dictionary.get_all()) >= 10 if hasattr(self.compiler.dictionary, "get_all") else False
                        if bootstrapped and pos < 3:
                            run_delta = False
                        else:
                            run_delta = (pos < self.delta_dense_first) or (pos % self.delta_every == 0)
                        if run_delta:
                            delta_chunk = {**chunk, "id": chunk_id}
                            delta_tasks.append(asyncio.create_task(self._safe_delta(delta_chunk, res["items"])))

                    if res.get("lines") and self.prev_context_lines > 0:
                        prev_lines.extend(res["lines"])
                        prev_lines = prev_lines[-(self.prev_context_lines * 3):]

                    if self.on_progress:
                        self.on_progress(processed, len(chunks), "translated", chunk_id=chunk_id)

                if fatal_error is not None:
                    self.session_manager.pause_session(self._session_id)
                    raise RuntimeError(f'AI provider rejected translation request (HTTP {fatal_error.response.status_code}). Check provider/model settings or API balance before retrying; source retained.') from fatal_error

                # Circuit breaker: stop early if 5 consecutive chunks fail (prevents burning API requests on persistent outage/quota errors)
                if consecutive_failures >= 5:
                    logger.error(f"TranslationLoop circuit breaker tripped after {consecutive_failures} consecutive chunk failures; pausing session")
                    self.session_manager.pause_session(self._session_id)
                    self._running = False
                    self._was_paused = True
                    break

            # Retry failed chunks once before finalizing (transient errors, rate limits)
            if self._running and failed_items:
                logger.info(f"TranslationLoop: retrying {len(failed_items)} failed chunk(s)")
                for chunk, chunk_id, original_idx in failed_items:
                    processed += 1
                    try:
                        result = await self._translate_with_backoff(chunk, original_idx, prev_lines)
                        async with self._checkpoint_lock:
                            self.session_manager.save_chunk_translation(
                                self._session_id, chunk_id, result["items"],
                            )
                        failed -= 1
                        completed += 1
                        if self.on_progress:
                            self.on_progress(processed, len(chunks), "translated", chunk_id=chunk_id)
                    except Exception as e:
                        logger.error(f"Chunk {original_idx} failed again on retry: {e}")
                    # No fixed sleep; backoff is internal to _translate_with_backoff
            if self._running:
                if failed:
                    self.session_manager.pause_session(self._session_id)
                else:
                    self.session_manager.complete_session(self._session_id)
                assembled = self.session_manager.assemble_translated_content(
                    self._session_id, chunks
                )
                output_dir = self.project_root / "translated"
                self.session_manager.save_translated_output(
                    self._session_id, assembled, output_dir,
                    f"{file_id}_translated.json",
                )

        finally:
            # Wait for pending Director updates before the caller syncs memory files.
            if delta_tasks:
                await asyncio.gather(*delta_tasks, return_exceptions=True)
            self._running = False

        return {
            "session_id": self._session_id,
            "total_chunks": len(chunks),
            "completed_chunks": completed,
            "failed_chunks": failed,
            "cached_chunks": cached,
        }

    @staticmethod
    def _chunk_chapter(chunk: dict) -> int:
        """Extract chapter number from a chunk.

        Looks for integer chapter in chunk["context"]["chapter"] or item["chapter"].
        Parses string titles like "Chuong 12", "Chapter 12", "\u7b2c12\u7ae0".
        Falls back to chunk_index+1 if no parseable chapter is found.
        """
        import re
        # Try context.chapter first
        ctx = chunk.get("context", {})
        ch = ctx.get("chapter")
        if ch is None:
            # Try first item
            items = chunk.get("items", [])
            if items:
                ch = items[0].get("chapter")

        if ch is None:
            return chunk.get("chunk_index", 0) + 1

        # Already an int
        if isinstance(ch, (int, float)):
            return int(ch)

        # Parse string: extract first number
        if isinstance(ch, str):
            m = re.search(r'(\d+)', ch)
            if m:
                return int(m.group(1))

        return chunk.get("chunk_index", 0) + 1

    async def _translate_with_backoff(self, chunk: dict, chunk_index: int,
                                       prev_lines: Optional[list[str]] = None) -> dict:
        """Translate a chunk with exponential backoff for transient provider errors.

        Backoff sequence: 2s, 5s, 10s (then propagate the exception).
        Only retries on network/HTTP errors (429/5xx); validation/batch parse
        failures flow through immediately because TranslatorAI already handles
        those with its own fallback chain.
        """
        backoffs = self.retry_backoff_seconds
        last_exc = None
        for attempt in range(len(backoffs) + 1):  # first attempt + 3 retries
            try:
                return await self._translate_single_chunk(chunk, chunk_index, prev_lines)
            except Exception as e:
                if isinstance(e, ValueError):
                    raise
                err_str = str(e).lower()
                is_transient = any(
                    pat in err_str for pat in ("429", "503", "502", "rate limit",
                                               "rate_limit", "too many requests",
                                               "timeout", "service unavailable",
                                               "connection")
                )
                if not is_transient or attempt >= len(backoffs):
                    raise  # non-transient or out of retries
                delay = backoffs[attempt]
                logger.warning(
                    f"Chunk {chunk_index} transient error (attempt {attempt + 1}/"
                    f"{len(backoffs) + 1}): {e}, backing off {delay}s"
                )
                await asyncio.sleep(delay)

        # Should not reach here, but defensive
        raise last_exc or RuntimeError(f"Chunk {chunk_index} failed after backoff")

    async def _translate_single_chunk(self, chunk: dict, chunk_index: int,
                                      prev_lines: Optional[list[str]] = None) -> dict:
        """
        Translate a single chunk with cache check.

        prev_lines: recent translated lines for continuity (passed in, not read
        from shared state, so this is safe to run concurrently). Returns the
        chunk's own translated lines under "lines" so the caller can re-seed.

        Returns:
            {
                "items": [...],  # translated items
                "cached": bool,  # was this a cache hit
            }
        """
        # Get current knowledge versions
        versions = self.versions.get_versions()

        # Build context (CODE - no AI). Chunks store text per-item, so combine them.
        items = chunk.get("items", [])
        chunk_text = chunk.get("text") or " ".join(it.get("text", "") for it in items)
        ch_no = self._chunk_chapter(chunk)
        cid = chunk.get("id", f"chunk_{chunk_index}")
        context, metadata, compiler_output = self.compiler.build_for_prompt(
            chunk_text=chunk_text,
            chunk_id=chunk.get("id", f"chunk_{chunk_index}"),
            current_chapter=ch_no, file_id=getattr(self, '_file_id', ''), current_chunk=chunk_index,
        )

        # Inject previous translation context for continuity (cross-chunk chain).
        # This lets the AI maintain consistent tone, pronouns, and terminology
        # across chunks without guessing. prev_lines is passed in (not read from
        # shared state) so concurrent waves are safe.
        if prev_lines and self.prev_context_lines > 0:
            n = self.prev_context_lines
            recent = prev_lines[-n:]
            context += "\n\n## Previous Translation\n" + "\n".join(recent)

        import hashlib
        story_context = metadata.get('story_context', '')
        story_fp = ':story:' + hashlib.sha256(story_context.encode()).hexdigest()[:16] + f':{getattr(self, "_file_id", "")}:{chunk_index}' if story_context else ''
        # First pass (CODE): serve cache hits, collect cache misses to translate together.
        results: list[Optional[dict]] = [None] * len(items)
        pending: list[tuple[int, dict]] = []  # (result_index, item) for cache misses
        for idx, item in enumerate(items):
            item_text = item.get("text", "")
            if item.get("protected") or not is_translatable(item_text):
                results[idx] = {**item, "translation": item_text, "model": "passthrough", "status": "passthrough"}
                continue
            route_fp = self._prompt_fp + story_fp + (":minimal" if minimal_route(item_text, item.get("node_kind", ""), self._prompt_content_type) else ":full")
            cached_translation = self.cache.get(
                chunk_text=item_text,
                dictionary_version=versions["dictionary"],
                wiki_version=versions["wiki"],
                style_version=versions["style"],
                prompt_fingerprint=route_fp,
            )
            if cached_translation and not translation_error(item_text, cached_translation, item.get("node_kind", "")):
                results[idx] = {**item, "translation": cached_translation, "model": "cache"}
            else:
                pending.append((idx, item))

        # Second pass: translate ALL cache misses in one batched call. This sends the large
        # translator system prompt once per chunk instead of once per item, and lets the model
        # see adjacent lines together (better flow). translate_batch degrades gracefully
        # (full batch -> mini-batch of 5 -> item-by-item) on parse/HTTP failure.
        if pending:
            from usage.meter import UsageMeter
            UsageMeter.set_context(project_id=self.project_id, role="translator")

            # 4C: Placeholder-lock. Mask LOCKED glossary terms (names/places/factions)
            # with opaque ⟦n⟧ tokens before translation so the LLM cannot alter or
            # re-transliterate them, then substitute the locked target back in. The
            # cache stays keyed by ORIGINAL text. No-op when nothing is locked.
            locked_terms = self._collect_locked_terms(compiler_output)
            ph_map: dict[str, str] = {}            # "⟦n⟧" -> locked target / original code token
            src_to_ph: dict[str, str] = {}         # source term -> "⟦n⟧" (consistent per chunk)
            masked_items = []
            for _, it in pending:
                raw_text = it.get("text", "")
                if self.content_type in ("game", "subtitle"):
                    raw_text = self._mask_code_placeholders(raw_text, src_to_ph, ph_map)
                masked_text = self._mask_locked_terms(raw_text, locked_terms, src_to_ph, ph_map)
                masked_items.append({**it, "text": masked_text})
            translated_items = await self.translator.translate_batch(
                items=masked_items,
                target_lang=self.target_lang,
                context=context,
                glossary=self._format_glossary(metadata, compiler_output),
                characters=self._format_characters(metadata, compiler_output),
                honorific_rule=self.compiler.style.get_honorific_rule(),
                name_rule="preserve original order",
                style_guide=self._format_style_guide(),
                custom_rule=self._custom_rule,
                genre=self._genre,
                source_lang=self.source_lang,
                content_type=self._prompt_content_type,
                quality_guard_level=self.quality_guard_level,
            )
            for (idx, item), tr in zip(pending, translated_items):
                translation_text = self._unmask_locked_terms(tr.get("translation", ""), ph_map)
                # Observability: log leftover placeholder tokens that survived unmasking
                leftover = re.findall(r"⟦\s*\d+\s*⟧", translation_text)
                if leftover:
                    logger.warning(f"Chunk {cid}: {len(leftover)} placeholder token(s) survived unmasking: {leftover[:3]}")
                error = tr.get("error") or translation_error(item.get("text", ""), translation_text, item.get("node_kind", ""))
                # Single-segment recovery: if 1 segment fails validation (marker drift,
                # quote/language quality guard, or short-segment expansion), retry JUST
                # this 1 segment (unmasked + relaxed guard) instead of discarding all 20
                # segments of the chunk.
                is_marker_err = bool(leftover) or (
                    isinstance(error, str) and ("marker" in error.lower() or "placeholder" in error.lower())
                )
                is_soft_guard_err = isinstance(error, str) and any(
                    k in error.lower() for k in ("quality", "expanded", "quote", "language", "subtitle")
                )
                if error and (is_marker_err or is_soft_guard_err):
                    logger.info(
                        f"Chunk {cid} seg {item.get('source_ref', idx)}: validation error ({error}); "
                        f"retrying single segment"
                    )
                    try:
                        retry_out = await self.translator.translate_batch(
                            items=[item],
                            target_lang=self.target_lang,
                            context=context,
                            glossary=self._format_glossary(metadata, compiler_output),
                            characters=self._format_characters(metadata, compiler_output),
                            honorific_rule=self.compiler.style.get_honorific_rule(),
                            name_rule="preserve original order",
                            style_guide=self._format_style_guide(),
                            custom_rule=self._custom_rule,
                            genre=self._genre,
                            source_lang=self.source_lang,
                            content_type=self._prompt_content_type,
                            quality_guard_level="fast",
                        )
                        if retry_out:
                            recovered_text = (retry_out[0].get("translation") or "").strip()
                            recovered_err = retry_out[0].get("error") or translation_error(
                                item.get("text", ""), recovered_text, item.get("node_kind", "")
                            )
                            has_leftover = bool(re.findall(r"⟦\s*\d+\s*⟧", recovered_text))
                            if recovered_text and not recovered_err and not has_leftover:
                                translation_text = recovered_text
                                error = None
                                tr = retry_out[0]
                            elif recovered_text and not has_leftover and is_soft_guard_err:
                                # Non-empty clean retry still tripped soft heuristic guard
                                # (e.g. quirky dialogue quotes or concise source line):
                                # accept with warning rather than failing the whole 20-line chunk.
                                logger.warning(
                                    f"Chunk {cid} seg {item.get('source_ref', idx)}: accepting retried segment "
                                    f"despite soft guard ({recovered_err})"
                                )
                                translation_text = recovered_text
                                error = None
                                tr = retry_out[0]
                    except Exception as retry_exc:
                        logger.warning(f"Chunk {cid} single-segment recovery failed: {retry_exc}")
                if error:
                    raise ValueError(f"Unsafe translation in segment {item.get('source_ref', idx)}: {error}")
                self.cache.set(
                    chunk_text=item.get("text", ""),
                    translation=translation_text,
                    dictionary_version=versions["dictionary"],
                    wiki_version=versions["wiki"],
                    style_version=versions["style"],
                    chunk_id=cid,
                    prompt_fingerprint=self._prompt_fp + story_fp + (":minimal" if minimal_route(item.get("text", ""), item.get("node_kind", ""), self._prompt_content_type) else ":full"),
                )
                results[idx] = {**item, "translation": translation_text, "model": tr.get("model", "unknown")}

        # Safety: fill any slot left unset (e.g. batch returned fewer items than expected).
        for idx, item in enumerate(items):
            if results[idx] is None:
                raise ValueError(f"Missing translation for segment {idx}")

        # Only validated prose seeds continuity; never expose internal indices.
        translated_lines = []
        for idx, r in enumerate(results):
            if r and r.get("translation") and is_translatable(r.get('text', '')) and not r.get('protected') and not minimal_route(r.get("text", ""), r.get("node_kind", ""), self._prompt_content_type):
                translated_lines.append(visible_text(r["translation"].strip()))

        return {
            "items": results,
            "cached": not pending,
            "lines": translated_lines,
        }

    async def translate_chunk_with_delta(
        self,
        chunk: dict,
        chunk_index: int,
    ) -> dict:
        """
        Translate a chunk and trigger delta update (for use in translation loop).
        """
        # Translate
        result = await self._translate_single_chunk(chunk, chunk_index)

        # Trigger delta update (async - don't wait)
        asyncio.create_task(
            self._safe_delta(chunk, result["items"])
        )

        return result

    def pause(self):
        """Pause the translation loop."""
        self._running = False
        self._was_paused = True
        if self._session_id:
            self.session_manager.pause_session(self._session_id)
        logger.info("TranslationLoop: paused")

    def resume(self):
        """Resume the translation loop."""
        self._running = True
        logger.info("TranslationLoop: resumed")

    # ─── Helpers ─────────────────────────────────────────────

    # 4C: Placeholder-locking — protect LOCKED glossary terms from the LLM.
    @staticmethod
    def _collect_locked_terms(compiler_output) -> list[tuple[str, str]]:
        """(source, target) for locked terms in this chunk, longest source first
        (so 李明 is masked before 李 — avoids partial clobbering)."""
        terms = getattr(compiler_output, "relevant_dictionary", None) or []
        seen: set[str] = set()
        out: list[tuple[str, str]] = []
        for t in terms:
            if not t.get("locked"):
                continue
            src = (t.get("source") or "").strip()
            tgt = (t.get("target") or "").strip()
            if not src or not tgt or src in seen:
                continue
            seen.add(src)
            out.append((src, tgt))
        out.sort(key=lambda st: len(st[0]), reverse=True)
        return out

    _CODE_PLACEHOLDER_RE = re.compile(
        r"(?:"
        r"\\[NnVvPpCcGgIiFf]\[[^\]]+\]"           # RPG Maker codes: \N[1], \C[3], \V[10]
        r"|\\(?:n|r|t)"                            # Escaped newlines/tabs: \n, \t
        r"|\{\\[a-zA-Z0-9_\\&.,()\-]+\}"           # ASS override tags: {\i1}, {\pos(10,20)}
        r"|\{[A-Za-z0-9_.:!\-]+\}"                 # Format placeholders: {0}, {player_name}, {hp:.1f}
        r"|%(?:\d+\$)?[+#0\- ]*\d*(?:\.\d+)?[sdifuxX%]"  # printf: %s, %d, %1$s, %.2f
        r"|</?[a-zA-Z][a-zA-Z0-9_=#\"'.:-]*(?:\s+[^<>]*)?/?>"  # Rich-text/HTML/Unity tags: <color=#fff>, </b>
        r")"
    )

    @classmethod
    def _mask_code_placeholders(
        cls,
        text: str,
        src_to_ph: dict[str, str],
        ph_map: dict[str, str],
    ) -> str:
        """Mask game/subtitle code tokens ({0}, %s, \\N[1], <color=...>, \\n) with ⟦n⟧
        so the LLM preserves them verbatim and never crashes the game/player."""
        if not text:
            return text

        def _repl(match: re.Match) -> str:
            tok = match.group(0)
            ph = src_to_ph.get(tok)
            if ph is None:
                ph = f"⟦{len(ph_map)}⟧"
                src_to_ph[tok] = ph
                ph_map[ph] = tok
            return ph

        return cls._CODE_PLACEHOLDER_RE.sub(_repl, text)

    @staticmethod
    def _mask_locked_terms(text: str, locked_terms: list[tuple[str, str]],
                           src_to_ph: dict[str, str], ph_map: dict[str, str]) -> str:
        """Replace each locked source term with an opaque ⟦n⟧ token. Placeholder
        assignment is consistent within a chunk (same term → same token)."""
        if not text or not locked_terms:
            return text
        for src, tgt in locked_terms:
            if src and src in text:
                ph = src_to_ph.get(src)
                if ph is None:
                    ph = f"⟦{len(ph_map)}⟧"
                    src_to_ph[src] = ph
                    ph_map[ph] = tgt
                pattern = re.escape(src)
                if src[0].isascii() and src[0].isalnum():
                    pattern = r"(?<!\w)" + pattern
                if src[-1].isascii() and src[-1].isalnum():
                    pattern += r"(?!\w)"
                text = re.sub(pattern, lambda match: ph, text)
        return text

    @staticmethod
    def _unmask_locked_terms(text: str, ph_map: dict[str, str]) -> str:
        """Substitute ⟦n⟧ tokens back to their locked target. Tolerant of stray
        spaces the LLM may insert inside the brackets."""
        if not text or not ph_map:
            return text
        for ph, tgt in ph_map.items():
            if ph in text:
                text = text.replace(ph, tgt)
        # Tolerant fallback for altered tokens (e.g. "⟦ 0 ⟧").
        if "⟦" in text:
            text = re.sub(r"⟦\s*(\d+)\s*⟧",
                          lambda m: ph_map.get(f"⟦{m.group(1)}⟧", m.group(0)), text)
        return text

    def _format_style_guide(self) -> str:
        """Format style guide conventions for translator prompt (A4)."""
        return self.compiler.style.get_for_prompt()

    def _format_glossary(self, metadata: dict, compiler_output=None) -> str:
        """Format glossary terms for translator prompt."""
        term_count = metadata.get("term_count", 0)
        if term_count == 0:
            return ""

        # compiler_output is always provided from build_for_prompt; the else
        # branch is a defensive fallback that should never fire in normal flow.
        if compiler_output and compiler_output.relevant_dictionary:
            terms = compiler_output.relevant_dictionary
        else:
            return ""

        if not terms:
            return ""

        lines = ["Key terms:"]
        for term in terms[:15]:
            locked = " [LOCKED]" if term.get("locked") else ""
            category = term.get("category", "general")
            if category == "title":
                lines.append(f"- **{term['source']} → {term['target']}** [TITLE]{locked}")
            elif category == "name":
                lines.append(f"- {term['source']} → {term['target']} [NAME]{locked}")
            elif category == "place":
                lines.append(f"- {term['source']} → {term['target']} [PLACE]{locked}")
            else:
                lines.append(f"- {term['source']} → {term['target']}{locked}")

        return "\n".join(lines)

    def _format_characters(self, metadata: dict, compiler_output=None) -> str:
        """Format character info for translator prompt."""
        entity_count = metadata.get("entity_count", 0)
        if entity_count == 0:
            return ""

        # compiler_output is always provided from build_for_prompt; the else
        # branch is a defensive fallback that should never fire in normal flow.
        if compiler_output and compiler_output.relevant_wiki:
            entities = compiler_output.relevant_wiki
        else:
            return ""

        if not entities:
            return ""

        lines = ["Active characters:"]
        for entity in entities[:5]:
            name = entity.get("name", "")
            role = entity.get("role", "")
            speech_parts = []
            speech = entity.get("speech_pattern", "")
            if speech:
                speech_parts.append(speech)
            voice = entity.get("voice_profile", "")
            if voice:
                speech_parts.append(f"giọng: {voice}")
            self_term = entity.get("self_term", "")
            if self_term:
                speech_parts.append(f'tự xưng "{self_term}"')
            address = entity.get("address_default", "")
            if address:
                speech_parts.append(f'gọi người khác "{address}"')
            if speech_parts:
                desc = " · ".join(speech_parts)
                lines.append(f"- {name}: {role} ({desc})")
            else:
                lines.append(f"- {name}: {role}")

        return "\n".join(lines)

    async def _safe_delta(self, chunk: dict, items: list[dict]) -> None:
        """Fire-and-forget delta update with error logging so unhandled exceptions
        from DirectorDelta.update are not silently swallowed by asyncio."""
        try:
            await self.delta_updater.update(chunk, items)
        except Exception as e:
            logger.error(f"DirectorDelta failed for chunk {chunk.get('id', '?')}: {e}", exc_info=True)
