"""
Chapter Workspace endpoints — chapter grouping + find-replace.
"""

import json
import logging
from pathlib import Path
from fastapi import APIRouter, HTTPException

logger = logging.getLogger("novelflow.api.chapter")
router = APIRouter(prefix="", tags=["chapter"])


@router.get("/projects/{project_id}/chapters/{file_id}")
async def get_chapters(project_id: str, file_id: str):
    """Group chunks by chapter and compute per-chapter translation progress."""
    from orchestration.project_manager import get_project_manager
    from orchestration.import_service import get_import_service

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    root = Path(project["root_path"])
    importer = get_import_service()

    try:
        chunks_data = importer.load_chunks(root, file_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Chunks not found")

    chunks = chunks_data.get("chunks", [])

    # Load translated output to count done items
    translated_path = root / "translated" / f"{file_id}_translated.json"
    translated_items: dict[tuple[int, int], bool] = {}
    if translated_path.exists():
        try:
            t_data = json.loads(translated_path.read_text(encoding="utf-8"))
            for chunk in t_data:
                ci = chunk.get("chunk_index", -1)
                for ii, item in enumerate(chunk.get("items", [])):
                    if item.get("translation"):
                        translated_items[(ci, ii)] = True
        except Exception as e:
            logger.warning("Failed to read translated file %s: %s", translated_path, e)

    # Group by chapter
    chapters: dict[str, dict] = {}
    chapter_order: list[str] = []

    for chunk in chunks:
        # Determine chapter name: item-level chapter → context.chapter → synthetic
        chapter_name = None
        items = chunk.get("items", [])
        for item in items:
            if item.get("chapter"):
                chapter_name = item["chapter"]
                break
        if not chapter_name:
            ctx = chunk.get("context", {})
            chapter_name = ctx.get("chapter", f"Chương {len(chapter_order) + 1}")

        if chapter_name not in chapters:
            chapters[chapter_name] = {
                "name": chapter_name,
                "index": len(chapter_order),
                "total_items": 0,
                "done_items": 0,
                "chunk_indices": [],
            }
            chapter_order.append(chapter_name)

        ch = chapters[chapter_name]
        ci = chunk.get("chunk_index", 0)
        ch["chunk_indices"].append(ci)
        for ii in range(len(items)):
            ch["total_items"] += 1
            if translated_items.get((ci, ii)):
                ch["done_items"] += 1

    # Compute status
    result_chapters = []
    for name in chapter_order:
        ch = chapters[name]
        if ch["done_items"] == 0:
            status = "pending"
        elif ch["done_items"] >= ch["total_items"]:
            status = "done"
        else:
            status = "in_progress"
        ch["status"] = status
        result_chapters.append(ch)

    total_items = sum(c["total_items"] for c in result_chapters)
    done_items = sum(c["done_items"] for c in result_chapters)

    return {
        "chapters": result_chapters,
        "file_id": file_id,
        "total_chapters": len(result_chapters),
        "total_items": total_items,
        "done_items": done_items,
    }


@router.post("/projects/{project_id}/replace")
async def replace_in_translation(project_id: str, data: dict):
    """Find and replace text in the translated JSON for a file.

    Body: { \"file_id\": str, \"find\": str, \"replace\": str,
            \"scope\": \"source\"|\"target\"|\"both\" (default \"target\") }
    Returns: { \"count\": int, \"replaced_items\": [...] }
    """
    from orchestration.project_manager import get_project_manager

    file_id = data.get("file_id", "")
    find = data.get("find", "")
    replace = data.get("replace", "")
    scope = data.get("scope", "target")

    if not file_id or not find:
        raise HTTPException(status_code=400, detail="file_id and find are required")
    if not replace:
        replace = ""

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    root = Path(project["root_path"])
    translated_path = root / "translated" / f"{file_id}_translated.json"

    if not translated_path.exists():
        raise HTTPException(status_code=404, detail="No translated output found for this file")

    data_dict = json.loads(translated_path.read_text(encoding="utf-8"))
    count = 0
    replaced = []

    source_path = root / "source" / f"{file_id}_chunks.json"
    source_data = None
    if scope in ("source", "both") and source_path.exists():
        source_data = json.loads(source_path.read_text(encoding="utf-8"))

    for chunk in data_dict:
        ci = chunk.get("chunk_index", -1)
        for ii, item in enumerate(chunk.get("items", [])):
            modified = False
            if scope in ("target", "both") and item.get("translation"):
                old = item["translation"]
                occ = old.count(find)
                new = old.replace(find, replace)
                if new != old:
                    item["translation"] = new
                    modified = True
                    count += occ
            if scope in ("source", "both") and item.get("text"):
                old = item["text"]
                occ = old.count(find)
                new = old.replace(find, replace)
                if new != old:
                    item["text"] = new
                    modified = True
                    count += occ
            if modified:
                replaced.append({"chunk_index": ci, "item_index": ii})

    if source_data is not None:
        source_modified = False
        for chunk in source_data.get("chunks", []):
            for item in chunk.get("items", []):
                old = item.get("text", "")
                new = old.replace(find, replace)
                if new != old:
                    item["text"] = new
                    source_modified = True
        if source_modified:
            source_path.write_text(
                json.dumps(source_data, ensure_ascii=False, indent=2), encoding="utf-8"
            )

    if count > 0:
        translated_path.write_text(
            json.dumps(data_dict, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    # Sync the replacement into session checkpoints too. Consistency-pass and
    # session-based re-assembly read from SessionManager (not _translated.json),
    # so without this they would see stale pre-replace text. We do NOT bump any
    # knowledge version here on purpose — that would invalidate the translation
    # cache and could re-translate over these manual edits.
    if count > 0:
        try:
            from orchestration.session_manager import SessionManager

            sm = SessionManager(root)
            for sess in sm.list_sessions():
                if sess.get("file_id") != file_id:
                    continue
                sid = sess["id"]
                translations = sm.get_translated_chunks(sid)
                for chunk_id, items in translations.items():
                    changed = False
                    for item in items:
                        if scope in ("target", "both") and item.get("translation"):
                            new = item["translation"].replace(find, replace)
                            if new != item["translation"]:
                                item["translation"] = new
                                changed = True
                        if scope in ("source", "both") and item.get("text"):
                            new = item["text"].replace(find, replace)
                            if new != item["text"]:
                                item["text"] = new
                                changed = True
                    if changed:
                        sm.save_chunk_translation(sid, chunk_id, items)
        except Exception:
            logger.warning("Failed to sync replace into session checkpoints", exc_info=True)

    return {"count": count, "replaced_items": replaced}


@router.post("/projects/{project_id}/term-replacement")
async def apply_term_replacement(project_id: str, data: dict):
    """Replace a literal target term and retain a guarded undo snapshot."""
    import base64
    import hashlib
    import re
    import uuid
    from orchestration.project_manager import get_project_manager
    from api.translation import _pipelines
    file_id, old, new = data.get("file_id"), data.get("old"), data.get("new")
    if not isinstance(file_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", file_id) or not isinstance(old, str) or not old or not isinstance(new, str) or not new or old == new:
        raise HTTPException(status_code=400, detail="Invalid file or terms")
    project = await (await get_project_manager()).get_project(project_id)
    if project is None: raise HTTPException(status_code=404, detail="Project not found")
    if _pipelines.get(project_id) and _pipelines[project_id].is_running: raise HTTPException(status_code=409, detail="Pause translation before updating terms")
    root = Path(project["root_path"])
    output = root / "translated" / f"{file_id}_translated.json"
    if not output.is_file(): raise HTTPException(status_code=404, detail="Translated output not found")
    paths = [output]
    source = root / "source" / f"{file_id}_chunks.json"
    if source.is_file(): paths.append(source)
    for checkpoint in (root / "sessions").glob("*/checkpoint.json"):
        checkpoint_data = json.loads(checkpoint.read_text(encoding="utf-8"))
        if checkpoint_data.get("file_id") == file_id:
            for name in ("translations.json", "humanized.json"):
                f = checkpoint.parent / name
                if f.is_file(): paths.append(f)
    def replace_values(obj):
        count = 0
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k == "translation" and isinstance(v, str):
                    count += v.count(old); obj[k] = v.replace(old, new)
                else: count += replace_values(v)
        elif isinstance(obj, list):
            for value in obj: count += replace_values(value)
        return count
    records = []
    output_count = 0
    for path in paths:
        raw = path.read_bytes()
        value = json.loads(raw.decode("utf-8"))
        count = replace_values(value)
        if path == output: output_count = count
        if count:
            changed = json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")
            records.append({"path": str(path.relative_to(root)), "before": base64.b64encode(raw).decode("ascii"), "after_hash": hashlib.sha256(changed).hexdigest(), "after": changed})
    if not output_count: return {"count": 0, "undo_id": None}
    undo_id = uuid.uuid4().hex
    backup_dir = root / "sessions" / "term_undo"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup_path = backup_dir / f"{undo_id}.json"
    backup_path.write_text(json.dumps({"files": [{k:v for k,v in record.items() if k != "after"} for record in records]}), encoding="utf-8")
    written = []
    try:
        for record in records:
            path = root / record["path"]
            path.write_bytes(record["after"])
            written.append(record)
    except Exception:
        for record in written: (root / record["path"]).write_bytes(base64.b64decode(record["before"]))
        raise
    return {"count": output_count, "undo_id": undo_id}


@router.post("/projects/{project_id}/term-replacement/{undo_id}/undo")
async def undo_term_replacement(project_id: str, undo_id: str):
    import base64
    import hashlib
    import re
    from orchestration.project_manager import get_project_manager
    from api.translation import _pipelines
    if not re.fullmatch(r"[0-9a-f]{32}", undo_id): raise HTTPException(status_code=400, detail="Invalid undo ID")
    project = await (await get_project_manager()).get_project(project_id)
    if project is None: raise HTTPException(status_code=404, detail="Project not found")
    if _pipelines.get(project_id) and _pipelines[project_id].is_running: raise HTTPException(status_code=409, detail="Pause translation before undo")
    root = Path(project["root_path"]).resolve()
    backup_path = root / "sessions" / "term_undo" / f"{undo_id}.json"
    if not backup_path.is_file(): raise HTTPException(status_code=404, detail="Undo record not found")
    records = json.loads(backup_path.read_text(encoding="utf-8"))["files"]
    for record in records:
        path = (root / record["path"]).resolve()
        if not path.is_relative_to(root) or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != record["after_hash"]:
            raise HTTPException(status_code=409, detail="A file changed after the update; undo would overwrite newer edits")
    for record in records: (root / record["path"]).write_bytes(base64.b64decode(record["before"]))
    backup_path.unlink()
    return {"undone": True}
