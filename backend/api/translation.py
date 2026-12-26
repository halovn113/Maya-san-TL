"""
Translation endpoints - translation pipeline management.
"""

import asyncio
import hashlib
import json
import logging
from usage.meter import UsageMeter, track_usage
from usage.runtime import track_processing
from translator.text_guards import is_translatable, translation_error, run_parts
from pathlib import Path
from fastapi import APIRouter, HTTPException

# Lazy app reference for WebSocket broadcasts — imported inside function to avoid
# circular import at module load time.
def _get_ws_connections():
    try:
        from main import app
        return getattr(app.state, "ws_connections", set())
    except Exception:
        return set()

async def _ws_broadcast(msg: dict):
    connections = _get_ws_connections()
    if not connections:
        return
    dead = set()
    payload = json.dumps(msg)
    for ws in list(connections):
        try:
            await ws.send_text(payload)
        except Exception:
            dead.add(ws)
    connections -= dead

from api.models import BatchTranslationRequest, TranslationStartRequest, MultiFileTranslationStartRequest, MultiFileResumeRequest, MultiFileDiscardRequest

logger = logging.getLogger("novelflow.api.translation")
router = APIRouter(prefix="", tags=["translation"])

AUTO_BOOTSTRAP_TIMEOUT_SECONDS = 180

# In-memory pipeline registry (per project)
_pipelines: dict[str, "TranslationLoop"] = {}
_file_actions: dict[str, str] = {}
_action_tasks: dict[str, asyncio.Task] = {}


def _assert_project_idle(project_id: str):
    if project_id in _file_actions or (_pipelines.get(project_id) and _pipelines[project_id].is_running):
        raise HTTPException(status_code=409, detail="A task is already running for this project")
    if any(task.get("project_id") == project_id and task.get("status") == "running" for task in _task_status.values()):
        raise HTTPException(status_code=409, detail="A task is already running for this project")


def _load_ai_config(root: Path):
    """Load a project AI override, falling back to global defaults."""
    from orchestration.global_config import load_project_config
    return load_project_config(root)


def _knowledge_is_empty(root: Path) -> bool:
    """True if the project has no dictionary terms and no wiki characters yet."""
    from memory import DictionaryManager, WikiManager
    try:
        if DictionaryManager(root).get_all():
            return False
        if WikiManager(root).get_all("character"):
            return False
        return True
    except Exception:
        return True


def _sync_knowledge_to_memory(root: Path):
    """Sync accumulated knowledge (JSON) → memory markdown files for the Memory UI."""
    from director.memory_manager import MemoryManager
    from memory import DictionaryManager, WikiManager

    mm = MemoryManager(root)
    dm = DictionaryManager(root)
    wm = WikiManager(root)

    # Glossary → memory/glossary.md
    entries = list(dm.get_all().values())
    if entries:
        lines = ["# Glossary\n", "*Auto-generated during translation*\n"]
        cats = sorted(set(e.get("category", "General") for e in entries))
        for cat in cats:
            lines.append(f"## {cat}")
            for e in entries:
                if e.get("category", "General") != cat:
                    continue
                term = e.get("source", "") or e.get("term", "")
                trans = e.get("target", "") or e.get("translation", "")
                if term and trans:
                    lines.append(f"- **{term}** → {trans}")
        mm.write_glossary("\n".join(lines))

    # Wiki → memory/characters.md, relationship.md, wikipedia.md
    characters = list(wm.get_all("character").values())
    locations = list(wm.get_all("location").values())
    factions = list(wm.get_all("faction").values())
    all_wiki = characters + locations + factions

    if characters:
        char_lines = ["# Characters\n", "*Auto-generated during translation*\n"]
        for c in characters:
            name = c.get("name", "")
            if not name:
                continue
            char_lines.append(f"\n## {name}\n")
            char_lines.append(f"- **Role**: {c.get('role', 'unknown')}")
            desc = c.get("description", "") or c.get("voice_profile", "")
            if desc:
                char_lines.append(f"- **Description**: {desc}")
            speech = c.get("speech_style", {})
            if speech:
                char_lines.append("- **Speech Style**:")
                for k, v in speech.items():
                    char_lines.append(f"  - {k}: {v}")
            rels = c.get("relationships", [])
            if rels:
                char_lines.append("- **Relationships**:")
                for rel in rels:
                    char_lines.append(f"  - {rel.get('with', '?')}: {rel.get('type', '?')} ({rel.get('dynamic', '?')})")
        mm.write_characters("\n".join(char_lines))

        # Relationships
        rel_lines = ["# Relationships\n", "*Auto-generated during translation*\n"]
        seen = set()
        for c in characters:
            for rel in c.get("relationships", []):
                pair = tuple(sorted([c.get("name", ""), rel.get("with", "")]))
                if pair in seen:
                    continue
                seen.add(pair)
                rel_lines.append(
                    f"- **{c.get('name', '')}** ↔ **{rel.get('with', '?')}**: "
                    f"{rel.get('type', '?')} ({rel.get('dynamic', '?')})"
                )
        if seen:
            mm.write_relationship("\n".join(rel_lines))

    # Wikipedia
    if all_wiki:
        wiki_lines = ["# World Wiki\n", "*Auto-generated during translation*\n"]
        for e in characters:
            name = e.get("name", "")
            desc = e.get("description", "") or e.get("voice_profile", "")
            role = e.get("role", "unknown")
            if name:
                wiki_lines.append(f"## {name} ({role})")
                if desc:
                    wiki_lines.append(desc)
                wiki_lines.append("")
        for l in locations:
            name = l.get("name", "")
            desc = l.get("description", "")
            if name:
                wiki_lines.append(f"## {name} (Location)")
                if desc:
                    wiki_lines.append(desc)
                wiki_lines.append("")
        for f in factions:
            name = f.get("name", "")
            desc = f.get("description", "")
            if name:
                wiki_lines.append(f"## {name} (Faction)")
                if desc:
                    wiki_lines.append(desc)
                wiki_lines.append("")
        mm.write_wikipedia("\n".join(wiki_lines))

    char_count = len(characters)
    entry_count = len(entries)
    logger.info(f"Synced knowledge → memory: {entry_count} glossary, {char_count} chars, {len(all_wiki)} wiki")

def _opening_text(chunks: list[dict], max_chars: int = 6000) -> str:
    """Concatenate the opening chunks' item text for a light bootstrap sample."""
    parts: list[str] = []
    total = 0
    for ch in chunks[:4]:
        for it in ch.get("items", []):
            txt = it.get("text", "")
            if txt:
                parts.append(txt)
                total += len(txt)
            if total >= max_chars:
                return "\n".join(parts)
    return "\n".join(parts)




def _load_translation_config(root: Path) -> dict:
    """Read the optional 'translation' section from config.json.

    Returns a dict with defaults for all CODEX-PLAN-1 settings:
      - previous_translation_tail_enabled: bool (default True)
      - previous_translation_tail_items_subtitle: int (default 3)
      - previous_translation_tail_items_novel: int (default 2)
      - translator_max_concurrency: int | None (default None → derive from provider type)
      - retry_backoff_seconds: list[int] (default [2, 5, 10])
      - content_type_prompting_enabled: bool (default True)
      - quality_guard_level: str (default "balanced")

    Backward compatibility: missing 'translation' key returns all defaults.
    """
    defaults = {
        "previous_translation_tail_enabled": True,
        "previous_translation_tail_items_subtitle": 3,
        "previous_translation_tail_items_novel": 2,
        "translator_max_concurrency": None,
        "retry_backoff_seconds": [2, 5, 10],
        "content_type_prompting_enabled": True,
        "quality_guard_level": "balanced",
        "delta_dense_first": 15,
        "delta_every": 4,
        "tier": "balanced",
    }
    config_path = root / "config.json"
    if not config_path.exists():
        return defaults
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
        cfg = data.get("translation", {})
    except Exception:
        return defaults

    merged = dict(defaults)
    for key, val in cfg.items():
        if key == "retry_backoff_seconds":
            # Accept list[int] only; coerce non-list → default
            if isinstance(val, list) and all(isinstance(v, int) and v >= 0 for v in val):
                merged[key] = val
        elif key == "translator_max_concurrency":
            if val is None or (isinstance(val, int) and 1 <= val <= 8):
                merged[key] = val
        elif key == "previous_translation_tail_items_subtitle":
            if isinstance(val, int) and val >= 0:
                merged[key] = val
        elif key == "previous_translation_tail_items_novel":
            if isinstance(val, int) and val >= 0:
                merged[key] = val
        elif key == "tier":
            if isinstance(val, str) and val.lower() in {"fast", "balanced", "quality"}:
                merged[key] = val.lower()
        elif key in merged:
            merged[key] = val
    return merged

# ── Quality Tier Presets ────────────────────────────────────────────────────
# Three predefined profiles for the AI translation pipeline. Each tier overrides
# specific translation settings from config.json, acting as defaults that users
# can still override via explicit config fields.
#
# Priority order (highest wins):
#   1. Explicit field in config.json `translation` section
#   2. Tier preset (this dict)
#   3. Hardcoded default in _load_translation_config
#
# Tier is per-project, stored in config.json as `translation.tier`.
# When resuming a session, the session's tier is used (stored in checkpoint).

_TIER_PRESETS: dict[str, dict] = {
    "fast": {
        # Maximum speed — thinking OFF, high concurrency, minimal delta.
        # Trade-off: slightly less terminology consistency and nuance.
        "enable_thinking": False,
        "max_tokens": 8192,
        "translator_max_concurrency": 6,
        "delta_dense_first": 2,
        "delta_every": 20,
        "previous_translation_tail_items_novel": 1,
        "previous_translation_tail_items_subtitle": 2,
        "quality_guard_level": "fast",
    },
    "balanced": {
        # Good balance — thinking OFF, moderate concurrency, lean delta.
        # Default tier when none is specified.
        "enable_thinking": False,
        "max_tokens": 8192,
        "translator_max_concurrency": 4,
        "delta_dense_first": 3,
        "delta_every": 12,
        "previous_translation_tail_items_novel": 2,
        "previous_translation_tail_items_subtitle": 3,
        "quality_guard_level": "balanced",
    },
    "quality": {
        # Maximum quality — thinking ON, low concurrency, frequent delta.
        # Trade-off: significantly slower (3-10x depending on provider).
        "enable_thinking": True,
        "max_tokens": 12288,
        "translator_max_concurrency": 2,
        "delta_dense_first": 8,
        "delta_every": 8,
        "previous_translation_tail_items_novel": 3,
        "previous_translation_tail_items_subtitle": 4,
        "quality_guard_level": "strict",
    },
}

def _apply_tier(config: dict, tier: str) -> dict:
    """Merge tier preset into config dict. Explicit config fields override preset.

    Also patches ai_config.enable_thinking and ai_config.max_tokens in-place
    so the provider actually receives the tier settings.
    """
    preset = _TIER_PRESETS.get(tier)
    if not preset:
        return config

    merged = dict(preset)
    merged.update(config)  # explicit config wins

    # Note: enable_thinking and max_tokens are AI config fields, not translation
    # config fields. They are handled by the caller via ai_config override.
    return merged

def _apply_tier_to_ai_config(ai_config, tier: str):
    """Override ai_config.enable_thinking and max_tokens based on tier.

    Only overrides if the tier preset specifies these values. User-explicit
    config.json values take priority — but since we cannot distinguish "user
    set enable_thinking=false" from "default null", we always apply the tier
    override. This is acceptable because tier is an intentional user choice.
    """
    preset = _TIER_PRESETS.get(tier)
    if not preset:
        return
    if "enable_thinking" in preset:
        ai_config.enable_thinking = preset["enable_thinking"]
    if "max_tokens" in preset:
        ai_config.max_tokens = preset["max_tokens"]
    # Also override per-role configs if mode is separate
    for role_name in ("director", "translator", "assistant"):
        rc = getattr(ai_config, role_name, None)
        if rc and isinstance(rc, type(ai_config.translator)):
            if "enable_thinking" in preset:
                rc.enable_thinking = preset["enable_thinking"]
            if "max_tokens" in preset:
                rc.max_tokens = preset["max_tokens"]

def _ai_config_fingerprint(ai_config) -> str:
    """Hash effective AI config so cached pipelines refresh without exposing secrets."""
    raw = json.dumps(ai_config.to_dict(), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _get_or_create_pipeline(project: dict, target_lang: str = "", enable_delta: bool = True, content_type: str = "novel", rule_id: str = "", tier: str = "balanced"):
    """Get or create a v0.2 TranslationLoop. target_lang overrides project default."""
    from translation.translation_loop import TranslationLoop

    project_id = project["id"]
    tgt = target_lang or project.get("target_lang", "") or "vi"
    src = project.get("source_lang", "") or ""
    rule_id = rule_id or ""
    root = Path(project["root_path"])
    ai_config = _load_ai_config(root)

    # Load CODEX-PLAN-1 translation settings (backward-compatible defaults)
    tx_cfg = _load_translation_config(root)

    # Apply the requested quality tier; fall back to the project setting only
    # when callers omit or pass an invalid tier.
    tier = tier if tier in _TIER_PRESETS else tx_cfg.get("tier", "balanced")
    tx_cfg = _apply_tier(tx_cfg, tier)
    _apply_tier_to_ai_config(ai_config, tier)
    config_fingerprint = _ai_config_fingerprint(ai_config)

    prev_tail_enabled = bool(tx_cfg.get("previous_translation_tail_enabled", True))

    # Determine max_parallel.
    # Priority: user config > provider-type default.
    # Cloud providers can safely use concurrency even with prev-tail enabled because
    # the wave-based approach re-seeds continuity between waves. Local providers
    # stay serial (1) to avoid Ollama queue contention.
    cfg_max = tx_cfg.get("translator_max_concurrency")
    if cfg_max is not None:
        max_parallel = max(1, min(8, cfg_max))
    else:
        try:
            translator_local = ai_config.get_role_config("translator").is_local
        except Exception:
            translator_local = False
        max_parallel = 1 if translator_local else 3

    # Previous-translation tail item count (subtitle=3, novel=2 unless overridden)
    if content_type == "subtitle":
        prev_lines = int(tx_cfg.get("previous_translation_tail_items_subtitle", 3))
    else:
        prev_lines = int(tx_cfg.get("previous_translation_tail_items_novel", 2))
    if not prev_tail_enabled:
        prev_lines = 0
    retry_backoff_seconds = tx_cfg.get("retry_backoff_seconds", [2, 5, 10])
    content_type_prompting_enabled = bool(tx_cfg.get("content_type_prompting_enabled", True))
    quality_guard_level = str(tx_cfg.get("quality_guard_level", "balanced")).lower()
    if quality_guard_level not in {"off", "fast", "balanced", "strict"}:
        quality_guard_level = "balanced"
    delta_dense_first = int(tx_cfg.get("delta_dense_first", 15))
    delta_every = int(tx_cfg.get("delta_every", 4))

    # Rebuild if any project-stable translator setting changed. Never replace a
    # running pipeline: the caller must receive 409 instead of starting in parallel.
    if project_id in _pipelines:
        existing = _pipelines[project_id]
        settings_changed = (
            existing.target_lang != tgt or existing.enable_delta != enable_delta
            or getattr(existing, "_rule_id", "") != rule_id
            or getattr(existing, "content_type", "") != content_type
            or getattr(existing, "source_lang", "") != src
            or getattr(existing, "max_parallel", None) != max_parallel
            or getattr(existing, "prev_context_lines", None) != prev_lines
            or getattr(existing, "retry_backoff_seconds", None) != retry_backoff_seconds
            or getattr(existing, "content_type_prompting_enabled", True) != content_type_prompting_enabled
            or getattr(existing, "quality_guard_level", "balanced") != quality_guard_level
            or getattr(existing, "delta_dense_first", 15) != delta_dense_first
            or getattr(existing, "delta_every", 4) != delta_every
            or getattr(existing, "_tier", "balanced") != tier
            or getattr(existing, "_ai_config_fingerprint", "") != config_fingerprint
        )
        if settings_changed and not existing.is_running:
            del _pipelines[project_id]

    if project_id not in _pipelines:
        pipeline = TranslationLoop(
            project_root=root,
            ai_config=ai_config,
            target_lang=tgt,
            enable_delta=enable_delta,
            content_type=content_type,
            rule_id=rule_id,
            project_id=project_id,
            max_parallel=max_parallel,
            prev_context_lines=prev_lines,
            source_lang=src,
            retry_backoff_seconds=retry_backoff_seconds,
            content_type_prompting_enabled=content_type_prompting_enabled,
            quality_guard_level=quality_guard_level,
            delta_dense_first=delta_dense_first,
            delta_every=delta_every,
        )
        pipeline._rule_id = rule_id  # remember for rebuild-on-change
        pipeline._tier = tier  # remember for rebuild-on-change
        pipeline._ai_config_fingerprint = config_fingerprint
        _pipelines[project_id] = pipeline
    return _pipelines[project_id]

# ─── Pipelined draft translate + trailing polish (24-PLAN) ────────────────

HUMANIZE_LAG = 3  # polish trails this many chunks behind the draft loop


async def _pipelined_translate_and_humanize(
    project: dict,
    file_id: str,
    chunks: list[dict],
    content_type: str,
    target_lang: str,
    rule_id: str,
    chapter_indices: list[int],
    pipeline: "TranslationLoop",
    prog: callable,
    resume_session_id: str = "",
) -> tuple[dict, "Humanizer"]:
    """Run draft translation and polish concurrently. Polish trails the draft
    by HUMANIZE_LAG chunks so it always has a finished draft to read, while
    the draft loop keeps moving — wall-clock ~= max(draft, polish), not the sum.

    Returns (translate_chunks result, the Humanizer instance so the caller
    can close() it after the consistency pass also uses it).
    """
    from humanizer import Humanizer
    root = Path(project["root_path"])
    ai_config = _load_ai_config(root)
    humanizer = Humanizer(root, ai_config, target_lang=target_lang,
                          content_type=content_type, rule_id=rule_id or "", selective=True)

    ready_queue: asyncio.Queue = asyncio.Queue()
    lag_buffer: list[str] = []
    humanize_done = 0

    def on_chunk_progress(completed, total, status, chunk_id=None):
        prog(completed, total, "translating", f"Chunk {completed}/{total}")
        # "cached" = already translated in a prior run (resume). Those chunks
        # still need polish unless they were already polished — the consumer
        # checks humanized.json and skips what's already there.
        if status in ("translated", "cached") and chunk_id:
            lag_buffer.append(chunk_id)
            if len(lag_buffer) > HUMANIZE_LAG:
                ready_queue.put_nowait(lag_buffer.pop(0))

    pipeline.on_progress = on_chunk_progress

    async def humanize_consumer():
        nonlocal humanize_done
        sm = pipeline.session_manager
        while True:
            chunk_id = await ready_queue.get()
            if chunk_id is None:
                break
            session_id = pipeline._session_id
            if not session_id:
                continue
            # Skip chunks already polished in a prior pipelined run — never
            # re-polish (or clobber a consistency-fixed version) on resume.
            if chunk_id in sm.get_humanized_chunks(session_id):
                continue
            items = sm.get_translated_chunks(session_id).get(chunk_id)
            if not items:
                continue
            if any(item.get("node_kind") for item in items):
                continue  # document wording is not literary prose
            source_items = [it.get("text", "") for it in items]
            draft_items = [it.get("translation", "") for it in items]
            revised = await humanizer.humanize_items(source_items, draft_items, chunk_id)
            if revised:
                new_items = [{**it, "translation": rv} for it, rv in zip(items, revised)]
                sm.save_chunk_humanized(session_id, chunk_id, new_items)
            humanize_done += 1
            prog(humanize_done, len(chunks), "polishing", f"Polished {humanize_done}")

    consumer_task = asyncio.create_task(humanize_consumer())

    try:
        result = await pipeline.translate_chunks(
            chunks=chunks, file_id=file_id, content_type=content_type,
            session_id=resume_session_id or None,
            chapter_indices=chapter_indices or None,
        )
    finally:
        # Drain whatever never crossed the lag threshold (last <=HUMANIZE_LAG chunks),
        # including the case where translate_chunks raised or was paused.
        for cid in lag_buffer:
            ready_queue.put_nowait(cid)
        lag_buffer.clear()
        await ready_queue.put(None)
        await consumer_task

    return result, humanizer


def _merge_humanized_into_output(root: Path, file_id: str, sm, session_id: str) -> int:
    """Overlay humanized chunks onto the already-saved draft output file.
    Returns count of chunks merged. No-op (returns 0) if no session_id or
    nothing was humanized."""
    if not session_id:
        return 0
    humanized = sm.get_humanized_chunks(session_id)
    if not humanized:
        return 0
    out_path = root / "translated" / f"{file_id}_translated.json"
    if not out_path.exists():
        return 0
    import json as _json
    assembled = _json.loads(out_path.read_text(encoding="utf-8"))
    count = 0
    for chunk in assembled:
        cid = chunk.get("id")
        if cid in humanized:
            chunk["items"] = humanized[cid]
            chunk["humanized"] = True
            count += 1
    out_path.write_text(_json.dumps(assembled, ensure_ascii=False, indent=2), encoding="utf-8")
    return count


async def _apply_consistency_fix_pipelined(
    pipeline: "TranslationLoop",
    humanizer,
    root: Path,
    file_id: str,
    session_id: str,
    dirty_chunk_ids: list[str],
    chunks: list[dict],
    chapter_indices: list[int] | None = None,
) -> int:
    """Re-translate + re-polish ONLY the chunks consistency flagged, and patch
    them directly into the saved output file. Never calls
    pipeline.translate_chunks() again — that reassembles the WHOLE file from
    session drafts and would silently discard every other chunk's polish."""
    if not dirty_chunk_ids:
        return 0
    sm = pipeline.session_manager
    session = sm.get_session(session_id)
    chunk_ids = session.get("chunk_ids", []) if session else []

    # session["chunk_ids"] is positional over the chapter-filtered subset the
    # session was created from (see TranslationLoop.translate_chunks), not
    # over the full `chunks` list — rebuild the same filtered subset here so
    # indices line up, or a chapter-scoped translate would patch the wrong chunk.
    if chapter_indices:
        wanted = set(chapter_indices)
        working_chunks = [c for c in chunks if pipeline._chunk_chapter(c) in wanted]
    else:
        working_chunks = chunks

    out_path = root / "translated" / f"{file_id}_translated.json"
    import json as _json
    if not out_path.exists():
        return 0
    assembled = _json.loads(out_path.read_text(encoding="utf-8"))
    by_id = {c.get("id"): c for c in assembled}

    fixed = 0
    for cid in dirty_chunk_ids:
        if cid not in chunk_ids:
            continue
        idx = chunk_ids.index(cid)
        if idx >= len(working_chunks):
            continue
        chunk = working_chunks[idx]
        res = await pipeline._translate_single_chunk(chunk, idx)
        sm.save_chunk_translation(session_id, cid, res["items"])

        final_items = res["items"]
        revised = None
        if humanizer is not None:
            source_items = [it.get("text", "") for it in res["items"]]
            draft_items = [it.get("translation", "") for it in res["items"]]
            revised = await humanizer.humanize_items(source_items, draft_items, cid)
            if revised:
                final_items = [{**it, "translation": rv} for it, rv in zip(res["items"], revised)]
                sm.save_chunk_humanized(session_id, cid, final_items)

        if cid in by_id:
            by_id[cid]["items"] = final_items
            by_id[cid]["humanized"] = bool(revised)
            fixed += 1

    out_path.write_text(_json.dumps(assembled, ensure_ascii=False, indent=2), encoding="utf-8")
    sm.clear_dirty_chunks(session_id, dirty_chunk_ids)
    return fixed


@track_usage
@track_processing
async def _translate_one_file(
    project: dict,
    file_id: str,
    chunks: list[dict],
    content_type: str,
    target_lang: str,
    enable_delta: bool,
    enable_humanize: bool,
    rule_id: str,
    chapter_indices: list[int],
    pipeline: "TranslationLoop",
    update_progress: None = None,
    resume_session_id: str = "",
    pipeline_polish: bool = True,   # when enable_humanize=True, run polish concurrently
) -> dict:
    """Run the full per-file translation pipeline (phases 0-4).

    This is the shared core used by both single-file and multi-file endpoints.
    Accepts an optional update_progress(completed, total, phase, step) callback.
    """
    root = Path(project["root_path"])
    chap = chapter_indices or []

    def prog(completed: int, total: int, phase: str, step: str):
        if update_progress:
            update_progress(completed, total, phase, step)

    from usage.meter import UsageMeter

    # Phase 0: auto-bootstrap if knowledge is empty. Best-effort only: a slow
    # Director must not block the actual translation indefinitely.
    if _knowledge_is_empty(root):
        try:
            from director.bootstrap import BootstrapAnalyzer
            UsageMeter.set_context(project_id=project.get("id", ""), role="director")
            bootstrap = BootstrapAnalyzer(
                root,
                pipeline.ai_config,
                target_lang=target_lang,
                source_lang=project.get("source_lang", ""),
            )
            opening = _opening_text(chunks)
            if opening:
                def bootstrap_progress(step: str) -> None:
                    prog(0, len(chunks), "bootstrap", step)

                try:
                    await asyncio.wait_for(
                        bootstrap.run(opening, on_progress=bootstrap_progress),
                        timeout=AUTO_BOOTSTRAP_TIMEOUT_SECONDS,
                    )
                finally:
                    await bootstrap.close()
        except asyncio.TimeoutError:
            logger.warning(
                "Auto-bootstrap timed out after %ss; continuing with translation",
                AUTO_BOOTSTRAP_TIMEOUT_SECONDS,
            )
        except Exception as be:
            logger.warning(f"Auto-bootstrap skipped: {be}")

    UsageMeter.set_context(project_id=project.get("id", ""), role="translator")
    use_pipelined = enable_humanize and pipeline_polish
    humanizer_instance = None

    # Phase 1: translate chunks (pipelined: draft + trailing polish concurrently)
    if use_pipelined:
        prog(0, len(chunks), "translating", "Translating + polishing…")
        result, humanizer_instance = await _pipelined_translate_and_humanize(
            project, file_id, chunks, content_type, target_lang, rule_id,
            chap, pipeline, prog, resume_session_id,
        )
    else:
        prog(0, len(chunks), "translating", "Translating…")
        result = await pipeline.translate_chunks(
            chunks=chunks, file_id=file_id, content_type=content_type,
            session_id=resume_session_id or None,
            chapter_indices=chap or None,
        )

    # If paused, return early — callers are responsible for resetting _was_paused
    if pipeline.was_paused:
        result["completed_chunks"] = result.get("completed_chunks", 0)
        if humanizer_instance:
            await humanizer_instance.close()
        return result

    if use_pipelined:
        prog(result.get("completed_chunks", 0), len(chunks), "merging", "Merging polish…")
        merged_count = _merge_humanized_into_output(root, file_id, pipeline.session_manager, result.get("session_id"))
        result["humanized_chunks"] = merged_count

    # Consistency pass — runs LAST when pipelined (was Phase 3, before humanize)
    prog(result.get("completed_chunks", 0), len(chunks), "consistency", "Checking consistency…")
    try:
        from consistency.consistency_pass import ConsistencyPass
        ai_config = _load_ai_config(root)
        session_id = result.get("session_id")
        cp = ConsistencyPass(root, ai_config)
        issues = await cp.run(session_id, []) if session_id else []
        fixable = [i for i in issues if i.issue_type == "term"]
        if fixable:
            fix_summary = cp.apply_fixes(session_id, fixable)
            # Purge the pipeline's OWN cache (memory + disk) too — cp.cache is a
            # separate instance whose in-memory state never saw this session's
            # draft writes, so a same-session re-translate below would otherwise
            # serve the stale draft translation and silently re-break the term.
            for term in fix_summary.get("invalidated_terms", []):
                try:
                    pipeline.cache.invalidate_for_term(term)
                except Exception:
                    pass
            # Always patch ONLY the flagged dirty chunks in-place instead of re-running
            # pipeline.translate_chunks() (which previously created a brand-new session
            # on non-resumed runs and re-translated the ENTIRE book from scratch — 2x cost!).
            dirty_chunks = fix_summary.get("dirty_chunks") or []
            if dirty_chunks:
                fixed_n = await _apply_consistency_fix_pipelined(
                    pipeline,
                    humanizer_instance if use_pipelined else None,
                    root,
                    file_id,
                    session_id,
                    dirty_chunks,
                    chunks,
                    chapter_indices=chap,
                )
                result["consistency_fixed"] = fixed_n
        result["consistency_issues"] = len(issues)
    except Exception as ce:
        logger.warning(f"Consistency pass skipped: {ce}")

    # Phase 4: humanize — SKIP when already pipelined, otherwise unchanged (existing code)
    if enable_humanize and not use_pipelined:
        prog(result.get("completed_chunks", 0), len(chunks), "humanize", "Polishing…")
        try:
            from humanizer import Humanizer
            ai_config = _load_ai_config(root)
            humanizer = Humanizer(root, ai_config, target_lang=target_lang,
                                  content_type=content_type, rule_id=rule_id or "", selective=True)
            try:
                hr = await humanizer.humanize_file(file_id)
                if hr.get("ok"):
                    result["humanized_chunks"] = hr.get("chunks", 0)
                    result["humanized_items"] = hr.get("items", 0)
            finally:
                await humanizer.close()
        except Exception as he:
            logger.warning(f"Humanize pass skipped: {he}")

    if humanizer_instance:
        await humanizer_instance.close()

    # Sync knowledge → memory
    try:
        _sync_knowledge_to_memory(root)
    except Exception as se:
        logger.warning(f"Memory sync skipped: {se}")

    result["completed_chunks"] = result.get("completed_chunks", len(chunks))
    return result


@track_usage
@track_processing
async def _fast_translate_file(
    project: dict,
    file_id: str,
    chunks: list[dict],
    target_lang: str,
    update_progress: callable,
) -> dict:
    """Translate chunks with bare AI — no Director, no memory, no humanizer.

    Returns the same shape as _translate_one_file for API compatibility.
    """
    from api.router import _fast_translate_dispatch, _detect_lang
    UsageMeter.set_context(role="translator")
    root = Path(project["root_path"])

    file_dir = root / "translated"
    file_dir.mkdir(parents=True, exist_ok=True)
    source_lang = project.get("source_lang", "auto")
    project_id = project.get("id", "")

    translated_items: list[dict] = []
    total = len(chunks)
    completed = 0

    for ci, chunk in enumerate(chunks):
        items = chunk.get("items", [])
        chunk_results = []
        for item in items:
            text = item.get("text", "")
            if item.get("protected") or not is_translatable(text):
                chunk_results.append({**item, "translation": text, "model": "passthrough", "status": "passthrough"})
                continue

            # Language detection per chunk for auto mode
            chunk_source_lang = source_lang
            if chunk_source_lang == "auto":
                chunk_source_lang = _detect_lang(text)

            if "⟪R" in text:
                from translator.translator_ai import TranslatorAI
                translator = TranslatorAI(ai_config=_load_ai_config(root))
                try:
                    result = await translator.translate(text, target_lang=target_lang, node_kind=item.get("node_kind", ""), source_lang=chunk_source_lang)
                    translation = result["translation"]
                finally:
                    await translator.close()
            else:
                translation, _, _ = await _fast_translate_dispatch(
                    text, chunk_source_lang, target_lang, project_id=project_id
                )
            if error := translation_error(text, translation, item.get("node_kind", "")):
                raise ValueError(error)
            chunk_results.append({**item, "index": item.get("index", 0), "text": text, "translation": translation, "status": "ok"} if "source_ref" in item else {"index": item.get("index", 0), "text": translation, "status": "ok"})

        translated_items.append({
            **chunk,
            "index": chunk.get("index", ci),
            "items": chunk_results,
            "translated": True,
        })
        completed += 1
        update_progress(completed, total, "translating", f"Chunk {completed}/{total}")

    # Save result file
    out_path = file_dir / f"{file_id}_translated.json"
    result_data = {
        "file_id": file_id,
        "chunks": translated_items,
        "completed_chunks": total,
        "total_chunks": total,
    }
    import json as _json
    out_path.write_text(_json.dumps(result_data, ensure_ascii=False, indent=2), encoding="utf-8")

    return result_data


@track_usage
@track_processing
async def _instant_translate_file(
    project: dict,
    file_id: str,
    chunks: list[dict],
    target_lang: str,
    update_progress: callable,
) -> dict:
    """Translate chunks with pure MT only — no AI, no Director, no memory.

    Mirrors _fast_translate_file output shape. If no MT backend is
    available for a line, the whole task fails with a clear error before
    any partial save.
    """
    from api.router import _instant_translate_dispatch, _detect_lang
    root = Path(project["root_path"])

    file_dir = root / "translated"
    file_dir.mkdir(parents=True, exist_ok=True)
    source_lang = project.get("source_lang", "auto")

    translated_items: list[dict] = []
    total = len(chunks)
    completed = 0

    for ci, chunk in enumerate(chunks):
        items = chunk.get("items", [])
        chunk_results = []
        for item in items:
            text = item.get("text", "")
            if item.get("protected") or not is_translatable(text):
                chunk_results.append({**item, "translation": text, "model": "passthrough", "status": "passthrough"})
                continue

            # Language detection per chunk for auto mode
            chunk_source_lang = source_lang
            if chunk_source_lang == "auto":
                chunk_source_lang = _detect_lang(text)

            if "⟪R" in text:
                translated_parts = []
                backend = "passthrough"
                for index, part in enumerate(run_parts(text)):
                    if is_translatable(part):
                        translated_part, backend = await _instant_translate_dispatch(part, chunk_source_lang, target_lang)
                        if not translated_part or translation_error(part, translated_part):
                            raise ValueError("Unsafe machine translation for document run")
                    else:
                        translated_part = part
                    translated_parts.append(f"⟪R{index}⟫{translated_part}⟪/R{index}⟫")
                translation = "".join(translated_parts)
            else:
                translation, backend = await _instant_translate_dispatch(
                    text, chunk_source_lang, target_lang
                )
            if translation and (error := translation_error(text, translation, item.get("node_kind", ""))):
                raise ValueError(error)
            if not translation:
                raise HTTPException(
                    status_code=503,
                    detail=(
                        "Instant Translate has no MT backend available for this "
                        "language pair. Try Fast Translate for an AI draft."
                    ),
                )
            chunk_results.append({
                **item,
                "index": item.get("index", 0),
                "text": text if "source_ref" in item else translation,
                "translation": translation,
                "status": "ok",
                "backend": backend,
            })

        translated_items.append({
            **chunk,
            "index": chunk.get("index", ci),
            "items": chunk_results,
            "translated": True,
        })
        completed += 1
        update_progress(completed, total, "translating", f"Chunk {completed}/{total}")

    # Save result file
    out_path = file_dir / f"{file_id}_translated.json"
    result_data = {
        "file_id": file_id,
        "chunks": translated_items,
        "completed_chunks": total,
        "total_chunks": total,
    }
    import json as _json
    out_path.write_text(_json.dumps(result_data, ensure_ascii=False, indent=2), encoding="utf-8")

    return result_data

@router.get("/projects/{project_id}/translation-actions/{file_id}")
async def translation_actions(project_id: str, file_id: str):
    from orchestration.project_manager import get_project_manager
    from orchestration.import_service import get_import_service
    from translation.file_actions import preflight
    from orchestration.translation_revision import safe_id
    project = await (await get_project_manager()).get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    try:
        safe_id(file_id)
        source = get_import_service().load_chunks(project["root_path"], file_id)
        return preflight(Path(project["root_path"]), file_id, source)
    except (ValueError, OSError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/projects/{project_id}/translation-actions/{file_id}/preview")
async def preview_review_selection(project_id: str, file_id: str, data: TranslationStartRequest):
    from orchestration.project_manager import get_project_manager
    from orchestration.import_service import get_import_service
    from orchestration.translation_revision import safe_id, output_path
    from translation.docx_findings import select_paragraphs
    from knowledge.knowledge_compiler import KnowledgeCompiler
    project = await (await get_project_manager()).get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    try:
        safe_id(file_id)
        root = Path(project["root_path"])
        source = get_import_service().load_chunks(root, file_id)
        target = data.target_lang or project.get("target_lang", "vi")
        if data.review_scope == 'style':
            from translation.style_review import preview
            return preview(root, file_id, source, json.loads(output_path(root, file_id).read_text(encoding='utf-8')),
                           target, data.chapter_indices, data.knowledge_snapshot,
                           data.prior_review_run_id if data.retry_failed_review else None)
        if data.review_scope == 'retrospective':
            from translation.retrospective import preview
            return preview(root, file_id, source, json.loads(output_path(root, file_id).read_text(encoding='utf-8')),
                           target, data.chapter_indices, data.evidence_ids, data.knowledge_snapshot)
        compiler = KnowledgeCompiler(root, target_lang=target)
        custom_rule = ""
        if data.rule_id:
            from memory.rules import RuleManager
            manager = RuleManager(root, target_lang=target)
            rule = manager.get(data.rule_id)
            if rule:
                custom_rule = manager.compile(rule)
        _, eligible, findings, reasons, skipped = select_paragraphs(root, file_id, source,
            json.loads(output_path(root, file_id).read_text(encoding="utf-8")), compiler, target,
            data.review_scope, data.chapter_indices, custom_rule, data.prior_review_run_id)
        from collections import Counter
        return {"selected": len(reasons), "ai_paragraphs": len(eligible), "deterministic_proposals": len(findings),
                "skipped_complex": skipped, "reasons": dict(Counter(reason for values in reasons.values() for reason in values))}
    except (ValueError, OSError, KeyError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/projects/{project_id}/docx-preview/{file_id}")
async def docx_paragraph_preview(project_id: str, file_id: str):
    from orchestration.project_manager import get_project_manager
    from orchestration.translation_revision import safe_id, output_path
    from orchestration.import_service import get_import_service
    from translation.docx_review import paragraph_views
    from translation.improvement import normalize
    project = await (await get_project_manager()).get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    try:
        safe_id(file_id)
        root = Path(project["root_path"])
        source = get_import_service().load_chunks(root, file_id)
        manifest = source.get("source_document", {})
        if manifest.get("format") != "docx":
            raise ValueError("Paragraph preview requires a DOCX source")
        path = output_path(root, file_id)
        draft = normalize(json.loads(path.read_text(encoding="utf-8"))) if path.exists() else []
        return {"paragraphs": paragraph_views(root / "source" / manifest["filename"], manifest, draft)}
    except (ValueError, OSError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/projects/{project_id}/translation-findings/{file_id}/{run_id}")
async def translation_findings(project_id: str, file_id: str, run_id: str):
    from orchestration.project_manager import get_project_manager
    from translation.docx_findings import load_report
    project = await (await get_project_manager()).get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    try:
        return load_report(Path(project["root_path"]), file_id, run_id)
    except (ValueError, OSError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/projects/{project_id}/translation-findings/{file_id}/{run_id}/apply")
async def apply_translation_findings(project_id: str, file_id: str, run_id: str, data: dict):
    from orchestration.project_manager import get_project_manager
    from translation.docx_findings import apply_report
    project = await (await get_project_manager()).get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    _assert_project_idle(project_id)
    selected = data.get("selected_ids")
    if not isinstance(selected, list) or any(not isinstance(value, str) for value in selected):
        raise HTTPException(status_code=400, detail="Selected finding IDs are required")
    try:
        result = apply_report(Path(project["root_path"]), file_id, run_id, selected)
        _pipelines.pop(project_id, None)
        return result
    except (ValueError, OSError) as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/projects/{project_id}/translation-revisions/{file_id}")
async def translation_revisions(project_id: str, file_id: str):
    from orchestration.project_manager import get_project_manager
    from orchestration.translation_revision import revisions
    project = await (await get_project_manager()).get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    try:
        return {"revisions": revisions(Path(project["root_path"]), file_id)}
    except (ValueError, OSError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/projects/{project_id}/translation-revisions/{file_id}/{revision_id}/restore")
async def restore_translation_revision(project_id: str, file_id: str, revision_id: str, data: dict):
    from orchestration.project_manager import get_project_manager
    from orchestration.translation_revision import restore
    project = await (await get_project_manager()).get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    _assert_project_idle(project_id)
    if not isinstance(data.get("output_hash"), str):
        raise HTTPException(status_code=400, detail="Expected translation hash is required")
    try:
        restore(Path(project["root_path"]), file_id, revision_id, data["output_hash"])
        # Restored output becomes authoritative; stale file checkpoints must not resume over it.
        from orchestration.session_manager import SessionManager
        sm = SessionManager(Path(project["root_path"]))
        for session in sm.list_sessions():
            if session.get("file_id") == file_id and session.get("status") in {"paused", "in_progress"}:
                sm.abandon_session(session["id"])
        _pipelines.pop(project_id, None)
        return {"restored": True}
    except (ValueError, OSError) as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post("/projects/{project_id}/translate/start")
async def start_translation(project_id: str, data: TranslationStartRequest):
    """Start translating chunks (non-blocking). Supports chapter filter."""
    from orchestration.project_manager import get_project_manager
    from orchestration.import_service import get_import_service

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    importer = get_import_service()
    try:
        chunks_data = importer.load_chunks(project["root_path"], data.file_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Chunks not found")

    chunks = chunks_data.get("chunks", [])
    if not chunks:
        raise HTTPException(status_code=400, detail="No chunks to translate")

    if data.mode not in {"ai", "fast", "instant"}:
        raise HTTPException(status_code=400, detail="mode must be ai, fast, or instant")

    _assert_project_idle(project_id)
    from orchestration.translation_revision import output_path, safe_id
    from translation.file_actions import preflight, run_action
    try:
        safe_id(data.file_id)
        info = preflight(Path(project["root_path"]), data.file_id, chunks_data)
    except (ValueError, OSError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    if data.review_scope == 'style':
        if data.action != 'improve' or data.memory_policy != 'keep' or data.mode != 'ai' or not data.knowledge_snapshot:
            raise HTTPException(status_code=400, detail='Selective style requires Improve, retained memory and a scope preview')
        from translation.style_review import select
        try:
            select(Path(project['root_path']), data.file_id, chunks_data,
                   json.loads(output_path(Path(project['root_path']), data.file_id).read_text(encoding='utf-8')),
                   data.target_lang or project.get('target_lang') or 'vi', data.chapter_indices, data.knowledge_snapshot,
                   data.prior_review_run_id if data.retry_failed_review else None)
        except (ValueError, OSError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
    if data.review_scope == 'retrospective':
        if data.action != 'improve' or data.memory_policy != 'keep' or data.mode != 'ai':
            raise HTTPException(status_code=400, detail='Retrospective review requires Improve, AI mode and retained memory')
        if not data.evidence_ids or not data.knowledge_snapshot:
            raise HTTPException(status_code=400, detail='Preview and confirm evidence first')
        from translation.retrospective import select
        try:
            select(Path(project['root_path']), data.file_id, chunks_data,
                   json.loads(output_path(Path(project['root_path']), data.file_id).read_text(encoding='utf-8')),
                   data.target_lang or project.get('target_lang') or 'vi', data.chapter_indices,
                   data.evidence_ids, data.knowledge_snapshot)
        except (ValueError, OSError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
    if data.action == "translate" and info["has_translation"]:
        raise HTTPException(status_code=409, detail="This file has a translation. Choose Improve or Re-translate.")
    if data.memory_policy == "fresh" and data.action != "retranslate":
        raise HTTPException(status_code=400, detail="Fresh memory requires retranslation")
    if data.action != "translate":
        if data.expected_output_hash != info["output_hash"]:
            raise HTTPException(status_code=409, detail="Translation changed; refresh before confirming")
        if data.action == "improve" and (not info["has_translation"] or data.mode != "ai" or not info["can_improve"]):
            raise HTTPException(status_code=400, detail=info.get("reason") or "Improvement requires an existing translation and AI mode")
        from translation.translation_loop import TranslationLoop
        if data.chapter_indices and not any(TranslationLoop._chunk_chapter(chunk) in data.chapter_indices for chunk in chunks):
            raise HTTPException(status_code=400, detail="No matching chapters")
        task_id = _create_task_id()
        root = Path(project["root_path"])
        import uuid
        config = _load_ai_config(root)
        _apply_tier_to_ai_config(config, data.tier)
        if data.review_scope == 'style' and data.prior_review_run_id and not data.retry_failed_review:
            from translation.style_review import resume_report
            from memory.rules import RuleManager
            rule = RuleManager(root, target_lang=data.target_lang or project.get('target_lang') or 'vi')
            active_rule = rule.get(data.rule_id) if data.rule_id else None
            try:
                report = resume_report(root, data.file_id, data.prior_review_run_id, config,
                                       data.target_lang or project.get('target_lang') or 'vi', rule.compile(active_rule) if active_rule else '')
                if report.get('chapter_indices', []) != data.chapter_indices:
                    raise ValueError('Resume must use the original chapter scope')
            except (ValueError, OSError) as error:
                raise HTTPException(status_code=409, detail=str(error)) from error
            workspace = root / 'sessions' / data.prior_review_run_id / 'workspace'
        else:
            workspace = root / 'sessions' / ('action_' + uuid.uuid4().hex) / 'workspace'
        workspace.mkdir(parents=True, exist_ok=True)
        _file_actions[project_id] = task_id
        _task_status[task_id] = {"project_id": project_id, "status": "running", "phase": data.action, "step": "Preparing", "progress": 0, "total": len(chunks)}
        def progress(done, total, phase, step):
            _task_status[task_id].update(progress=done, total=total, phase=phase, step=step)
        async def run_file_action():
            try:
                result = await run_action(project, data, chunks_data, config, progress, workspace)
                _task_status[task_id].update(status=result.get("status", "completed"), phase="done", result=result)
                _pipelines.pop(project_id, None)
            except BaseException as error:
                _task_status[task_id].update(status='failed', error=str(error) or 'Review paused; resume from Improve', staged_run=workspace.parent.name)
            finally:
                _file_actions.pop(project_id, None)
                _action_tasks.pop(project_id, None)
        _action_tasks[project_id] = asyncio.create_task(run_file_action())
        return {"task_id": task_id, "status": "started", "total_chunks": len(chunks)}

    content_type = chunks_data.get("content_type", "novel")

    if data.mode == "ai":
        pipeline = _get_or_create_pipeline(
            project, target_lang=data.target_lang, enable_delta=data.enable_delta,
            content_type=content_type, rule_id=(data.rule_id or ""),
            tier=getattr(data, "tier", "balanced"),
        )
        if pipeline.is_running:
            raise HTTPException(status_code=409, detail="Translation already in progress")
    else:
        pipeline = None

    task_id = _create_task_id()
    chap = data.chapter_indices or []
    total = len(chunks)
    step_label = f"Translating to {data.target_lang or project.get('target_lang', 'vi')}"
    if chap:
        step_label += f" (chapters {','.join(str(c) for c in chap)})"
    _task_status[task_id] = {"project_id": project_id, "status": "running", "progress": 0, "total": total, "phase": "translating", "step": step_label, "last_status": "", "chapter_indices": chap, "session_id": ""}

    def on_progress(completed_count: int, total: int, status: str, chunk_id: str | None = None):
        progress = max(0, min(total, completed_count))
        _task_status[task_id]["progress"] = progress
        _task_status[task_id]["completed_chunks"] = progress
        _task_status[task_id]["last_status"] = status
        _task_status[task_id]["total"] = total
        _task_status[task_id]["step"] = f"Translating chunk {progress}/{total}"

    if pipeline:
        pipeline.on_progress = on_progress

    root = Path(project["root_path"])
    target_lang = data.target_lang or project.get("target_lang", "") or "vi"

    # Progress callback that maps _translate_one_file phases to _task_status
    def update_multi_progress(completed: int, total: int, phase: str, step: str):
        _task_status[task_id]["phase"] = phase
        _task_status[task_id]["step"] = step
        _task_status[task_id]["progress"] = completed

    async def run_translation():
        try:
            if data.mode == "fast":
                result = await _fast_translate_file(
                    project=project,
                    file_id=data.file_id,
                    chunks=chunks,
                    target_lang=target_lang,
                    update_progress=update_multi_progress,
                )
            elif data.mode == "instant":
                result = await _instant_translate_file(
                    project=project,
                    file_id=data.file_id,
                    chunks=chunks,
                    target_lang=target_lang,
                    update_progress=update_multi_progress,
                )
            else:
                result = await _translate_one_file(
                    project=project,
                    file_id=data.file_id,
                    chunks=chunks,
                    content_type=content_type,
                    target_lang=target_lang,
                    enable_delta=data.enable_delta,
                    enable_humanize=data.enable_humanize,
                    rule_id=data.rule_id or "",
                    chapter_indices=chap,
                    pipeline=pipeline,
                    update_progress=update_multi_progress,
                    pipeline_polish=getattr(data, "pipeline_polish", True),
                )

            if data.mode in {"fast", "instant"}:
                _task_status[task_id]["status"] = "completed"
                _task_status[task_id]["phase"] = "done"
                _task_status[task_id]["progress"] = result.get("completed_chunks", len(chunks))
                _task_status[task_id]["result"] = result
            else:
                if pipeline.was_paused:
                    _task_status[task_id]["status"] = "paused"
                    _task_status[task_id]["phase"] = "paused"
                    _task_status[task_id]["result"] = result
                    _task_status[task_id]["progress"] = result.get("completed_chunks", 0)
                    pipeline._was_paused = False
                else:
                    _task_status[task_id]["status"] = "failed" if result.get("failed_chunks", 0) else "completed"
                    _task_status[task_id]["phase"] = "done"
                    if result.get("failed_chunks", 0):
                        _task_status[task_id]["error"] = f"{result['failed_chunks']} chunk(s) failed translation or validation; source text was retained"
                    _task_status[task_id]["progress"] = result.get("completed_chunks", len(chunks))
                    _task_status[task_id]["result"] = result
                    _task_status[task_id]["session_id"] = result.get("session_id", "")
        except Exception as e:
            _task_status[task_id]["status"] = "failed"
            _task_status[task_id]["error"] = str(e)

    asyncio.create_task(run_translation())
    return {"task_id": task_id, "status": "started", "total_chunks": len(chunks)}



# ─── Multi-file Translation Queue ──────────────────────────

@router.post("/projects/{project_id}/translate/start-multi")
async def start_multi_translation(project_id: str, data: MultiFileTranslationStartRequest):
    """Start translating multiple files sequentially."""
    from orchestration.project_manager import get_project_manager
    from orchestration.import_service import get_import_service

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    if not data.file_ids:
        raise HTTPException(status_code=400, detail="No files selected")

    # Multi-file queue only supports the full AI pipeline for now.
    if data.mode != "ai":
        raise HTTPException(status_code=400, detail="multi-file mode must be ai")

    _assert_project_idle(project_id)
    # Check nothing else is running for this project
    if _pipelines.get(project_id) and _pipelines[project_id].is_running:
        raise HTTPException(status_code=409, detail="A translation is already running for this project")

    importer = get_import_service()
    root = Path(project["root_path"])

    # Pre-validate all file_ids exist and have chunks
    file_chunks_map: dict[str, dict] = {}
    for fid in data.file_ids:
        from orchestration.translation_revision import safe_id
        from translation.file_actions import current_output, has_translation
        try:
            safe_id(fid)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        try:
            chunks_data = importer.load_chunks(root, fid)
        except FileNotFoundError:
            raise HTTPException(status_code=400, detail=f"Chunks not found for file: {fid}")
        if has_translation(current_output(root, fid, chunks_data)):
            raise HTTPException(status_code=409, detail="An existing file needs an explicit Improve or Re-translate choice. Open that file first.")
        chunks = chunks_data.get("chunks", [])
        if not chunks:
            raise HTTPException(status_code=400, detail=f"No chunks to translate for file: {fid}")
        file_chunks_map[fid] = chunks_data

    # Check no file is mid-translation
    from orchestration.session_manager import SessionManager
    sm = SessionManager(root)
    all_sessions = sm.list_sessions()
    for fid in data.file_ids:
        for s in all_sessions:
            if s.get("file_id") == fid and s.get("status") in ("in_progress", "paused"):
                raise HTTPException(
                    status_code=409,
                    detail=f"File {fid} already has an in-progress session ({s.get('id', '')})"
                )

    task_id = _create_task_id()
    target_lang = data.target_lang or project.get("target_lang", "") or "vi"
    chap = data.chapter_indices or []

    _task_status[task_id] = {
        "status": "running",
        "progress": 0, "total": 0, "phase": "multi:preparing",
        "step": "Preparing multi-file queue…",
        "last_status": "", "session_id": "",
        # Persisted for resume-multi to recreate the queue without re-reading
        # MultiFileTranslationStartRequest (which is not stored on disk).
        "target_lang": target_lang,
        "enable_delta": data.enable_delta,
        "enable_humanize": data.enable_humanize,
        "rule_id": data.rule_id or "",
        "tier": getattr(data, "tier", "balanced"),
        "chapter_indices": chap,
        "project_id": project_id,
        "file_ids": list(data.file_ids),  # stored so resume-multi can find unstarted files
        "multi": {
            "files_total": len(data.file_ids),
            "current_file_index": 0,
            "current_file_id": data.file_ids[0] if data.file_ids else "",
            "file_results": [],
        },
    }

    async def run_multi_queue():
        results: list[dict] = []
        for idx, fid in enumerate(data.file_ids):
            # Check for pause
            if _task_status.get(task_id, {}).get("status") == "paused":
                _task_status[task_id].setdefault("multi", {})["current_file_index"] = idx
                break

            chunks_data = file_chunks_map[fid]
            chunks = chunks_data.get("chunks", [])
            content_type = chunks_data.get("content_type", "novel")

            # Update status
            _task_status[task_id]["multi"]["current_file_index"] = idx
            _task_status[task_id]["multi"]["current_file_id"] = fid
            _task_status[task_id]["phase"] = "translating"
            _task_status[task_id]["step"] = f"File {idx+1}/{len(data.file_ids)}: {fid}"
            await _ws_broadcast({
                "type": "multi:file_start",
                "project_id": project_id,
                "task_id": task_id,
                "file_id": fid,
                "file_index": idx,
                "files_total": len(data.file_ids),
            })

            pipeline = _get_or_create_pipeline(
                project, target_lang=target_lang, enable_delta=data.enable_delta,
                content_type=content_type, rule_id=(data.rule_id or ""),
                tier=getattr(data, "tier", "balanced"),
            )

            # Short-lived on_progress for inner chunk progress
            def make_file_progress(file_idx: int, file_id: str, total_files: int):
                def on_progress(completed: int, total: int, status: str, chunk_id: str | None = None):
                    _task_status[task_id]["progress"] = completed
                    _task_status[task_id]["total"] = total
                    _task_status[task_id]["step"] = f"File {file_idx+1}/{total_files}: {file_id} ({completed}/{total})"
                return on_progress

            pipeline.on_progress = make_file_progress(idx, fid, len(data.file_ids))

            # Phase progress callback for multi
            def make_phase_progress(file_idx: int, file_id: str, total_files: int):
                def update_progress(completed: int, total: int, phase: str, step: str):
                    _task_status[task_id]["phase"] = phase
                    _task_status[task_id]["step"] = f"File {file_idx+1}/{total_files}: {file_id} — {step}"
                    _task_status[task_id]["progress"] = completed
                return update_progress

            file_result: dict = {"file_id": fid, "status": "ok", "chunks": len(chunks), "error": None}
            try:
                result = await _translate_one_file(
                    project=project,
                    file_id=fid,
                    chunks=chunks,
                    content_type=content_type,
                    target_lang=target_lang,
                    enable_delta=data.enable_delta,
                    enable_humanize=data.enable_humanize,
                    rule_id=data.rule_id or "",
                    chapter_indices=chap,
                    pipeline=pipeline,
                    update_progress=make_phase_progress(idx, fid, len(data.file_ids)),
                    pipeline_polish=False,  # multi-file stays on the sequential path (24-PLAN §5)
                )

                if result.get("failed_chunks", 0):
                    file_result["status"] = "failed"
                    file_result["error"] = f"{result['failed_chunks']} chunk(s) failed validation"
                if pipeline.was_paused:
                    file_result["status"] = "paused"
                    pipeline._was_paused = False
                    _task_status[task_id]["status"] = "paused"
                    _task_status[task_id]["multi"]["file_results"] = results
                    # Don't break — let the outer loop check the status on next iteration
                    results.append(file_result)
                    # Pause: stop the queue
                    _task_status[task_id]["status"] = "paused"
                    _task_status[task_id]["multi"]["file_results"] = results
                    return

                file_result["chunks"] = result.get("completed_chunks", len(chunks))
            except Exception as e:
                file_result["status"] = "failed"
                file_result["error"] = str(e)
                logger.warning(f"Multi-file: {fid} failed: {e}")
                # Continue to next file

            results.append(file_result)
            _task_status[task_id]["multi"]["file_results"] = results
            await _ws_broadcast({
                "type": "multi:file_done",
                "project_id": project_id,
                "task_id": task_id,
                "file_id": fid,
                "status": file_result["status"],
                "file_index": idx,
                "files_total": len(data.file_ids),
            })

        # All files processed (or paused mid-way)
        if _task_status.get(task_id, {}).get("status") != "paused":
            had_failure = any(r.get("status") == "failed" for r in results)
            _task_status[task_id]["status"] = "completed" if not had_failure else "completed_with_errors"
            _task_status[task_id]["phase"] = "done"
            _task_status[task_id]["step"] = f"Processed {len(results)}/{len(data.file_ids)} files"
            _task_status[task_id]["multi"]["file_results"] = results

    asyncio.create_task(run_multi_queue())
    return {
        "task_id": task_id,
        "files_total": len(data.file_ids),
        "file_ids": data.file_ids,
    }


@router.post("/projects/{project_id}/translate/resume-multi")
async def resume_multi_translation(project_id: str, data: MultiFileResumeRequest):
    """Resume a paused multi-file queue from the first non-completed file.

    Re-spawns the queue loop (start_multi creates the initial asyncio task;
    resume recreates it for the remaining files) so progress continues to
    flow via _task_status and the status endpoint.
    """
    from orchestration.project_manager import get_project_manager
    from orchestration.import_service import get_import_service

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    task_status = _task_status.get(data.task_id)
    if not task_status:
        raise HTTPException(status_code=404, detail="Task not found")

    if task_status.get("status") != "paused":
        raise HTTPException(status_code=400, detail="Task is not paused")

    root = Path(project["root_path"])
    multi = task_status.get("multi", {})
    file_results = multi.get("file_results", [])
    # Use the original ordered list stored at task creation time so that files
    # which hadn't started yet when the queue paused are not silently lost.
    file_id_order: list[str] = task_status.get("file_ids", [r["file_id"] for r in file_results])

    # Determine which files are already done and which remain
    done_ids = {r["file_id"] for r in file_results if r.get("status") == "ok"}
    remaining = [fid for fid in file_id_order if fid not in done_ids]

    if not remaining:
        task_status["status"] = "completed"
        task_status["phase"] = "done"
        return {"task_id": data.task_id, "status": "already_completed"}

    _assert_project_idle(project_id)
    # Pre-load chunks for remaining files (same as start_multi)
    importer = get_import_service()
    file_chunks_map: dict[str, dict] = {}
    for fid in remaining:
        try:
            chunks_data = importer.load_chunks(root, fid)
        except FileNotFoundError:
            raise HTTPException(status_code=400, detail=f"Chunks not found for file: {fid}")
        chunks = chunks_data.get("chunks", [])
        if not chunks:
            raise HTTPException(status_code=400, detail=f"No chunks to translate for file: {fid}")
        file_chunks_map[fid] = chunks_data

    # Restart the queue at the first remaining file, but offset current_file_index
    # so the UI shows X/Y correctly (idx is absolute position in the original queue).
    start_idx = len(file_results)
    target_lang = (
        task_status.get("target_lang")
        or project.get("target_lang", "")
        or "vi"
    )
    enable_delta = task_status.get("enable_delta", True)
    enable_humanize = task_status.get("enable_humanize", True)
    rule_id = task_status.get("rule_id", "")
    chap = task_status.get("chapter_indices", []) or []
    full_order = [r["file_id"] for r in file_results] + remaining

    task_status["status"] = "running"
    task_status["phase"] = "translating"
    task_status["step"] = f"Resuming at file {start_idx + 1}/{len(full_order)}"

    async def run_multi_queue_resume():
        results: list[dict] = list(file_results)  # carry over completed entries
        for offset, fid in enumerate(remaining):
            idx = start_idx + offset
            if _task_status.get(data.task_id, {}).get("status") == "paused":
                task_status.setdefault("multi", {})["current_file_index"] = idx
                break

            chunks_data = file_chunks_map[fid]
            chunks = chunks_data.get("chunks", [])
            content_type = chunks_data.get("content_type", "novel")

            task_status["multi"]["current_file_index"] = idx
            task_status["multi"]["current_file_id"] = fid
            task_status["phase"] = "translating"
            task_status["step"] = f"File {idx+1}/{len(full_order)}: {fid}"

            pipeline = _get_or_create_pipeline(
                project, target_lang=target_lang, enable_delta=enable_delta,
                content_type=content_type, rule_id=rule_id,
                tier=task_status.get("tier", "balanced"),
            )

            def make_file_progress(file_idx: int, file_id: str, total_files: int):
                def on_progress(completed: int, total: int, status: str, chunk_id: str | None = None):
                    task_status["progress"] = completed
                    task_status["total"] = total
                    task_status["step"] = f"File {file_idx+1}/{total_files}: {file_id} ({completed}/{total})"
                return on_progress
            pipeline.on_progress = make_file_progress(idx, fid, len(full_order))

            def make_phase_progress(file_idx: int, file_id: str, total_files: int):
                def update_progress(completed: int, total: int, phase: str, step: str):
                    task_status["phase"] = phase
                    task_status["step"] = f"File {file_idx+1}/{total_files}: {file_id} — {step}"
                    task_status["progress"] = completed
                return update_progress

            file_result: dict = {"file_id": fid, "status": "ok", "chunks": len(chunks), "error": None}
            try:
                result = await _translate_one_file(
                    project=project, file_id=fid, chunks=chunks,
                    content_type=content_type, target_lang=target_lang,
                    enable_delta=enable_delta, enable_humanize=enable_humanize,
                    rule_id=rule_id, chapter_indices=chap, pipeline=pipeline,
                    update_progress=make_phase_progress(idx, fid, len(full_order)),
                    pipeline_polish=False,  # multi-file stays on the sequential path (24-PLAN §5)
                )
                if result.get("failed_chunks", 0):
                    file_result["status"] = "failed"
                    file_result["error"] = f"{result['failed_chunks']} chunk(s) failed validation"
                if pipeline.was_paused:
                    file_result["status"] = "paused"
                    pipeline._was_paused = False
                    results.append(file_result)
                    task_status["status"] = "paused"
                    task_status["multi"]["file_results"] = results
                    return
                file_result["chunks"] = result.get("completed_chunks", len(chunks))
            except Exception as e:
                file_result["status"] = "failed"
                file_result["error"] = str(e)
                logger.warning(f"Multi-file resume: {fid} failed: {e}")

            results.append(file_result)
            task_status["multi"]["file_results"] = results

        if task_status.get("status") != "paused":
            had_failure = any(r.get("status") == "failed" for r in results)
            task_status["status"] = "completed" if not had_failure else "completed_with_errors"
            task_status["phase"] = "done"
            task_status["step"] = f"Processed {len(results)}/{len(full_order)} files"
            task_status["multi"]["file_results"] = results

    asyncio.create_task(run_multi_queue_resume())
    return {"task_id": data.task_id, "status": "resumed", "remaining": len(remaining)}


@router.post("/projects/{project_id}/translate/discard-multi")
async def discard_multi_translation(project_id: str, data: MultiFileDiscardRequest):
    """Discard a multi-file queue, abandoning all non-ok sessions."""
    from orchestration.project_manager import get_project_manager
    from orchestration.session_manager import SessionManager

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    task_status = _task_status.get(data.task_id)
    if not task_status:
        raise HTTPException(status_code=404, detail="Task not found")

    task_status["status"] = "discarded"
    task_status["phase"] = "discarded"
    task_status["step"] = "Discarded by user"

    root = Path(project["root_path"])
    _pipelines.pop(project_id, None)

    multi = task_status.get("multi", {})
    file_results = multi.get("file_results", [])
    abandoned = 0

    sm = SessionManager(root)
    for fr in file_results:
        if fr.get("status") not in ("ok", "failed"):
            for s in sm.list_sessions():
                if s.get("file_id") == fr.get("file_id") and s.get("status") in ("in_progress", "paused"):
                    sm.abandon_session(s.get("id", ""))
                    abandoned += 1

    return {"abandoned": abandoned}

@router.post("/projects/{project_id}/translate/pause")
async def pause_translation(project_id: str):
    """Pause the current translation."""
    from orchestration.project_manager import get_project_manager

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    action_task = _action_tasks.get(project_id)
    if action_task:
        action_task.cancel()
        try:
            await action_task
        except asyncio.CancelledError:
            pass
        return {"paused": False, "cancelled": True, "session_id": ""}
    pipeline = _pipelines.get(project_id)
    session_id = pipeline._session_id if pipeline else ""
    if pipeline and pipeline.is_running:
        pipeline.pause()
        return {"paused": True, "session_id": session_id or ""}
    return {"paused": False, "message": "No translation in progress", "session_id": ""}


@router.post("/projects/{project_id}/translate/resume")
async def resume_translation(project_id: str, data: TranslationStartRequest):
    """Resume translation from last checkpoint."""
    from orchestration.project_manager import get_project_manager
    from orchestration.import_service import get_import_service

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    importer = get_import_service()
    try:
        chunks_data = importer.load_chunks(project["root_path"], data.file_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Chunks not found")

    chunks = chunks_data.get("chunks", [])
    if not chunks:
        raise HTTPException(status_code=400, detail="No chunks to translate")

    _assert_project_idle(project_id)
    if data.action != "translate":
        raise HTTPException(status_code=400, detail="Staged actions retain their original output; start a new confirmed action to retry")
    # Find existing session for this file to resume from
    from orchestration.session_manager import SessionManager
    sm = SessionManager(Path(project["root_path"]))
    sessions = sm.list_sessions()
    file_sessions = [s for s in sessions if s.get("file_id") == data.file_id and s.get("status") in ("in_progress", "paused")]

    pipeline = _get_or_create_pipeline(
        project, target_lang=data.target_lang, enable_delta=data.enable_delta,
        content_type=chunks_data.get("content_type", "novel"), rule_id=(data.rule_id or ""),
        tier=getattr(data, "tier", "balanced"),
    )

    session_id = file_sessions[0]["id"] if file_sessions else ""

    task_id = _create_task_id()
    chap = data.chapter_indices or []
    _task_status[task_id] = {"project_id": project_id, "status": "running", "progress": 0, "total": len(chunks), "phase": "translating", "step": f"Resuming translation...", "last_status": "", "chapter_indices": chap}

    def on_progress(completed_count: int, total: int, status: str, chunk_id: str | None = None):
        progress = max(0, min(total, completed_count))
        _task_status[task_id]["progress"] = progress
        _task_status[task_id]["completed_chunks"] = progress
        _task_status[task_id]["last_status"] = status
        _task_status[task_id]["total"] = total
        _task_status[task_id]["step"] = f"Translating chunk {progress}/{total}"

    pipeline.on_progress = on_progress

    async def run_resume():
        try:
            _task_status[task_id]["phase"] = "translating"
            result = await pipeline.translate_chunks(
                chunks=chunks,
                file_id=data.file_id,
                content_type=chunks_data.get("content_type", "novel"),
                session_id=session_id,
                chapter_indices=chap or None,
            )
            _task_status[task_id]["session_id"] = result.get("session_id", "")

            if pipeline.was_paused:
                _task_status[task_id]["status"] = "paused"
                _task_status[task_id]["phase"] = "paused"
                _task_status[task_id]["result"] = result
                _task_status[task_id]["progress"] = result.get("completed_chunks", 0)
                pipeline._was_paused = False
                return

            _task_status[task_id]["status"] = "failed" if result.get("failed_chunks", 0) else "completed"
            if result.get("failed_chunks", 0):
                _task_status[task_id]["error"] = f"{result['failed_chunks']} chunk(s) failed validation"
            _task_status[task_id]["phase"] = "done"
            _task_status[task_id]["result"] = result
            _task_status[task_id]["progress"] = result.get("completed_chunks", len(chunks))
        except Exception as e:
            _task_status[task_id]["status"] = "failed"
            _task_status[task_id]["error"] = str(e)

    asyncio.create_task(run_resume())
    return {"task_id": task_id, "status": "resumed", "session_id": session_id}


@router.get("/projects/{project_id}/estimate")
async def estimate_cost(project_id: str, file_id: str = "", model: str = "", output_ratio: float = 1.3):
    """Estimate token count & cost before translating (NO AI calls). Returns [low, high] range."""
    from orchestration.project_manager import get_project_manager
    from orchestration.import_service import get_import_service
    from knowledge.knowledge_compiler import KnowledgeCompiler
    from usage.pricing import estimate_tokens, cost

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    root = Path(project["root_path"])
    target_lang = project.get("target_lang", "") or "vi"

    # Model: prefer query param, else config translator role
    ai_config = _load_ai_config(root)
    if not model:
        model = ai_config.get_role_config("translator").model or ""

    # Determine if provider is local/free (no API cost)
    from director.ai_provider import get_preset as _get_preset
    translator_config = ai_config.get_role_config("translator")
    preset = _get_preset(translator_config.provider)
    is_free = bool(preset and preset.get("type") in ("local", "builtin")) or bool(translator_config.gguf_path)

    # Gather file IDs to estimate
    if file_id:
        file_ids = [file_id]
    else:
        src = root / "source"
        file_ids = sorted({f.name.replace("_chunks.json", "") for f in src.glob("*_chunks.json")}) if src.exists() else []

    isvc = get_import_service()
    source_tokens = 0
    num_chunks = 0
    num_items = 0
    first_chunk_text = ""

    for fid in file_ids:
        try:
            data = isvc.load_chunks(str(root), fid)
        except FileNotFoundError:
            continue
        for ch in data.get("chunks", []):
            num_chunks += 1
            text = "\n".join(it.get("text", "") for it in ch.get("items", []))
            num_items += len(ch.get("items", []))
            source_tokens += estimate_tokens(text)
            if not first_chunk_text:
                first_chunk_text = text

    # Measure real context overhead for 1 chunk (representative)
    ctx_per_chunk = 0
    if first_chunk_text:
        try:
            compiler = KnowledgeCompiler(root, target_lang=target_lang, content_type=project.get("content_type", "novel"))
            ctx_str, _, _ = compiler.build_for_prompt(first_chunk_text, chunk_id="estimate", current_chapter=0)
            ctx_per_chunk = estimate_tokens(ctx_str) + 150  # +150 ~ system prompt
        except Exception:
            ctx_per_chunk = 300  # safe fallback

    output_tokens = int(source_tokens * max(0.5, output_ratio))

    # HIGH: no cache — every chunk pays full context at input rate
    input_high = source_tokens + ctx_per_chunk * num_chunks
    cost_high = cost(model, input_high, output_tokens)

    # LOW: cache repeated context — only first chunk full, rest at cache rate
    repeated = ctx_per_chunk * max(0, num_chunks - 1)
    input_low_full = source_tokens + ctx_per_chunk
    cost_low = cost(model, input_low_full, output_tokens, cache_tokens=repeated)

    # When model is empty/unknown, cost returns 0 — distinguish "free" vs "unknown"
    has_model = bool(model) and model not in ("", "(unknown)")

    return {
        "model": model or "(unknown)",
        "num_chunks": num_chunks,
        "num_items": num_items,
        "source_tokens": source_tokens,
        "context_tokens_per_chunk": ctx_per_chunk,
        "input_tokens": input_high,
        "output_tokens": output_tokens,
        "cost_low": round(min(cost_low, cost_high), 4),
        "cost_high": round(max(cost_low, cost_high), 4),
        "currency": "USD",
        "has_model": has_model,
        "is_free": is_free,
        "excludes": ["bootstrap", "delta", "humanizer"],
    }


@router.get("/projects/{project_id}/translate/status")
async def get_translation_status(project_id: str):
    """Get current translation status (running, paused, idle) + session info.

    Falls back to checking session files on disk when in-memory pipeline is gone.
    """
    from orchestration.project_manager import get_project_manager
    from orchestration.session_manager import SessionManager

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        return {"status": "idle", "running": False, "session_id": ""}

    action_id = _file_actions.get(project_id)
    if action_id and action_id in _task_status:
        status = _task_status[action_id]
        return {"status": "running", "running": True, "session_id": "", "task_id": action_id,
                "progress": status.get("progress", 0), "phase": status.get("phase", ""), "step": status.get("step", "")}
    # Build base response
    base: dict = {"status": "idle", "running": False, "session_id": ""}

    pipeline = _pipelines.get(project_id)
    if pipeline is not None:
        if pipeline.is_running:
            base = {"status": "running", "running": True, "session_id": pipeline._session_id or ""}
        else:
            sid = pipeline._session_id or ""
            if sid:
                sm = SessionManager(Path(project["root_path"]))
                sess = sm.get_session(sid)
                if sess and sess.get("status") == "paused":
                    base = {"status": "paused", "running": False, "session_id": sid, "file_id": sess.get("file_id", "")}
                else:
                    base = {"status": "idle", "running": False, "session_id": ""}
            else:
                base = {"status": "idle", "running": False, "session_id": ""}

    if base.get("status") == "idle":
        # Pipeline lost — check ONLY the latest session per file_id on disk.
        # Older abandoned paused/in_progress sessions must NEVER override a newer completed session!
        sm = SessionManager(Path(project["root_path"]))
        latest_by_file: dict[str, dict] = {}
        for s in sm.list_sessions():
            fid = s.get("file_id", "") or "_default"
            prev = latest_by_file.get(fid)
            if prev is None or (s.get("created_at", "") >= prev.get("created_at", "")):
                latest_by_file[fid] = s
        for s in sorted(latest_by_file.values(), key=lambda x: x.get("created_at", ""), reverse=True):
            total_c = int(s.get("total_chunks", 0) or 0)
            done_c = int(s.get("completed_chunks", 0) or 0)
            # Only treat as resumable if explicitly paused/in_progress AND genuinely unfinished
            if s.get("status") in ("in_progress", "paused") and (total_c == 0 or done_c < total_c):
                base = {
                    "status": "paused",
                    "running": False,
                    "session_id": s.get("id", ""),
                    "file_id": s.get("file_id", ""),
                    "progress": done_c,
                }
                break

    # Attach multi-file info if a multi task exists for THIS project only.
    # _task_status is a global dict; without filtering by project_id we would
    # leak project A's multi block into project B's status response.
    for task_id, status in _task_status.items():
        if status.get("project_id") != project_id:
            continue
        multi = status.get("multi")
        if multi and status.get("status") in ("running", "paused", "completed", "completed_with_errors"):
            base["multi"] = {
                "task_id": task_id,
                "files_total": multi.get("files_total", 0),
                "current_file_index": multi.get("current_file_index", 0),
                "current_file_id": multi.get("current_file_id", ""),
                "file_results": multi.get("file_results", []),
            }
            break

    return base



@router.post("/projects/{project_id}/translate/discard")
async def discard_translation(project_id: str, data: TranslationStartRequest):
    """Abandon any paused/in-progress session for a file (used by 'Start Over')."""
    from orchestration.project_manager import get_project_manager
    from orchestration.session_manager import SessionManager

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    _assert_project_idle(project_id)
    # Drop any in-memory pipeline so a fresh session is created next start.
    _pipelines.pop(project_id, None)

    sm = SessionManager(Path(project["root_path"]))
    abandoned = 0
    for s in sm.list_sessions():
        if s.get("file_id") == data.file_id and s.get("status") in ("in_progress", "paused"):
            sm.abandon_session(s.get("id", ""))
            abandoned += 1
    return {"abandoned": abandoned}


@router.get("/projects/{project_id}/translate/progress/{session_id}")
async def get_translate_progress(project_id: str, session_id: str):
    """Get translation progress for a session."""
    from orchestration.project_manager import get_project_manager
    from orchestration.session_manager import SessionManager

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    sm = SessionManager(Path(project["root_path"]))
    session = sm.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    progress = sm.get_progress(session_id)
    return progress


@router.post("/projects/{project_id}/consistency/run")
@track_usage
async def run_consistency(project_id: str, data: dict):
    """
    Run a consistency pass over a translation session (v0.2 Phase 3).

    Body: {"session_id": str, "apply": bool (optional)}
    Returns the list of issues found, and (if apply) what was invalidated.
    """
    from orchestration.project_manager import get_project_manager
    from orchestration.session_manager import SessionManager
    from consistency.consistency_pass import ConsistencyPass
    from director.ai_provider import AiConfig

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    session_id = data.get("session_id")
    if not session_id:
        raise HTTPException(status_code=400, detail="session_id required")

    root = Path(project["root_path"])
    config_path = root / "config.json"
    ai_config = AiConfig()
    if config_path.exists():
        try:
            cfg = json.loads(config_path.read_text(encoding="utf-8"))
            ai_config = AiConfig.from_dict(cfg.get("ai", {}))
        except Exception:
            pass

    sm = SessionManager(root)
    session = sm.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    # Default dirty set = all translated chunks
    dirty = list(sm.get_translated_chunks(session_id).keys())

    cp = ConsistencyPass(root, ai_config)
    issues = await cp.run(session_id, dirty)
    issue_dicts = [vars(i) for i in issues]

    result = {"issues": issue_dicts, "count": len(issue_dicts)}
    if data.get("apply"):
        result["applied"] = cp.apply_fixes(session_id, issues)
    return result


@router.post("/projects/{project_id}/humanize/run")
@track_usage
@track_processing
async def run_humanize(project_id: str, data: dict):
    """Run humanizing pass on a translated file (standalone, re-runnable).

    Body: {"file_id": "..."}
    """
    file_id = data.get("file_id", "")
    if not file_id:
        raise HTTPException(status_code=400, detail="file_id is required")

    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    root = Path(project["root_path"])
    target_lang = project.get("target_lang", "vi")
    ai_config = _load_ai_config(root)
    _assert_project_idle(project_id)

    from humanizer import Humanizer
    rule_id = data.get("rule_id", "")
    selective = bool(data.get("selective", True))
    humanizer = Humanizer(root, ai_config, target_lang=target_lang, rule_id=rule_id, selective=selective)
    UsageMeter.set_context(role="humanizer")
    _file_actions[project_id] = "humanize"
    try:
        result = await humanizer.humanize_file(file_id)
    finally:
        _file_actions.pop(project_id, None)
        await humanizer.close()

    return result


@router.get("/projects/{project_id}/translated/{file_id}")
async def get_translated_output(project_id: str, file_id: str):
    """Get translated output for a file, including in-progress checkpoints."""
    from orchestration.project_manager import get_project_manager
    from orchestration.import_service import get_import_service

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    from translation.file_actions import current_output
    from orchestration.translation_revision import safe_id
    try:
        safe_id(file_id)
        chunks_data = get_import_service().load_chunks(project["root_path"], file_id)
        return current_output(Path(project['root_path']), file_id, chunks_data)
    except FileNotFoundError:
        return []
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error



@router.patch("/projects/{project_id}/chunks/{file_id}")
async def update_chunk_items(project_id: str, file_id: str, updates: list[dict]):
    """Update individual chunk items — edit source text or translation.
    Each update: { chunk_index: int, item_index: int, text?: str, translation?: str }
    """
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    root = Path(project["root_path"])
    chunks_file = root / "source" / f"{file_id}_chunks.json"
    if not chunks_file.exists():
        raise HTTPException(status_code=404, detail="Chunks file not found")
    data = json.loads(chunks_file.read_text(encoding="utf-8"))
    chunks_list = data.get("chunks", [])
    applied = 0
    for upd in updates:
        ci = upd.get("chunk_index")
        ii = upd.get("item_index")
        if not isinstance(ci, int) or not isinstance(ii, int) or ii < 0:
            raise HTTPException(status_code=400, detail="Invalid chunk or item index")
        target = next((c for c in chunks_list if c.get("chunk_index") == ci), None)
        if target is None:
            raise HTTPException(status_code=404, detail="Chunk not found")
        items = target.get("items", [])
        if ii >= len(items):
            raise HTTPException(status_code=404, detail="Chunk item not found")
        item = items[ii]
        changed = False
        if "text" in upd and upd["text"] != item.get("text"):
            item["text"] = upd["text"]
            changed = True
        if "translation" in upd and upd["translation"] != item.get("translation"):
            item["translation"] = upd["translation"]
            changed = True
        if changed:
            applied += 1
    chunks_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    # Also sync translation changes into _translated.json so they survive refresh
    if any("translation" in upd for upd in updates):
        translated_path = root / "translated" / f"{file_id}_translated.json"
        if translated_path.exists():
            try:
                tdata = json.loads(translated_path.read_text(encoding="utf-8"))
                tmodified = False
                for upd in updates:
                    if "translation" not in upd:
                        continue
                    ci, ii = upd.get("chunk_index"), upd.get("item_index")
                    for tc in tdata:
                        if tc.get("chunk_index") == ci:
                            titems = tc.get("items", [])
                            if ii is not None and ii < len(titems):
                                titems[ii]["translation"] = upd["translation"]
                                tmodified = True
                if tmodified:
                    translated_path.write_text(json.dumps(tdata, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception as exc:
                logger.warning("Failed to sync translation edit to _translated.json", exc_info=True)
                raise HTTPException(status_code=500, detail="Could not save translated output") from exc

    return {"ok": True, "applied": applied}
# ─── Helpers ─────────────────────────────────────────────────

_task_status: dict[str, dict] = {}


def _create_task_id() -> str:
    import uuid
    return str(uuid.uuid4())[:8]


@router.get("/tasks/{task_id}")
async def get_task_status(task_id: str):
    """Get status of a background task."""
    if task_id not in _task_status:
        raise HTTPException(status_code=404, detail="Task not found")
    return _task_status[task_id]
# ─── Batch Translation Endpoints ─────────────────────────────
@router.post("/projects/{project_id}/translate/start-batch")
async def start_batch_translation(project_id: str, data: BatchTranslationRequest):
    """Start a batch translation job for a file (async, cheaper, ~1h)."""
    from orchestration.project_manager import get_project_manager
    from orchestration.import_service import get_import_service
    from translation.batch_translate import BatchTranslator
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    _assert_project_idle(project_id)
    from orchestration.translation_revision import safe_id
    safe_id(data.file_id)
    importer = get_import_service()
    try:
        chunks_data = importer.load_chunks(project["root_path"], data.file_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Chunks not found")
    from translation.file_actions import current_output, has_translation
    if has_translation(current_output(Path(project['root_path']), data.file_id, chunks_data)):
        raise HTTPException(status_code=409, detail="Existing translation requires an explicit file action; batch overwrite is disabled")
    chunks = chunks_data.get("chunks", [])
    if not chunks:
        raise HTTPException(status_code=400, detail="No chunks to translate")
    root = Path(project["root_path"])
    target_lang = data.target_lang or project.get("target_lang", "") or "vi"
    ai_config = _load_ai_config(root)
    bt = BatchTranslator(
        project_root=root,
        ai_config=ai_config,
        target_lang=target_lang,
        content_type=chunks_data.get("content_type", "novel"),
        rule_id=(data.rule_id or ""),
    )
    if not bt.supports_batch():
        raise HTTPException(status_code=400, detail="Current AI provider does not support batch API")
    try:
        job = await bt.submit(file_id=data.file_id, chunks=chunks)
    except Exception as e:
        logger.error(f"Batch submit failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    return {
        "batch_id": job.batch_id,
        "status": job.status,
        "total_items": job.total_items,
        "provider": job.provider,
    }
@router.get("/projects/{project_id}/translate/batch-status/{batch_id}")
async def get_batch_status(project_id: str, batch_id: str):
    """Poll batch status and write results if completed."""
    from orchestration.project_manager import get_project_manager
    from orchestration.import_service import get_import_service
    from translation.batch_translate import BatchTranslator
    from orchestration.session_manager import SessionManager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    root = Path(project["root_path"])
    ai_config = _load_ai_config(root)
    bt = BatchTranslator(project_root=root, ai_config=ai_config)
    job = bt.get_job(batch_id)
    if not job:
        raise HTTPException(status_code=404, detail="Batch job not found")
    # Poll if not terminal
    if job.status not in ("completed", "failed", "cancelled"):
        try:
            job = await bt.poll(batch_id)
        except Exception as e:
            logger.error(f"Batch poll failed: {e}")
            raise HTTPException(status_code=500, detail=str(e))
    # If completed, assemble translated output and save session (once)
    if job.status == "completed" and not job.result.get("assembled"):
        importer = get_import_service()
        try:
            chunks_data = importer.load_chunks(root, job.file_id)
        except Exception as e:
            logger.warning(f"Batch assemble: could not load chunks: {e}")
            chunks_data = {}
        chunks = chunks_data.get("chunks", [])
        if chunks:
            translated = bt.assemble_translated_chunks(job.file_id, chunks)
            # Save to session (reuse session manager logic)
            sm = SessionManager(root)
            sessions = sm.list_sessions()
            file_sessions = [s for s in sessions if s.get("file_id") == job.file_id]
            if file_sessions:
                session_id = file_sessions[0]["id"]
            else:
                session = sm.create_session(
                    file_id=job.file_id,
                    total_chunks=len(chunks),
                    content_type=chunks_data.get("content_type", "novel"),
                    chunk_data=chunks,
                )
                session_id = session["id"]
            for chunk in translated:
                chunk_id = chunk.get("id", "")
                sm.save_chunk_translation(session_id, chunk_id, chunk.get("items", []))
            job.result["assembled"] = True
            job.result["session_id"] = session_id
            # Persist assembled flag so we don't re-assemble on every poll
            jobs = bt._load_jobs()
            jobs[batch_id] = job
            bt._save_jobs(jobs)
    return {
        "batch_id": job.batch_id,
        "status": job.status,
        "total_items": job.total_items,
        "completed_items": job.completed_items,
        "failed_items": job.failed_items,
        "provider": job.provider,
        "created_at": job.created_at,
        "updated_at": job.updated_at,
        "error": job.error,
        "result": job.result,
    }
@router.get("/projects/{project_id}/translate/batch-jobs")
async def list_batch_jobs(project_id: str):
    """List all batch translation jobs for a project."""
    from orchestration.project_manager import get_project_manager
    from translation.batch_translate import BatchTranslator
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    root = Path(project["root_path"])
    bt = BatchTranslator(project_root=root, ai_config=_load_ai_config(root))
    jobs = bt.list_jobs()
    return {
        "jobs": [
            {
                "batch_id": j.batch_id,
                "status": j.status,
                "total_items": j.total_items,
                "completed_items": j.completed_items,
                "failed_items": j.failed_items,
                "provider": j.provider,
                "file_id": j.file_id,
                "created_at": j.created_at,
                "updated_at": j.updated_at,
                "error": j.error,
            }
            for j in jobs
        ]
    }
@router.get("/projects/{project_id}/translate/batch-support")
async def batch_support(project_id: str):
    """Check if the current project's provider supports batch API."""
    from orchestration.project_manager import get_project_manager
    from translation.batch_translate import BatchTranslator
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    root = Path(project["root_path"])
    ai_config = _load_ai_config(root)
    bt = BatchTranslator(project_root=root, ai_config=ai_config)
    rc = ai_config.get_role_config("translator")
    return {
        "supported": bt.supports_batch(),
        "provider": rc.provider,
        "model": rc.model,
    }


# ── Quality Tier API ───────────────────────────────────────────────────────

@router.get("/projects/{project_id}/translate/tier")
async def get_translation_tier(project_id: str):
    """Get the current quality tier for a project and provider info for UI warnings."""
    from orchestration.project_manager import get_project_manager
    from director.ai_provider import AiConfig
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    root = Path(project["root_path"])
    tx_cfg = _load_translation_config(root)
    tier = tx_cfg.get("tier", "balanced")

    # Check if translator is local — Quality tier with local is very slow
    ai_config = _load_ai_config(root)
    try:
        is_local = ai_config.get_role_config("translator").is_local
    except Exception:
        is_local = False

    return {
        "tier": tier,
        "is_local_provider": is_local,
        "presets": {
            "fast": _TIER_PRESETS["fast"],
            "balanced": _TIER_PRESETS["balanced"],
            "quality": _TIER_PRESETS["quality"],
        },
    }


@router.post("/projects/{project_id}/translate/tier")
async def set_translation_tier(project_id: str, tier: str = "balanced"):
    """Set the quality tier for a project by writing it to config.json.

    This is a convenience endpoint — the tier is also passed directly in the
    TranslationStartRequest and takes effect at translation start time.
    """
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if tier not in _TIER_PRESETS:
        raise HTTPException(status_code=400, detail=f"Invalid tier: {tier}. Must be fast, balanced, or quality.")
    root = Path(project["root_path"])
    config_path = root / "config.json"
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    data.setdefault("translation", {})["tier"] = tier
    config_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    # Invalidate cached pipeline so next translation picks up the new tier
    _pipelines.pop(project_id, None)
    return {"tier": tier, "config": data.get("translation", {})}
