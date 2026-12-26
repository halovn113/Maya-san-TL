"""Staged file actions. Existing output is untouched until the entire action validates."""
import copy
import json
import shutil
from pathlib import Path

from knowledge.knowledge_compiler import KnowledgeCompiler
from orchestration.translation_revision import atomic_write, file_hash, output_path, publish
from translation.improvement import align, improve, normalize
from translation.translation_loop import TranslationLoop
from translator.translator_ai import TranslatorAI
from translator.text_guards import is_translatable, translation_error
from usage.meter import UsageMeter
from usage.runtime import track_processing


def has_translation(chunks) -> bool:
    """Source-only output from a failed run is not an existing translation.

    Partial drafts still count, including failed items, to prevent silent overwrite.
    """
    return any(isinstance(item.get('translation'), str) and item['translation'].strip()
               for chunk in normalize(chunks) for item in chunk.get('items', []))


def current_output(root: Path, file_id: str, source_data: dict) -> list:
    """Overlay newer resumable checkpoints; staged actions never enter this view."""
    from orchestration.session_manager import SessionManager
    path = output_path(root, file_id)
    draft = normalize(json.loads(path.read_text(encoding='utf-8'))) if path.exists() else []
    if not (root / 'sessions').exists():
        return draft
    sm = SessionManager(root)
    for session in sm.list_sessions():
        if session.get('file_id') != file_id or session.get('status') == 'abandoned':
            continue
        checkpoint = root / 'sessions' / session['id'] / 'checkpoint.json'
        if path.exists() and (session['status'] not in {'in_progress', 'paused'}
                              or checkpoint.stat().st_mtime_ns <= path.stat().st_mtime_ns):
            continue
        assembled = sm.assemble_translated_content(session['id'], source_data.get('chunks', []))
        live = {chunk.get('chunk_index', index): chunk for index, chunk in enumerate(assembled) if chunk.get('translated')}
        if not live:
            continue
        base = draft or assembled
        return [live.get(chunk.get('chunk_index', index), chunk) for index, chunk in enumerate(base)]
    return draft


def preflight(root: Path, file_id: str, source_data: dict) -> dict:
    path = output_path(root, file_id)
    manifest = source_data.get("source_document", {})
    compatible = True
    reason = ""
    warning_code = "legacy_docx_mapping" if manifest.get("format") == "docx" and manifest.get("version") == 1 else ""
    if manifest.get("preserves_source"):
        filename = manifest.get("filename", "")
        if not filename or Path(filename).name != filename or "\\" in filename:
            raise ValueError("Invalid source filename")
        if file_hash(root / "source" / filename) != manifest.get("sha256"):
            raise ValueError("Original source changed; reimport before translating")
        from parser.source_document import read_document
        actual, _ = read_document(root / "source" / filename, legacy=manifest.get("version") == 1)
        if actual != manifest:
            raise ValueError("Source mapping changed; reimport before translating")
    draft = []
    if path.exists():
        draft = normalize(json.loads(path.read_text(encoding="utf-8")))
        try:
            align(source_data["chunks"], draft)
        except ValueError as error:
            compatible = False
            reason = str(error)
    pending_review_run = ""
    resumable_style = None
    previous_reviews = []
    for report_path in sorted((root / "sessions").glob("action_*/findings.json"), key=lambda path: path.stat().st_mtime, reverse=True):
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
            if report.get("file_id") == file_id:
                previous_reviews.append({"kind": report.get('kind', ''), "run_id": report_path.parent.name, "failed_count": len(report.get("failed_paragraphs", [])),
                                         "reviewed": report.get("reviewed", 0), "status": report.get("status", ""), "target_lang": report.get("target_lang", "")})
                if report.get('kind') == 'style_polish' and report.get('status') in {'running', 'paused'} and resumable_style is None:
                    metadata_path = report_path.parent / 'action.json'
                    metadata = json.loads(metadata_path.read_text(encoding='utf-8')) if metadata_path.exists() else {}
                    resumable_style = {'run_id': report_path.parent.name, 'reviewed': report.get('reviewed', 0),
                                       'total': len(report.get('selected_paragraph_ids', [])), 'target_lang': report.get('target_lang', ''),
                                       'chapter_indices': report.get('chapter_indices', []), 'knowledge_snapshot': report.get('knowledge_snapshot'),
                                       'rule_id': metadata.get('rule_id'), 'tier': metadata.get('tier', 'balanced')}
                if report.get("status") == "awaiting_approval" and not pending_review_run:
                    pending_review_run = report_path.parent.name
        except (OSError, ValueError):
            continue
    return {"resumable_style": resumable_style, "content_type": source_data.get('content_type', 'novel'), "source_format": manifest.get('format', ''), "previous_reviews": previous_reviews, "pending_review_run": pending_review_run, "has_translation": has_translation(current_output(root, file_id, source_data)), "output_hash": file_hash(path),
            "eligible_items": sum(is_translatable(item.get("text", "")) and not item.get("protected") for chunk in source_data.get("chunks", []) for item in chunk.get("items", [])),
            "can_improve": compatible, "reason": reason, "warning_code": warning_code}


@track_processing
async def run_action(project, data, source_data, ai_config, progress, workspace: Path):
    root = Path(project["root_path"])
    file_id = data.file_id
    canonical = output_path(root, file_id)
    expected = file_hash(canonical)
    if data.expected_output_hash != expected:
        raise ValueError("Translation changed. Refresh and choose the action again.")
    source_path = root / "source" / f"{file_id}_chunks.json"
    source_hash = file_hash(source_path)
    old = json.loads(canonical.read_text(encoding="utf-8")) if canonical.exists() else []
    chunks = copy.deepcopy(source_data["chunks"])
    manifest = source_data.get("source_document", {})
    if manifest.get("preserves_source"):
        from parser.source_document import read_document
        filename = manifest["filename"]
        actual, _ = read_document(root / "source" / filename, legacy=manifest.get("version") == 1)
        if actual != manifest:
            raise ValueError("Source mapping changed; reimport before running this action")
    target = data.target_lang or project.get("target_lang") or "vi"
    custom_rule = ""
    if data.rule_id:
        from memory.rules import RuleManager
        manager = RuleManager(root, target_lang=target)
        rule = manager.get(data.rule_id)
        if rule:
            custom_rule = manager.compile(rule)
    metadata = {"action": data.action, "memory_policy": data.memory_policy, "review_scope": data.review_scope,
                "file_id": file_id, "target_lang": target, "source_hash": source_hash,
                "output_hash": expected, "chapter_indices": data.chapter_indices, "rule_id": data.rule_id, "tier": data.tier, "status": "running"}
    atomic_write(workspace.parent / "action.json", json.dumps(metadata).encode())
    workspace.mkdir(parents=True, exist_ok=True)
    memory_root = workspace
    resuming_style = data.review_scope == 'style' and bool(data.prior_review_run_id) and not data.retry_failed_review
    if data.memory_policy == "keep" and not resuming_style:
        # Snapshot memory, never write Director or cache changes into the shared project.
        for name in ("knowledge", "memory"):
            origin = root / name
            if origin.exists():
                def ignore(directory, names):
                    return [name for name in names if name == "cache" or (Path(directory) / name).is_symlink()]
                shutil.copytree(origin, workspace / name, ignore=ignore)
    (workspace / "config.json").write_text(json.dumps({"source_lang": project.get("source_lang", ""), "target_lang": target}), encoding="utf-8")
    compiler = KnowledgeCompiler(memory_root, target_lang=target, content_type=source_data.get("content_type", "novel"),
                                 include_global_learning=data.memory_policy != "fresh")
    compiler.story_root = root if data.memory_policy == 'keep' else workspace
    try:
        with UsageMeter.scope(project["id"], file_id, "translator"):
            if data.action == 'improve' and (manifest.get('format') == 'docx' or data.review_scope in {'retrospective', 'style'}):
                if data.review_scope == 'style':
                    from translation.style_review import prepare
                    report = await prepare(root, file_id, source_data, old, ai_config, compiler, target,
                                           data.chapter_indices, progress, workspace, data.knowledge_snapshot, custom_rule,
                                           resume=resuming_style, retry_failed=False,
                                           prior_run=data.prior_review_run_id if data.retry_failed_review else None)
                elif data.review_scope == 'retrospective':
                    from translation.retrospective import prepare
                    report = await prepare(root, file_id, source_data, old, ai_config, target,
                                           data.chapter_indices, progress, workspace, data.evidence_ids, data.knowledge_snapshot, custom_rule)
                else:
                    from translation.docx_findings import prepare
                    report = await prepare(root, file_id, source_data, old, ai_config, compiler, target,
                                           data.review_scope, data.chapter_indices, progress, workspace, custom_rule, data.prior_review_run_id)
                if file_hash(canonical) != expected or file_hash(source_path) != source_hash:
                    raise ValueError("Source or translation changed during review; result is stale")
                if data.review_scope == 'style':
                    report.update(rule_id=data.rule_id, tier=data.tier)
                    atomic_write(workspace.parent / 'findings.json', json.dumps(report, ensure_ascii=False).encode())
                metadata.update(status=report["status"], reviewed=report["reviewed"], findings=len(report["findings"]))
                atomic_write(workspace.parent / "action.json", json.dumps(metadata).encode())
                return {"published": False, "completed_chunks": 0, "failed_chunks": 0,
                        "review_run_id": workspace.parent.name, "status": report["status"],
                        "findings_count": len(report["findings"]), "skipped_complex": report["skipped_complex"],
                        "failed_review_count": len(report.get("failed_paragraphs", []))}
            if data.action == "improve":
                result, counts = await improve(chunks, old, ai_config, compiler, target, data.review_scope, data.chapter_indices, progress, file_id=file_id)
            else:
                if data.memory_policy == "fresh" and data.mode == "ai":
                    from director.bootstrap import BootstrapAnalyzer
                    from api.translation import _opening_text, AUTO_BOOTSTRAP_TIMEOUT_SECONDS
                    import asyncio
                    bootstrap = BootstrapAnalyzer(workspace, ai_config, target_lang=target, source_lang=project.get("source_lang", ""))
                    try:
                        UsageMeter.set_context(role="director")
                        await asyncio.wait_for(bootstrap.run(_opening_text(chunks), on_progress=lambda step: progress(0, len(chunks), "bootstrap", step)), AUTO_BOOTSTRAP_TIMEOUT_SECONDS)
                    except asyncio.TimeoutError:
                        pass  # best-effort like initial translation
                    finally:
                        await bootstrap.close()
                        UsageMeter.set_context(role="translator")
                if data.chapter_indices:
                    existing, rows = align(chunks, old)
                else:
                    existing, rows = [], []  # full rerun does not depend on the old draft's mapping
                # Preserve unrelated chapters/items by merging into original source order.
                drafts = {(ci, ii): item for ci, ii, _, item in rows}
                result = []
                translator = TranslatorAI(ai_config)
                completed = 0
                try:
                    for ci, chunk in enumerate(chunks):
                        selected = not data.chapter_indices or TranslationLoop._chunk_chapter(chunk) in set(data.chapter_indices)
                        if not selected:
                            old_chunk = next((old_chunk for pos, old_chunk in enumerate(normalize(old)) if old_chunk.get("chunk_index", pos) == chunk.get("chunk_index", ci)), None)
                            if old_chunk is not None:
                                result.append(copy.deepcopy(old_chunk))
                                continue
                            result.append({**chunk, "items": [copy.deepcopy(drafts.get((ci, ii)) or source) for ii, source in enumerate(chunk.get("items", []))],
                                           "translated": all(drafts.get((ci, ii), {}) and drafts[(ci, ii)].get("translation") is not None for ii, _ in enumerate(chunk.get("items", [])))})
                            continue
                        source_items = chunk.get("items", [])
                        text = " ".join(item.get("display_text", item.get("text", "")) for item in source_items)
                        context, _, compiled = compiler.build_for_prompt(text, file_id=file_id, current_chunk=ci)
                        terms = getattr(compiled, "relevant_dictionary", []) or []
                        glossary = "\n".join(f"{term.get('source')} → {term.get('target')}" for term in terms)
                        mapping = {}
                        locked = TranslationLoop._collect_locked_terms(compiled)
                        masked = [{**item, "text": TranslationLoop._mask_locked_terms(item.get("text", ""), locked, {}, mapping)} if is_translatable(item.get("text", "")) and not item.get("protected") else item for item in source_items]
                        if data.mode == "instant":
                            from api.translation import _instant_translate_file
                            staged = {**project, "root_path": str(workspace)}
                            translated = (await _instant_translate_file(staged, file_id, [{**chunk, "items": source_items}], target, progress))["chunks"][0]["items"]
                        else:
                            translated = await translator.translate_batch(masked, target_lang=target, context=context if data.mode == "ai" else "", glossary=glossary,
                                                                          source_lang=project.get("source_lang", ""), content_type=source_data.get("content_type", "novel"), custom_rule=custom_rule)
                        final = []
                        for original, item in zip(source_items, translated):
                            text = TranslationLoop._unmask_locked_terms(item.get("translation", ""), mapping)
                            error = item.get("error") or translation_error(original.get("text", ""), text, original.get("node_kind", ""))
                            if error:
                                raise ValueError(f"Translation validation failed: {error}")
                            final.append({**original, "translation": text, "model": item.get("model", "")})
                        if len(final) != len(source_items):
                            raise ValueError("Incomplete translation response")
                        result.append({**chunk, "items": final, "translated": True})
                        completed += 1
                        progress(completed, len(chunks), "translating", f"Translated {completed}/{len(chunks)}")
                finally:
                    await translator.close()
                counts = {"reviewed": 0, "repaired": completed, "failed": 0, "unchanged": 0}
            staged_path = output_path(workspace, file_id)
            content = json.dumps(result, ensure_ascii=False, indent=2).encode("utf-8")
            atomic_write(staged_path, content)
            if file_hash(source_path) != source_hash:
                raise ValueError("Source changed while this task ran; original translation retained")
            if manifest.get("preserves_source") and file_hash(root / "source" / manifest["filename"]) != manifest["sha256"]:
                raise ValueError("Original document changed while this task ran")
            if counts["failed"]:
                raise ValueError(f"{counts['failed']} segment(s) could not be repaired. Original retained; candidate remains staged.")
            if manifest.get("preserves_source"):
                from parser.source_document import patch_document
                # Validate the complete merged document before replacing the old translation.
                patch_document(root / "source" / manifest["filename"], manifest, result)
            # No-op improve preserves original bytes and avoids unnecessary revisions.
            if data.action == "improve" and result == normalize(old):
                changed = False
            else:
                changed = publish(root, file_id, content, expected, source_hash, data.action, target)
            if changed:
                from orchestration.session_manager import SessionManager
                sm = SessionManager(root)
                for session in sm.list_sessions():
                    if session.get("file_id") == file_id and session.get("status") in {"in_progress", "paused", "pending"}:
                        sm.abandon_session(session["id"])
            metadata.update(status="completed", published=changed, **counts)
            atomic_write(workspace.parent / "action.json", json.dumps(metadata).encode())
            return {**counts, "published": changed, "completed_chunks": len(result), "failed_chunks": 0, "session_id": workspace.parent.name}
    except BaseException:
        metadata['status'] = 'paused' if data.review_scope == 'style' else 'failed'
        atomic_write(workspace.parent / "action.json", json.dumps(metadata).encode())
        raise
