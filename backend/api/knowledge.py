"""
Knowledge endpoints - dictionary/wiki/style management.

Replaces the old memory/ endpoints with v0.2 knowledge/ structure.
"""

import json
import logging
from pathlib import Path
from fastapi import APIRouter, HTTPException

from api.models import MemoryFileUpdate

logger = logging.getLogger("novelflow.api.knowledge")
router = APIRouter(prefix="", tags=["knowledge"])


def _check_edit_version(current: dict | None, updates: dict) -> None:
    if current is None:
        raise HTTPException(status_code=404, detail="Memory entry not found")
    if "expected_updated_at" in updates and updates["expected_updated_at"] != current.get("updated_at"):
        raise HTTPException(status_code=409, detail="This entry changed since it was loaded. Copy your draft and reload before saving.")


@router.get("/projects/{project_id}/dictionary/presets/orado")
async def preview_orado_preset(project_id: str, target_lang: str = "vi"):
    from orchestration.project_manager import get_project_manager
    from memory import DictionaryManager
    from translation.domain_presets import ORADO_TERMS, ORADO_RULE
    project = await (await get_project_manager()).get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    if target_lang != "vi":
        raise HTTPException(status_code=400, detail="This optional preset is Vietnamese only")
    manager = DictionaryManager(Path(project["root_path"]), target_lang=target_lang)
    from translation.docx_findings import memory_hash
    from memory.rules import RuleManager
    rule = next((rule for rule in RuleManager(Path(project['root_path']), target_lang=target_lang).list_all()
                 if rule.get('name') == 'ORADO Domino / Tournament' and rule.get('target_lang') == target_lang), None)
    return {"snapshot_hash": memory_hash(Path(project["root_path"])), "target_lang": target_lang, "terms": [{"source": source, "target": target, "existing": manager.find_term(source)} for source, target in ORADO_TERMS], "context_rule": rule['custom_instructions'] if rule else ORADO_RULE}


@router.post("/projects/{project_id}/dictionary/presets/orado")
async def apply_orado_preset(project_id: str, data: dict):
    from orchestration.project_manager import get_project_manager
    project = await (await get_project_manager()).get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    if data.get("target_lang") != "vi" or data.get("confirmed") is not True:
        raise HTTPException(status_code=400, detail="Explicit confirmation for the Vietnamese preset is required")
    from api.translation import _assert_project_idle
    _assert_project_idle(project_id)
    root = Path(project["root_path"])
    from translation.domain_presets import apply_preset
    try:
        return apply_preset(root, data)
    except RuntimeError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error



# ─── v0.1 Compatibility ─────────────────────────────────────

@router.get("/projects/{project_id}/memory")
async def list_memory_files(project_id: str):
    """
    List all memory files for a project (v0.1 compatibility).
    Returns both legacy memory/ files and new knowledge/ files.
    """
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    files = await pm.get_memory_files(project_id)
    return {"files": files}


@router.get("/projects/{project_id}/memory/{memory_type}")
async def read_memory_file(project_id: str, memory_type: str):
    """
    Read a specific memory file (v0.1 compatibility).
    Falls back to knowledge/ if memory/ doesn't exist.
    """
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    content = await pm.read_memory_file(project_id, memory_type)
    if content is None:
        raise HTTPException(status_code=404, detail="Memory file not found")
    return {"memory_type": memory_type, "content": content}


@router.put("/projects/{project_id}/memory/{memory_type}")
async def update_memory_file(project_id: str, memory_type: str, data: MemoryFileUpdate):
    """
    Update a memory file (v0.1 compatibility).
    Writes to both memory/ (legacy) and knowledge/ (new).
    """
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    if data.expected_content is not None:
        current = await pm.read_memory_file(project_id, memory_type)
        if current != data.expected_content:
            raise HTTPException(status_code=409, detail="Memory changed since editing began; copy your draft and reload before saving")
    ok = await pm.update_memory_file(project_id, memory_type, data.content)
    if not ok:
        raise HTTPException(status_code=404, detail="Memory file not found")
    return {"updated": True}


@router.get("/projects/{project_id}/knowledge/summaries")
async def list_story_summaries(project_id: str):
    """Return the structured summaries used by the knowledge compiler."""
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    root = Path(project["root_path"]) / "knowledge" / "summary"
    result = {}
    for level in ("chapter", "scene", "volume"):
        items = []
        for path in sorted((root / level).glob("*.json")):
            try:
                items.append(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError) as exc:
                logger.warning("Cannot read summary %s: %s", path, exc)
                raise HTTPException(status_code=500, detail=f"Cannot read summary: {path.name}")
        result[level] = items
    return result


@router.put("/projects/{project_id}/knowledge/summaries/{level}")
async def save_story_summary(project_id: str, level: str, data: dict):
    from memory import SummaryManager, VersionTracker
    from orchestration.project_manager import get_project_manager
    if level not in ("chapter", "scene", "volume"):
        raise HTTPException(status_code=400, detail="Invalid summary level")
    summary_id = data.get("id")
    text = data.get("summary_text")
    if not isinstance(summary_id, str) or not summary_id.strip() or len(summary_id) > 500 or not isinstance(text, str):
        raise HTTPException(status_code=400, detail="A valid id and summary text are required")
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    root = Path(project["root_path"])
    manager = SummaryManager(root)
    manager._load_level(level, force=True)
    existing = next((item for item in manager._cache[level] if item.get(f"{level}_id") == summary_id), None)
    if "expected_text" in data:
        expected = data["expected_text"]
        current = existing.get("summary_text", "") if existing is not None else None
        if current != expected:
            raise HTTPException(status_code=409, detail="Summary changed since editing began; copy your draft and reload before saving")
    if existing is None:
        existing = {f"{level}_id": summary_id}
        manager._cache[level].append(existing)
    from datetime import datetime, timezone
    existing["summary_text"] = text
    existing["updated_at"] = datetime.now(timezone.utc).isoformat()
    manager._save_level(level)
    VersionTracker(root).increment("summary")
    return {"summary": existing}


# ─── v0.2 Knowledge ─────────────────────────────────────────

@router.get("/projects/{project_id}/knowledge")
async def list_knowledge(project_id: str):
    """
    List all knowledge files for a project.
    Returns structure: dictionary, wiki, summary, style.
    """
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    project_root = Path(project["root_path"])
    knowledge_dir = project_root / "knowledge"

    result = {
        "dictionary": _list_dir(knowledge_dir / "dictionary"),
        "wiki": {
            "character": _list_dir(knowledge_dir / "wiki" / "character"),
            "location": _list_dir(knowledge_dir / "wiki" / "location"),
            "faction": _list_dir(knowledge_dir / "wiki" / "faction"),
        },
        "summary": {
            "scene": _list_dir(knowledge_dir / "summary" / "scene"),
            "chapter": _list_dir(knowledge_dir / "summary" / "chapter"),
            "volume": _list_dir(knowledge_dir / "summary" / "volume"),
        },
        "style": _list_dir(knowledge_dir / "style"),
    }

    return {"knowledge": result}


@router.get("/projects/{project_id}/knowledge/dictionary")
async def get_dictionary(project_id: str):
    """Get all dictionary entries."""
    from memory import DictionaryManager, VersionTracker
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    dm = DictionaryManager(Path(project["root_path"]), target_lang=project.get("target_lang", "vi"))
    vt = VersionTracker(Path(project["root_path"]))

    return {
        "entries": dm.get_all(),
        "version": vt.get("dictionary"),
    }


@router.get("/projects/{project_id}/knowledge/dictionary/term/{term}")
async def lookup_term(project_id: str, term: str):
    """Look up a specific term in dictionary."""
    from memory import DictionaryManager
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    dm = DictionaryManager(Path(project["root_path"]), target_lang=project.get("target_lang", "vi"))
    entry = dm.find_term(term)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"Term '{term}' not found")
    return {"entry": entry}


@router.post("/projects/{project_id}/knowledge/dictionary")
async def add_dictionary_entry(project_id: str, entry: dict):
    """Add a new dictionary entry."""
    from memory import DictionaryManager, VersionTracker
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    dm = DictionaryManager(Path(project["root_path"]), target_lang=project.get("target_lang", "vi"))
    new_entry = dm.add_entry(
        source=entry.get("source"),
        target=entry.get("target"),
        category=entry.get("category", "general"),
        context=entry.get("context"),
        locked=entry.get("locked", False),
    )
    vt = VersionTracker(Path(project["root_path"]))
    vt.increment("dictionary")
    return {"entry": new_entry}


@router.put("/projects/{project_id}/knowledge/dictionary/{entry_id}")
async def update_dictionary_entry(project_id: str, entry_id: str, updates: dict):
    """Update a dictionary entry."""
    from memory import DictionaryManager, VersionTracker
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    dm = DictionaryManager(Path(project["root_path"]), target_lang=project.get("target_lang", "vi"))
    _check_edit_version(dm.get_all().get(entry_id), updates)
    updated = dm.update_entry(
        entry_id=entry_id,
        source=updates.get("source"),
        target=updates.get("target"),
        category=updates.get("category"),
        context=updates.get("context"),
        locked=updates.get("locked"),
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Dictionary entry not found")
    vt = VersionTracker(Path(project["root_path"]))
    vt.increment("dictionary")
    return {"entry": updated}


@router.delete("/projects/{project_id}/knowledge/dictionary/{entry_id}")
async def delete_dictionary_entry(project_id: str, entry_id: str):
    """Delete a dictionary entry."""
    from memory import DictionaryManager, VersionTracker
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    dm = DictionaryManager(Path(project["root_path"]), target_lang=project.get("target_lang", "vi"))
    deleted = dm.delete_entry(entry_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Dictionary entry not found")
    vt = VersionTracker(Path(project["root_path"]))
    vt.increment("dictionary")
    return {"deleted": entry_id}


@router.put("/projects/{project_id}/knowledge/dictionary/{entry_id}/lock")
async def lock_dictionary_entry(project_id: str, entry_id: str, data: dict):
    """Lock/unlock a dictionary entry."""
    from memory import DictionaryManager, VersionTracker
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    dm = DictionaryManager(Path(project["root_path"]), target_lang=project.get("target_lang", "vi"))
    _check_edit_version(dm.get_all().get(entry_id), data)
    updated = dm.lock_entry(entry_id, data.get("locked", True))
    if updated is None:
        raise HTTPException(status_code=404, detail="Dictionary entry not found")
    vt = VersionTracker(Path(project["root_path"]))
    vt.increment("dictionary")
    return {"entry": updated}


@router.get("/projects/{project_id}/knowledge/wiki")
async def get_wiki(project_id: str, category: str = "character"):
    """Get wiki entries by category."""
    from memory import WikiManager
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    if category not in ["character", "location", "faction"]:
        raise HTTPException(status_code=400, detail="Invalid category")

    wm = WikiManager(Path(project["root_path"]))
    entries = wm.get_all(category)  # dict id->entry
    return {"category": category, "entries": list(entries.values())}


@router.put("/projects/{project_id}/knowledge/wiki/{category}/{entry_id}")
async def update_wiki_entry(project_id: str, category: str, entry_id: str, updates: dict):
    """Update a wiki entry (voice_profile, self_term, address_default, etc.)."""
    from memory import WikiManager, VersionTracker
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    if category not in ["character", "location", "faction"]:
        raise HTTPException(status_code=400, detail="Invalid category")

    wm = WikiManager(Path(project["root_path"]))
    _check_edit_version(wm.get(category, entry_id), updates)
    entry = wm.update_entry(
        category=category,
        entity_id=entry_id,
        name=updates.get("name"),
        name_variants=updates.get("name_variants"),
        gender=updates.get("gender"),
        role=updates.get("role"),
        description=updates.get("description"),
        relationships=updates.get("relationships"),
        speech_pattern=updates.get("speech_pattern"),
        voice_profile=updates.get("voice_profile"),
        self_term=updates.get("self_term"),
        address_default=updates.get("address_default"),
        source_chunk=updates.get("source_chunk"),
    )
    if entry is None:
        raise HTTPException(status_code=404, detail="Wiki entry not found")

    # Bump version so cache invalidates
    vt = VersionTracker(Path(project["root_path"]))
    vt.increment("wiki")

    return {"entry": entry}


@router.post("/projects/{project_id}/knowledge/wiki/{category}")
async def add_wiki_entry(project_id: str, category: str, entry: dict):
    """Add a new wiki entry (character/location/faction)."""
    from memory import WikiManager, VersionTracker
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    if category not in ["character", "location", "faction"]:
        raise HTTPException(status_code=400, detail="Invalid category")

    wm = WikiManager(Path(project["root_path"]))
    new_entry = wm.add_entry(
        category=category,
        name=entry.get("name"),
        name_variants=entry.get("name_variants"),
        gender=entry.get("gender"),
        role=entry.get("role"),
        description=entry.get("description"),
        speech_pattern=entry.get("speech_pattern"),
        voice_profile=entry.get("voice_profile"),
        self_term=entry.get("self_term"),
        address_default=entry.get("address_default"),
    )
    vt = VersionTracker(Path(project["root_path"]))
    vt.increment("wiki")
    return {"entry": new_entry}


@router.delete("/projects/{project_id}/knowledge/wiki/{category}/{entry_id}")
async def delete_wiki_entry(project_id: str, category: str, entry_id: str):
    """Delete a wiki entry."""
    from memory import WikiManager, VersionTracker
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    if category not in ["character", "location", "faction"]:
        raise HTTPException(status_code=400, detail="Invalid category")

    wm = WikiManager(Path(project["root_path"]))
    deleted = wm.delete_entry(category, entry_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Wiki entry not found")
    vt = VersionTracker(Path(project["root_path"]))
    vt.increment("wiki")
    return {"deleted": entry_id}


@router.post("/projects/{project_id}/knowledge/wiki/{category}/{entry_id}/relationship")
async def add_wiki_relationship(project_id: str, category: str, entry_id: str, data: dict):
    """Add a relationship to a wiki entry."""
    from memory import WikiManager, VersionTracker
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    if category not in ["character", "location", "faction"]:
        raise HTTPException(status_code=400, detail="Invalid category")

    wm = WikiManager(Path(project["root_path"]))
    _check_edit_version(wm.get(category, entry_id), data)
    entry = wm.add_relationship(
        category=category,
        entity_id=entry_id,
        with_entity=data.get("with_entity"),
        rel_type=data.get("rel_type", "related"),
        note=data.get("note"),
    )
    if entry is None:
        raise HTTPException(status_code=404, detail="Wiki entry not found")
    vt = VersionTracker(Path(project["root_path"]))
    vt.increment("wiki")
    return {"entry": entry}


@router.delete("/projects/{project_id}/knowledge/wiki/{category}/{entry_id}/relationship/{with_entity}")
async def delete_wiki_relationship(project_id: str, category: str, entry_id: str, with_entity: str, expected_updated_at: str | None = None):
    """Remove a relationship from a wiki entry."""
    from memory import WikiManager, VersionTracker
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    if category not in ["character", "location", "faction"]:
        raise HTTPException(status_code=400, detail="Invalid category")

    wm = WikiManager(Path(project["root_path"]))
    if expected_updated_at is not None:
        _check_edit_version(wm.get(category, entry_id), {"expected_updated_at": expected_updated_at})
    entry = wm.remove_relationship(category, entry_id, with_entity)
    if entry is None:
        raise HTTPException(status_code=404, detail="Wiki entry not found")
    vt = VersionTracker(Path(project["root_path"]))
    vt.increment("wiki")
    return {"entry": entry}


@router.get("/projects/{project_id}/knowledge/style")
async def get_style(project_id: str):
    """Get style guide."""
    from memory import StyleManager, VersionTracker
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    sm = StyleManager(Path(project["root_path"]))
    vt = VersionTracker(Path(project["root_path"]))

    return {
        "style": sm.get_style(),
        "version": vt.get("style"),
    }


@router.get("/projects/{project_id}/knowledge/versions")
async def get_knowledge_versions(project_id: str):
    """Get current knowledge versions (for cache validation)."""
    from memory import VersionTracker
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    vt = VersionTracker(Path(project["root_path"]))
    return {"versions": vt.get_versions()}


@router.put("/projects/{project_id}/knowledge/style")
async def update_style(project_id: str, updates: dict):
    """Update style guide fields.

    Tags are merged (added), not replaced. To remove a tag, use
    DELETE /projects/{id}/knowledge/style/tags/{tag}.
    """
    from memory import StyleManager, VersionTracker
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    sm = StyleManager(Path(project["root_path"]))
    vt = VersionTracker(Path(project["root_path"]))
    expected = updates.pop("expected_version", None)
    if expected is not None and expected != vt.get("style"):
        raise HTTPException(status_code=409, detail="Style changed since it was loaded. Copy your draft and reload before saving.")
    sm.update_style(updates)

    # Bump version so cache invalidates
    vt = VersionTracker(Path(project["root_path"]))
    vt.increment("style")

    return {
        "style": sm.get_style(),
        "version": vt.get("style"),
    }


@router.delete("/projects/{project_id}/knowledge/style/tags/{tag}")
async def remove_style_tag(project_id: str, tag: str):
    """Remove a specific tag from the style guide."""
    from memory import StyleManager, VersionTracker
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    sm = StyleManager(Path(project["root_path"]))
    removed = sm.remove_tag(tag)
    if not removed:
        raise HTTPException(status_code=404, detail=f"Tag '{tag}' not found")

    vt = VersionTracker(Path(project["root_path"]))
    vt.increment("style")

    return {"style": sm.get_style(), "removed": tag}


@router.get("/projects/{project_id}/knowledge/world-notes")
async def get_world_notes(project_id: str):
    """Get world-building free-text notes.

    Falls back to auto-generated memory/wikipedia.md when the user has not
    written any custom world notes yet, so the World tab shows data after
    translation.
    """
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    notes_path = Path(project["root_path"]) / "knowledge" / "world_notes.md"
    if notes_path.exists():
        content = notes_path.read_text(encoding="utf-8")
        if content.strip():
            return {"content": content}

    # Fallback: serve auto-generated wikipedia.md so the World tab is not empty
    wiki_path = Path(project["root_path"]) / "memory" / "wikipedia.md"
    if wiki_path.exists():
        content = wiki_path.read_text(encoding="utf-8")
    else:
        content = ""
    return {"content": content}


@router.put("/projects/{project_id}/knowledge/world-notes")
async def update_world_notes(project_id: str, data: dict):
    """Update world-building free-text notes."""
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    notes_path = Path(project["root_path"]) / "knowledge" / "world_notes.md"
    if "expected_content" in data:
        current = notes_path.read_text(encoding="utf-8") if notes_path.exists() else None
        # The read endpoint falls back to the Director-generated wiki when notes are absent.
        if current is None:
            wiki_path = Path(project["root_path"]) / "memory" / "wikipedia.md"
            current = wiki_path.read_text(encoding="utf-8") if wiki_path.exists() else ""
        if current != data["expected_content"]:
            raise HTTPException(status_code=409, detail="World notes changed since editing began; copy your draft and reload before saving")
    notes_path.parent.mkdir(parents=True, exist_ok=True)
    notes_path.write_text((data.get("content", "")), encoding="utf-8")
    from memory.version_tracker import VersionTracker
    VersionTracker(Path(project["root_path"])).increment("style")
    return {"updated": True, "content": data.get("content", "")}


@router.get("/projects/{project_id}/knowledge/timeline")
async def get_timeline(project_id: str):
    """List all timeline events, sorted by chapter/order."""
    from memory import TimelineManager
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    tm = TimelineManager(Path(project["root_path"]))
    return {"events": tm.list_events()}


@router.post("/projects/{project_id}/knowledge/timeline")
async def add_timeline_event(project_id: str, event: dict):
    """Add a new timeline event."""
    from memory import TimelineManager, VersionTracker
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    tm = TimelineManager(Path(project["root_path"]))
    new_event = tm.add_event(
        title=event.get("title"),
        description=event.get("description", ""),
        chapter=event.get("chapter", 0),
        order=event.get("order", 0),
        characters=event.get("characters"),
        tags=event.get("tags"),
    )
    VersionTracker(Path(project["root_path"])).increment("timeline")
    return {"event": new_event}


@router.put("/projects/{project_id}/knowledge/timeline/{event_id}")
async def update_timeline_event(project_id: str, event_id: str, updates: dict):
    """Update a timeline event."""
    from memory import TimelineManager, VersionTracker
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    tm = TimelineManager(Path(project["root_path"]))
    _check_edit_version(tm.get(event_id), updates)
    updated = tm.update_event(event_id, **updates)
    if updated is None:
        raise HTTPException(status_code=404, detail="Timeline event not found")
    VersionTracker(Path(project["root_path"])).increment("timeline")
    return {"event": updated}


@router.delete("/projects/{project_id}/knowledge/timeline/{event_id}")
async def delete_timeline_event(project_id: str, event_id: str):
    """Delete a timeline event."""
    from memory import TimelineManager, VersionTracker
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    tm = TimelineManager(Path(project["root_path"]))
    if not tm.delete_event(event_id):
        raise HTTPException(status_code=404, detail="Timeline event not found")
    VersionTracker(Path(project["root_path"])).increment("timeline")
    return {"deleted": True}


@router.get("/projects/{project_id}/knowledge/research")
async def get_research(project_id: str):
    """List all research/reference facts."""
    from memory import ResearchManager
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    rm = ResearchManager(Path(project["root_path"]))
    return {"facts": rm.list_all()}


@router.post("/projects/{project_id}/knowledge/research")
async def add_research_fact(project_id: str, fact: dict):
    """Add a new research fact."""
    from memory import ResearchManager, VersionTracker
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    rm = ResearchManager(Path(project["root_path"]))
    new_fact = rm.add_fact(
        topic=fact.get("topic"),
        note=fact.get("note", ""),
        keywords=fact.get("keywords"),
        category=fact.get("category", "general"),
    )
    VersionTracker(Path(project["root_path"])).increment("research")
    return {"fact": new_fact}


@router.put("/projects/{project_id}/knowledge/research/{fact_id}")
async def update_research_fact(project_id: str, fact_id: str, updates: dict):
    """Update a research fact."""
    from memory import ResearchManager, VersionTracker
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    rm = ResearchManager(Path(project["root_path"]))
    _check_edit_version(rm.get(fact_id), updates)
    updated = rm.update_fact(fact_id, **updates)
    if updated is None:
        raise HTTPException(status_code=404, detail="Research fact not found")
    VersionTracker(Path(project["root_path"])).increment("research")
    return {"fact": updated}


@router.delete("/projects/{project_id}/knowledge/research/{fact_id}")
async def delete_research_fact(project_id: str, fact_id: str):
    """Delete a research fact."""
    from memory import ResearchManager, VersionTracker
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    rm = ResearchManager(Path(project["root_path"]))
    if not rm.delete_fact(fact_id):
        raise HTTPException(status_code=404, detail="Research fact not found")
    VersionTracker(Path(project["root_path"])).increment("research")
    return {"deleted": True}


@router.get("/projects/{project_id}/knowledge/world")
async def get_world_entries(project_id: str, category: str = "magic_system"):
    """Get structured world-building entries by category."""
    from memory import WorldManager
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    if category not in WorldManager.CATEGORIES:
        raise HTTPException(status_code=400, detail="Invalid category")

    wm = WorldManager(Path(project["root_path"]))
    entries = wm.get_all(category)
    return {"category": category, "entries": list(entries.values())}


@router.post("/projects/{project_id}/knowledge/world/{category}")
async def add_world_entry(project_id: str, category: str, entry: dict):
    """Add a new structured world-building entry."""
    from memory import WorldManager, VersionTracker
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    if category not in WorldManager.CATEGORIES:
        raise HTTPException(status_code=400, detail="Invalid category")

    wm = WorldManager(Path(project["root_path"]))
    new_entry = wm.add_entry(
        category=category,
        name=entry.get("name"),
        description=entry.get("description", ""),
        rules=entry.get("rules"),
        keywords=entry.get("keywords"),
    )
    VersionTracker(Path(project["root_path"])).increment("world")
    return {"entry": new_entry}


@router.put("/projects/{project_id}/knowledge/world/{category}/{entry_id}")
async def update_world_entry(project_id: str, category: str, entry_id: str, updates: dict):
    """Update a structured world-building entry."""
    from memory import WorldManager, VersionTracker
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    if category not in WorldManager.CATEGORIES:
        raise HTTPException(status_code=400, detail="Invalid category")

    wm = WorldManager(Path(project["root_path"]))
    _check_edit_version(wm.get(category, entry_id), updates)
    updated = wm.update_entry(category, entry_id, **updates)
    if updated is None:
        raise HTTPException(status_code=404, detail="World entry not found")
    VersionTracker(Path(project["root_path"])).increment("world")
    return {"entry": updated}


@router.delete("/projects/{project_id}/knowledge/world/{category}/{entry_id}")
async def delete_world_entry(project_id: str, category: str, entry_id: str):
    """Delete a structured world-building entry."""
    from memory import WorldManager, VersionTracker
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    if category not in WorldManager.CATEGORIES:
        raise HTTPException(status_code=400, detail="Invalid category")

    wm = WorldManager(Path(project["root_path"]))
    if not wm.delete_entry(category, entry_id):
        raise HTTPException(status_code=404, detail="World entry not found")
    VersionTracker(Path(project["root_path"])).increment("world")
    return {"deleted": True}


@router.delete("/projects/{project_id}/cache/translation")
async def clear_translation_cache(project_id: str):
    """Clear all translation cache for a project."""
    from translation.translation_cache import TranslationCache
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    cache = TranslationCache(Path(project["root_path"]))
    cleared = cache.clear_all()
    return {"cleared": cleared}


@router.get("/projects/{project_id}/cache/stats")
async def get_cache_stats(project_id: str):
    """Get translation cache statistics."""
    from translation.translation_cache import TranslationCache
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    cache = TranslationCache(Path(project["root_path"]))
    return cache.get_stats()


# ─── Global Learning Endpoints ──────────────────────────────
# Knowledge learned from past translation projects, stored globally
# and scoped by language pair + genre for cross-project reuse.

@router.get("/knowledge/global-learning")
async def list_global_learning(
    scope_lang: str = "",
    scope_genre: str = "",
):
    """Get all globally learned knowledge, optionally filtered by scope."""
    from knowledge import get_global_learning_manager
    gl_mgr = get_global_learning_manager()
    return gl_mgr.get_all(scope_lang, scope_genre)


@router.get("/knowledge/global-learning/relevant")
async def get_relevant_learning(
    scope_lang: str = "",
    scope_genre: str = "",
):
    """Get relevant learned knowledge for a language pair + genre."""
    from knowledge import get_global_learning_manager
    gl_mgr = get_global_learning_manager()
    return gl_mgr.get_relevant(scope_lang, scope_genre)


@router.get("/knowledge/global-learning/stats")
async def get_global_learning_stats():
    """Get summary statistics about global learned knowledge."""
    from knowledge import get_global_learning_manager
    gl_mgr = get_global_learning_manager()
    return gl_mgr.get_stats()


# ─── Global Learning: Terms CRUD ────────────────────────────

@router.post("/knowledge/global-learning/terms")
async def add_global_learning_term(entry: dict):
    """Add a globally learned term."""
    from knowledge import get_global_learning_manager
    gl_mgr = get_global_learning_manager()
    entry_id = gl_mgr.add_term(entry)
    return {"id": entry_id}


@router.put("/knowledge/global-learning/terms/{entry_id}")
async def edit_global_learning_term(entry_id: str, updates: dict):
    """Edit a globally learned term."""
    from knowledge import get_global_learning_manager
    gl_mgr = get_global_learning_manager()
    ok = gl_mgr.edit_term(entry_id, updates)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Term not found: {entry_id}")
    return {"updated": True}


@router.delete("/knowledge/global-learning/terms/{entry_id}")
async def remove_global_learning_term(entry_id: str):
    """Remove a globally learned term."""
    from knowledge import get_global_learning_manager
    gl_mgr = get_global_learning_manager()
    ok = gl_mgr.remove_term(entry_id)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Term not found: {entry_id}")
    return {"removed": True}


# ─── Global Learning: Patterns CRUD ─────────────────────────

@router.post("/knowledge/global-learning/patterns")
async def add_global_learning_pattern(entry: dict):
    """Add a globally learned translation pattern."""
    from knowledge import get_global_learning_manager
    gl_mgr = get_global_learning_manager()
    entry_id = gl_mgr.add_pattern(entry)
    return {"id": entry_id}


@router.put("/knowledge/global-learning/patterns/{entry_id}")
async def edit_global_learning_pattern(entry_id: str, updates: dict):
    """Edit a globally learned translation pattern."""
    from knowledge import get_global_learning_manager
    gl_mgr = get_global_learning_manager()
    ok = gl_mgr.edit_pattern(entry_id, updates)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Pattern not found: {entry_id}")
    return {"updated": True}


@router.delete("/knowledge/global-learning/patterns/{entry_id}")
async def remove_global_learning_pattern(entry_id: str):
    """Remove a globally learned translation pattern."""
    from knowledge import get_global_learning_manager
    gl_mgr = get_global_learning_manager()
    ok = gl_mgr.remove_pattern(entry_id)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Pattern not found: {entry_id}")
    return {"removed": True}


# ─── Global Learning: Styles CRUD ───────────────────────────

@router.post("/knowledge/global-learning/styles")
async def add_global_learning_style(entry: dict):
    """Add a globally learned style observation."""
    from knowledge import get_global_learning_manager
    gl_mgr = get_global_learning_manager()
    entry_id = gl_mgr.add_style(entry)
    return {"id": entry_id}


@router.put("/knowledge/global-learning/styles/{entry_id}")
async def edit_global_learning_style(entry_id: str, updates: dict):
    """Edit a globally learned style observation."""
    from knowledge import get_global_learning_manager
    gl_mgr = get_global_learning_manager()
    ok = gl_mgr.edit_style(entry_id, updates)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Style not found: {entry_id}")
    return {"updated": True}


@router.delete("/knowledge/global-learning/styles/{entry_id}")
async def remove_global_learning_style(entry_id: str):
    """Remove a globally learned style observation."""
    from knowledge import get_global_learning_manager
    gl_mgr = get_global_learning_manager()
    ok = gl_mgr.remove_style(entry_id)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Style not found: {entry_id}")
    return {"removed": True}


# ─── Global Learning: Sessions ──────────────────────────────

@router.get("/knowledge/global-learning-sessions")
async def list_global_learning_sessions():
    """List all global learning sessions."""
    from knowledge import get_global_learning_manager
    gl_mgr = get_global_learning_manager()
    return {"sessions": gl_mgr.get_sessions()}


@router.delete("/knowledge/global-learning-sessions/{session_id}")
async def delete_global_learning_session(session_id: str):
    """Delete a learning session and all its entries from global store."""
    from knowledge import get_global_learning_manager
    gl_mgr = get_global_learning_manager()
    removed = gl_mgr.delete_session(session_id)
    return {"removed": removed}


# ─── Helpers ─────────────────────────────────────────────────

def _list_dir(path: Path) -> list[dict]:
    """List files in a directory."""
    if not path.exists():
        return []
    files = []
    for f in path.iterdir():
        if f.is_file():
            files.append({
                "name": f.name,
                "size": f.stat().st_size,
            })
    return files
