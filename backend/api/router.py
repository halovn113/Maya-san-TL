"""
NovelFlow API Router - Main entry point.

Combines all domain routers:
- project.py    : Project CRUD
- session.py   : Session management
- knowledge.py : Dictionary/wiki/style
- translation.py: Translation pipeline
- director.py  : AI configuration and analysis

Also contains: health, detect-language, import, export, llama-cpp
"""

import asyncio
import logging
from usage.meter import UsageMeter, track_usage
from pathlib import Path
from fastapi import APIRouter, FastAPI, HTTPException, Query, Request, BackgroundTasks
from api.models import (
    ImportRequest,
    ImportResponse,
    ExportRequest,
    ExportResponse,
    LlamaCppInstallRequest,
    PasteRequest,
)

logger = logging.getLogger("novelflow.api")

# Main router
api_router = APIRouter(prefix="/api")

# Import sub-routers
from api.project import router as project_router
from api.session import router as session_router
from api.knowledge import router as knowledge_router
from api.translation import router as translation_router
from api.director import router as director_router
from api.console import router as console_router
from api.story import router as story_router
from api.learn import router as learn_router
from api.rules import router as rules_router
from api.crawl import router as crawl_router
from api.global_endpoints import router as global_router
from api.chapter import router as chapter_router
from api.usage import router as usage_router

from api.subtitle_align import router as subtitle_align_router
# Include sub-routers
api_router.include_router(project_router)
api_router.include_router(session_router)
api_router.include_router(knowledge_router)
api_router.include_router(translation_router)
api_router.include_router(director_router)
api_router.include_router(console_router)
api_router.include_router(story_router)
api_router.include_router(learn_router)
api_router.include_router(rules_router)
api_router.include_router(crawl_router)
api_router.include_router(global_router)
api_router.include_router(chapter_router)
api_router.include_router(usage_router)
api_router.include_router(subtitle_align_router)


# ─── Health ──────────────────────────────────────────────────

@api_router.get("/health")
async def health():
    return {"status": "ok", "message": "Maya-san TL backend is running"}


# ─── Utilities ───────────────────────────────────────────────

@api_router.post("/detect-language")
async def detect_language(text: str = Query(..., description="Text sample to detect language")):
    """Detect the language of a text sample."""
    try:
        from langdetect import detect, DetectorFactory
        DetectorFactory.seed = 0
        lang = detect(text[:500])
        return {"detected": lang}
    except ImportError:
        return {"detected": None, "error": "langdetect not installed. Run: pip install langdetect"}
    except Exception as e:
        return {"detected": None, "error": str(e)}


# ─── Import ──────────────────────────────────────────────────

@api_router.post("/projects/{project_id}/import", response_model=ImportResponse)
async def import_file(project_id: str, data: ImportRequest):
    """Import a source file for translation."""
    from orchestration.project_manager import get_project_manager
    from orchestration.import_service import get_import_service

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    importer = get_import_service()
    try:
        result = await asyncio.to_thread(
            importer.import_file,
            data.file_path,
            project["root_path"],
            data.file_name,
            data.file_content,
        )
        # Auto-populate project cover & synopsis from the first imported file if missing
        try:
            from orchestration.metadata_extractor import auto_extract_project_metadata
            existing_md = dict(project.get("metadata", {}) or {})
            extracted = await asyncio.to_thread(
                auto_extract_project_metadata,
                Path(project["root_path"]),
                Path(result["copied_path"]),
                existing_md,
                result.get("parsed"),
                result.get("chunks"),
            )
            if extracted:
                existing_md.update(extracted)
                await pm.update_project(project_id, {"metadata": existing_md})
        except Exception as meta_err:
            logger.debug("Auto cover/synopsis extraction skipped: %s", meta_err)
        return ImportResponse(**result)
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.exception("Import failed")
        raise HTTPException(status_code=500, detail=str(e))

async def _save_paste(project: dict, text: str, title: str = "") -> dict:
    """Save raw text as source file through the paste pipeline.

    Shared helper for /paste and /crawl/run. Writes text to source/{file_id}_{title}.txt,
    parses with TxtParser, chunks with ChunkBuilder, returns ImportResponse data.

    Returns:
        dict with file_id, original_name, copied_path, format, content_type,
        parsed, chunks, chunks_file
    """
    import uuid
    from parser.txt_parser import TxtParser
    from parser.chunk_builder import ChunkBuilder

    safe_title = "".join(c if c.isalnum() or c in "_- " else "_" for c in title)[:60].strip() if title else "pasted"
    timestamp = uuid.uuid4().hex[:6]
    file_id = f"p{timestamp}"
    original_name = f"{file_id}_{safe_title}.txt"

    root = Path(project["root_path"])
    source_dir = root / "source"
    source_dir.mkdir(parents=True, exist_ok=True)
    dest_path = source_dir / original_name
    dest_path.write_text(text, encoding="utf-8")
    logger.info(f"Saved {len(text)} chars -> {dest_path}")

    parser = TxtParser()
    parsed = parser.parse(str(dest_path))

    builder = ChunkBuilder(max_items=20)
    chunks = builder.from_txt(parsed)

    chunks_file = source_dir / f"{file_id}_chunks.json"
    builder.save_json(chunks, chunks_file)

    return {
        "file_id": file_id,
        "original_name": original_name,
        "copied_path": str(dest_path),
        "format": "txt",
        "content_type": "novel",
        "parsed": parsed,
        "chunks": chunks,
        "chunks_file": str(chunks_file),
    }


@api_router.post("/projects/{project_id}/paste", response_model=ImportResponse)
async def paste_text(project_id: str, data: PasteRequest):
    """Paste raw text as a new source file — saves, parses, chunks, and returns."""
    from orchestration.project_manager import get_project_manager

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    result = await _save_paste(project, data.text, title=data.title or "")

    return ImportResponse(**result)


@api_router.get("/projects/{project_id}/files")
async def list_source_files(project_id: str):
    """List imported source files for a project."""
    from orchestration.project_manager import get_project_manager
    from orchestration.import_service import get_import_service

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    importer = get_import_service()
    files = importer.list_source_files(project["root_path"])
    return {"files": files}


@api_router.get("/projects/{project_id}/chunks/{file_id}")
async def get_chunks(project_id: str, file_id: str):
    """Get translation chunks for an imported file."""
    from orchestration.project_manager import get_project_manager
    from orchestration.import_service import get_import_service

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    importer = get_import_service()
    try:
        chunks_data = importer.load_chunks(project["root_path"], file_id)
        return chunks_data
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Chunks not found")


# ─── Export ─────────────────────────────────────────────────

EXPORTERS = {
    "epub": "EpubExporter",
    "docx": "DocxExporter",
    "txt": "TxtExporter",
    "md": "MarkdownExporter",
    "srt": "SrtExporter",
    "ass": "AssExporter",
    "vtt": "VttExporter",
    "pdf": "TxtExporter",
    "csv": "CsvExporter",
    "json": "JsonExporter",
    "po": "PoExporter",
    "html": "HtmlExporter",
    "rtf": "RtfExporter",
    "xlsx": "XlsxExporter",
    "ods": "OdsExporter",
    "yaml": "YamlExporter",
    "yml": "YamlExporter",
    "xml": "XmlExporter",
    "ini": "IniExporter",
    "properties": "IniExporter",
    "rpy": "RpyExporter",
    "pptx": "PptxExporter",
}


@api_router.get('/projects/{project_id}/export-structure/{file_id}')
async def preview_export_structure(project_id: str, file_id: str):
    from orchestration.project_manager import get_project_manager
    from orchestration.import_service import get_import_service
    from orchestration.translation_revision import safe_id, output_path
    from export.book_structure import preview
    import json
    project = await (await get_project_manager()).get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail='Project not found')
    try:
        safe_id(file_id)
        root = Path(project['root_path'])
        source = get_import_service().load_chunks(root, file_id)
        path = output_path(root, file_id)
        draft = json.loads(path.read_text(encoding='utf-8')) if path.exists() else []
        return preview(root, file_id, source, draft)
    except (ValueError, OSError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@api_router.post("/projects/{project_id}/export", response_model=ExportResponse)
async def export_translation(project_id: str, data: ExportRequest):
    """Export translated content to a specific format."""
    from orchestration.project_manager import get_project_manager
    from _deps import ensure_optional
    import importlib

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    if not data.file_id or Path(data.file_id).name != data.file_id or any(c in data.file_id for c in "\\/:"):
        raise HTTPException(status_code=400, detail="Invalid file ID")
    if data.mode not in {"translation_only", "bilingual"}:
        raise HTTPException(status_code=400, detail="Invalid export mode")

    # Map format → (module_name, class_name, pip import dep | None)
    # Tuples format: (module, class, dep)
    exporter_specs: dict[str, tuple[str, str, str | None]] = {
        "epub": ("export.epub_exporter", "EpubExporter", "ebooklib"),
        "docx": ("export.docx_exporter", "DocxExporter", "docx"),
        "txt": ("export.txt_exporter", "TxtExporter", None),
        "md": ("export.markdown_exporter", "MarkdownExporter", None),
        "pdf": ("export.pdf_exporter", "PdfExporter", "reportlab"),
        "srt": ("export.srt_exporter", "SrtExporter", None),
        "ass": ("export.ass_exporter", "AssExporter", None),
        "vtt": ("export.vtt_exporter", "VttExporter", None),
        "csv": ("export.csv_exporter", "CsvExporter", None),
        "json": ("export.json_exporter", "JsonExporter", None),
        "po": ("export.po_exporter", "PoExporter", None),
        "html": ("export.html_exporter", "HtmlExporter", None),
        "rtf": ("export.rtf_exporter", "RtfExporter", None),
        "xlsx": ("export.xlsx_exporter", "XlsxExporter", "openpyxl"),
        "ods": ("export.ods_exporter", "OdsExporter", "odf"),
        "yaml": ("export.yaml_exporter", "YamlExporter", "yaml"),
        "yml": ("export.yaml_exporter", "YamlExporter", "yaml"),
        "xml": ("export.xml_exporter", "XmlExporter", None),
        "ini": ("export.ini_exporter", "IniExporter", None),
        "properties": ("export.ini_exporter", "IniExporter", None),
        "rpy": ("export.rpy_exporter", "RpyExporter", None),
        "pptx": ("export.pptx_exporter", "PptxExporter", None),
    }

    if data.format not in exporter_specs:
        raise HTTPException(status_code=400, detail=f"Unsupported format: {data.format}")

    import json

    root = Path(project["root_path"])
    mode = data.mode or "translation_only"

    # Load the assembled translated chunks (saved by the translation loop)
    translated_path = root / "translated" / f"{data.file_id}_translated.json"
    if translated_path.exists():
        chunks = json.loads(translated_path.read_text(encoding="utf-8"))
        if isinstance(chunks, dict):
            chunks = chunks.get("chunks", [])
    else:
        # Fallback: assemble from the most recent session
        from orchestration.session_manager import SessionManager
        from orchestration.import_service import get_import_service
        sm = SessionManager(root)
        sessions = [s for s in sm.list_sessions() if s.get("file_id") == data.file_id]
        if not sessions:
            raise HTTPException(status_code=404, detail="Nothing translated to export yet")
        src = get_import_service().load_chunks(root, data.file_id)
        chunks = sm.assemble_translated_content(sessions[0]["id"], src.get("chunks", []))

    if not chunks:
        raise HTTPException(status_code=404, detail="Nothing translated to export yet")

    structure_view = None
    if data.book_structure is not None:
        if data.preserve_source or mode != 'translation_only' or data.format not in {'pdf', 'epub'}:
            raise HTTPException(status_code=400, detail='Book structure mapping requires rebuilt translation-only PDF/EPUB export')
        from orchestration.import_service import get_import_service
        from export.book_structure import build_view
        try:
            source_data = get_import_service().load_chunks(root, data.file_id)
            structure_view = build_view(root, data.file_id, source_data, chunks, data.book_structure)
            structure_view['toc_title'] = 'Mục lục' if project.get('target_lang') == 'vi' else 'Contents'
        except (ValueError, OSError) as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    exports_dir = root / "exports"
    exports_dir.mkdir(parents=True, exist_ok=True)
    output_name = f"{data.file_id}_{mode}.{data.format}"
    output_path = exports_dir / output_name
    # 2.1 Layout-Preserving PDF export (overlays translation directly onto original PDF)
    if data.format == "pdf" and data.preserve_source:
        pdf_matches = sorted((root / "source").glob(f"{data.file_id}_*.pdf"))
        if pdf_matches:
            from export.pdf_layout_exporter import PdfLayoutExporter
            try:
                await asyncio.to_thread(
                    PdfLayoutExporter().export,
                    chunks,
                    output_path,
                    source_path=pdf_matches[0],
                    mode=mode,
                )
                return ExportResponse(format=data.format, output_path=str(output_path), output_name=output_name)
            except Exception as e:
                logger.warning("Layout-preserving PDF export fell back to rebuilt PDF: %s", e)

    if data.preserve_source and mode == "translation_only":
        from orchestration.import_service import get_import_service
        from parser.source_document import patch_document
        import os
        import tempfile
        source_data = get_import_service().load_chunks(root, data.file_id)
        manifest = source_data.get("source_document", {})
        if not manifest.get("preserves_source"):
            raise HTTPException(status_code=400, detail="Source-preserving export unavailable for this format or legacy import. Reimport a supported source, or explicitly choose a rebuilt export.")
        source_format = manifest.get("format")
        equivalent = {"ssa": "ass", "htm": "html"}
        if equivalent.get(source_format, source_format) != data.format:
            raise HTTPException(status_code=400, detail="Preserving export requires the original format. Disable preservation explicitly to convert.")
        filename = manifest.get("filename", "")
        if not filename or Path(filename).name != filename or any(c in filename for c in "\\/:"):
            raise HTTPException(status_code=400, detail="Invalid source filename")
        try:
            output = patch_document(root / "source" / filename, manifest, chunks)
        except (ValueError, OSError) as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=exports_dir, delete=False) as handle:
                temporary = Path(handle.name)
                handle.write(output)
            os.replace(temporary, output_path)
        finally:
            if temporary and temporary.exists():
                temporary.unlink()
        return ExportResponse(format=data.format, output_path=str(output_path), output_name=output_name)

    module_name, class_name, dep = exporter_specs[data.format]
    if dep:
        ensure_optional(dep)
    exporter_class = getattr(importlib.import_module(module_name), class_name)

    # All exporters share export(chunks, output_path, ..., mode); a few take a title.
    kwargs: dict = {"mode": mode}
    if data.format in ("epub", "docx", "md", "pdf"):
        kwargs["title"] = project.get("name", "Translation")
    if data.format == "epub":
        kwargs["language"] = project.get("target_lang") or "vi"
    if data.format == "pptx":
        src_matches = sorted((root / "source").glob(f"{data.file_id}_*.pptx"))
        if src_matches:
            kwargs["source_path"] = src_matches[0]

    if structure_view is not None:
        kwargs['book_structure'] = structure_view
    exporter = exporter_class()
    try:
        exporter.export(chunks, output_path, **kwargs)
        return ExportResponse(
            format=data.format,
            output_path=str(output_path),
            output_name=output_name,
        )
    except Exception as e:
        logger.exception("Export failed")
        raise HTTPException(status_code=500, detail=str(e))


# ─── Llama.cpp Installer ────────────────────────────────────

@api_router.post("/llamacpp/install")
async def install_llamacpp(data: LlamaCppInstallRequest):
    """Install or reinstall llama.cpp Python package."""
    from orchestration.llamacpp_installer import install as install_llama, CudaVariant

    try:
        variant = CudaVariant(data.variant)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid variant: {data.variant}. Use: cpu, cu121, cu124, cu126, rocm",
        )
    result = await install_llama(variant)
    if not result["success"]:
        raise HTTPException(status_code=500, detail=result["message"])
    return result


@api_router.get("/llamacpp/status")
async def llamacpp_status():
    from orchestration.llamacpp_installer import is_installed, get_version, CUDA_LABELS
    return {"installed": is_installed(), "version": get_version(),
            "variants": {v.value: lbl for v, lbl in CUDA_LABELS.items()}}


@api_router.post("/llamacpp/download-model")
async def download_llamacpp_model(data: dict):
    """Download a preset GGUF model from HuggingFace."""
    model_id = (data or {}).get("model_id", "").strip()
    if not model_id:
        raise HTTPException(status_code=400, detail="model_id required (qwen2.5-0.5b, qwen2.5-1.5b, qwen2.5-3b)")
    from orchestration.llamacpp_installer import download_model, PRESET_MODELS
    if model_id not in PRESET_MODELS:
        raise HTTPException(status_code=400, detail=f"Unknown model: {model_id}. Choose from: {', '.join(PRESET_MODELS.keys())}")
    result = await download_model(model_id)
    if not result["success"]:
        raise HTTPException(status_code=500, detail=result["message"])
    return result


@api_router.get("/llamacpp/models")
async def list_available_models():
    """List downloadable preset models and locally downloaded GGUF files."""
    from orchestration.llamacpp_installer import PRESET_MODELS, list_downloaded_models
    presets = {k: {"name": v["name"], "size_mb": v["size_mb"], "description": v["description"]} for k, v in PRESET_MODELS.items()}
    downloaded = list_downloaded_models()
    return {"models": presets, "downloaded": downloaded}


# ─── Global Config ───────────────────────────────────────────

@api_router.get("/config/global")
async def get_global_config():
    """Get global AI configuration (template for new projects / used when no project open)."""
    from orchestration.global_config import load_global_config
    return load_global_config().to_dict()


@api_router.put("/config/global")
async def update_global_config(data: dict):
    """Update global AI configuration."""
    from orchestration.global_config import save_global_config
    from director.ai_provider import AiConfig
    # Normalise through AiConfig so the stored shape is always consistent
    save_global_config(AiConfig.from_dict(data).to_dict())
    return {"updated": True}


# ─── Language List ───────────────────────────────────────────

@api_router.get("/languages")
async def list_languages():
    """Get list of supported target languages."""
    from orchestration.language_manager import get_language_list
    return {"languages": get_language_list()}

# ─── VietPhrase Dictionary ───────────────────────────────────


async def _ws_broadcast(app_msg: dict, app: FastAPI):
    """Broadcast a JSON message to all connected WebSocket clients."""
    import json
    connections: set = getattr(app.state, "ws_connections", set())
    for ws in list(connections):
        try:
            await ws.send_text(json.dumps(app_msg, ensure_ascii=False))
        except Exception:
            connections.discard(ws)


@api_router.get("/vietphrase/status")
async def vietphrase_status():
    """Get VietPhrase dictionary load status."""
    from local_engine.vietphrase import is_loaded, entry_count
    from local_engine.vietphrase.loader import _VP_FILE
    return {
        "loaded": is_loaded(),
        "file_exists": _VP_FILE.exists(),
        "file_size_mb": round(_VP_FILE.stat().st_size / 1_048_576, 1) if _VP_FILE.exists() else 0,
        "entry_count": entry_count() if is_loaded() else 0,
    }


async def _run_vietphrase_download(app: FastAPI):
    """Background download task that broadcasts progress via WS."""
    from local_engine.vietphrase.downloader import download_dicts
    from local_engine.vietphrase.loader import load

    async def ws_progress(pct: int):
        await _ws_broadcast({"type": "vietphrase:download_progress", "pct": pct}, app)

    success = await download_dicts(
        progress_cb=lambda p: asyncio.create_task(ws_progress(p))
    )
    if success:
        load(force=True)
    await _ws_broadcast(
        {"type": "vietphrase:download_done", "status": "success" if success else "failed"},
        app,
    )


@api_router.post("/vietphrase/download")
async def vietphrase_download(request: Request, background_tasks: BackgroundTasks):
    """Download VietPhrase dictionary in the background."""
    background_tasks.add_task(_run_vietphrase_download, request.app)
    return {"status": "started"}

# ─── Instant Translate ──────────────────────────────────────

from api.models import InstantTranslateRequest, InstantTranslateResponse, FastTranslateRequest, FastTranslateResponse


def _detect_lang(text: str) -> str:
    """Heuristic language detection — no library needed for CJK vs Latin."""
    cjk = sum(1 for c in text if '\u4e00' <= c <= '\u9fff' or '\u3040' <= c <= '\u30ff')
    if cjk / max(len(text), 1) > 0.3:
        kana = sum(1 for c in text if '\u3040' <= c <= '\u30ff')
        return "ja" if kana / max(cjk, 1) > 0.2 else "zh"
    return "en"


async def _google_translate(text: str, source_lang: str, target_lang: str) -> str | None:
    """Unofficial Google Translate endpoint — no API key needed."""
    try:
        import urllib.parse
        import httpx
        sl = source_lang if source_lang != "auto" else "auto"
        url = (
            "https://translate.googleapis.com/translate_a/single"
            f"?client=gtx&sl={sl}&tl={target_lang}&dt=t&q={urllib.parse.quote(text)}"
        )
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(url)
            data = r.json()
            return "".join(part[0] for part in data[0] if part[0])
    except Exception:
        return None

async def _ai_translate(text: str, source_lang: str, target_lang: str) -> str:
    """Minimal-context AI translation — no Director, no memory injection."""
    from director.ai_provider import create_provider
    from orchestration.global_config import load_global_config

    cfg = load_global_config()
    provider = create_provider(cfg)
    lang_names: dict[str, str] = {"vi": "Vietnamese", "en": "English", "ja": "Japanese", "zh": "Chinese"}
    lang_name = lang_names.get(target_lang, target_lang)
    prompt = f"Translate the following text to {lang_name}. Output only the translation, no explanation.\n\n{text}"
    result = await provider.generate(system_prompt="", user_prompt=prompt, max_tokens=1024)
    return result.strip()


async def _instant_translate_dispatch(
    text: str, source_lang: str, target_lang: str
) -> tuple[str, str]:
    """Pure MT route. Never calls AI.

    Backends allowed: vietphrase, google (nllb stub). If none can
    translate, returns (None, "") so the caller can raise a clear error.
    """
    # Detect language if "auto"
    if source_lang == "auto":
        source_lang = _detect_lang(text)

    # ZH => VI: VietPhrase first
    if source_lang in ("zh", "zh-hans", "zh-hant") and target_lang == "vi":
        try:
            from local_engine.vietphrase import translate as vp_translate, is_loaded
            if is_loaded():
                result = vp_translate(text)
                if result and result.strip():
                    return result, "vietphrase"
        except ImportError:
            pass

    # JA => VI: Google first (NLLB weak for Japanese)
    if source_lang == "ja":
        result = await _google_translate(text, source_lang, target_lang)
        if result:
            return result, "google"

    # NLLB stub (not implemented yet)
    # result = await _nllb_translate(text, source_lang, target_lang)
    # if result:
    #     return result, "nllb"

    # Google Translate fallback
    result = await _google_translate(text, source_lang, target_lang)
    if result:
        return result, "google"

    # No MT backend available — do NOT fall back to AI.
    return "", ""


@api_router.post("/instant-translate", response_model=InstantTranslateResponse)
async def instant_translate(req: InstantTranslateRequest):
    """Translate text instantly with pure MT only — no AI fallback."""
    import time
    t0 = time.monotonic()
    translation, backend = await _instant_translate_dispatch(
        req.text, req.source_lang, req.target_lang
    )
    if not translation:
        raise HTTPException(
            status_code=503,
            detail="Instant Translate has no MT backend available for this language pair.",
        )
    return InstantTranslateResponse(
        translation=translation,
        backend=backend,
        latency_ms=int((time.monotonic() - t0) * 1000),
    )


# ─── Fast Translate ──────────────────────────────────────────

_FAST_TRANSLATE_PROMPT = """\
You are a translator. Translate the following {source_lang} text to {target_lang}.
Output only the translation. Do not explain, do not add notes, do not skip any content.
Preserve formatting (line breaks, punctuation, paragraph structure).
"""


def _split_text(text: str, max_chars: int = 2000) -> list[str]:
    """Split by paragraph boundaries up to max_chars."""
    paragraphs = text.split("\n\n")
    chunks, current = [], ""
    for para in paragraphs:
        if len(current) + len(para) > max_chars and current:
            chunks.append(current.strip())
            current = para
        else:
            current = (current + "\n\n" + para).strip() if current else para
    if current:
        chunks.append(current.strip())
    return chunks or [text]


async def _get_mini_glossary(project_id: str, text: str, max_terms: int = 5) -> str:
    """Extract up to max_terms glossary entries relevant to the text."""
    try:
        from orchestration.project_manager import get_project_manager
        pm = await get_project_manager()
        project = await pm.get_project(project_id)
        if project is None:
            return ""
        from pathlib import Path
        path = Path(project["root_path"]) / "memory" / "glossary.md"
        if not path.exists():
            return ""
        content = path.read_text(encoding="utf-8")
        # Find lines where source term appears in text
        lines = [l for l in content.splitlines() if "|" in l and not l.startswith("|---")]
        hits = []
        for l in lines:
            cells = l.split("|")
            if len(cells) >= 3:
                for cell in cells[1:3]:
                    if cell.strip() in text:
                        hits.append(l)
                        break
        return "\n".join(hits[:max_terms])
    except Exception:
        return ""


async def _fast_translate_dispatch(
    text: str, source_lang: str, target_lang: str, project_id: str | None = None
) -> tuple[str, int, str]:
    """Bare AI translation — chunked, one-shot, up to 5 glossary hints."""
    from director.ai_provider import create_provider
    from orchestration.global_config import load_global_config

    cfg = load_global_config()
    provider = create_provider(cfg)

    # Language names for prompt
    lang_names: dict[str, str] = {"vi": "Vietnamese", "en": "English", "ja": "Japanese", "zh": "Chinese"}
    source_lang_name = lang_names.get(source_lang, source_lang)
    target_lang_name = lang_names.get(target_lang, target_lang)

    # Optional glossary hint
    glossary_hint = ""
    if project_id:
        glossary_hint = await _get_mini_glossary(project_id, text, max_terms=5)

    # Split text into chunks
    chunks = _split_text(text, max_chars=2000)

    results = []
    for chunk in chunks:
        prompt = _FAST_TRANSLATE_PROMPT.format(
            source_lang=source_lang_name,
            target_lang=target_lang_name,
        )
        if glossary_hint:
            prompt += f"\nTerm reference:\n{glossary_hint}\n"
        prompt += f"\n{chunk}"

        result = await provider.generate(system_prompt="", user_prompt=prompt, max_tokens=3000)
        results.append(result.strip())

    prov_cfg = getattr(provider, 'config', None)
    provider_name = prov_cfg.provider if prov_cfg is not None else "unknown"

    return "\n\n".join(results), len(chunks), provider_name


@api_router.post("/fast-translate", response_model=FastTranslateResponse)
@track_usage
async def fast_translate(req: FastTranslateRequest):
    """Translate text with bare AI — no Director, no memory injection, no humanizer."""
    import time
    t0 = time.monotonic()
    UsageMeter.set_context(role="translator")

    # Language detection if auto
    source_lang = req.source_lang
    if source_lang == "auto":
        source_lang = _detect_lang(req.text)

    translation, chunks_processed, provider_name = await _fast_translate_dispatch(
        req.text, source_lang, req.target_lang, req.project_id
    )

    return FastTranslateResponse(
        translation=translation,
        chunks_processed=chunks_processed,
        latency_ms=int((time.monotonic() - t0) * 1000),
        provider=provider_name,
    )


# ─── Local Engine ──────────────────────────────────────────

@api_router.get("/engine/hardware")
async def get_hardware():
    """Detect GPU hardware and report llama-cpp-python installation status."""
    from local_engine.gpu_installer import detect_hardware
    from local_engine import is_available
    import importlib.metadata

    version = None
    try:
        version = importlib.metadata.version("llama-cpp-python")
    except Exception:
        pass

    hw = detect_hardware()
    return {
        "llama_cpp_installed": is_available(),
        "llama_cpp_version": version,
        "gpu_backend": hw["gpu_backend"],
        "gpu_name": hw.get("gpu_name"),
        "cuda_version": hw.get("cuda_version"),
        "platform": hw.get("platform"),
    }


@api_router.post("/engine/install-gpu")
async def install_gpu_engine(request: Request, background_tasks: BackgroundTasks):
    """Detect GPU, run pip install with correct wheel/cmake flags, stream log via WS."""
    from local_engine.gpu_installer import detect_hardware, build_install_cmd, GpuBackend

    hw = detect_hardware()
    backend = hw["gpu_backend"]

    if backend == GpuBackend.NONE:
        return {"status": "unsupported", "message": "No supported GPU backend detected.", "hardware": hw}

    cmd = build_install_cmd(backend, hw.get("cuda_version"))
    if cmd is None:
        return {"status": "unsupported", "message": "Unsupported GPU backend.", "hardware": hw}

    background_tasks.add_task(_run_gpu_install, cmd, hw, request.app)
    return {"status": "started", "hardware": hw}


async def _run_gpu_install(cmd: list[str], hw: dict, app):
    """Run pip install as subprocess, streaming each line via WS."""
    import os

    env_overrides = {}
    real_cmd = []
    for part in cmd:
        if part.startswith("ENV:"):
            k, v = part[4:].split("=", 1)
            env_overrides[k] = v
        else:
            real_cmd.append(part)

    env = {**os.environ, **env_overrides}

    try:
        proc = await asyncio.create_subprocess_exec(
            *real_cmd, env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        async for line in proc.stdout:
            text = line.decode(errors="replace").rstrip()
            await _ws_broadcast({"type": "engine:install_log", "line": text}, app)
        await proc.wait()
        status = "success" if proc.returncode == 0 else "failed"
    except Exception as e:
        status = "failed"
        await _ws_broadcast({"type": "engine:install_log", "line": str(e)}, app)

    await _ws_broadcast({"type": "engine:install_done", "status": status, "hardware": hw}, app)


@api_router.get("/engine/updates")
async def get_engine_updates():
    """Check for llama-cpp-python PyPI updates and llama.cpp upstream releases."""
    from local_engine.version_checker import check_updates
    return await check_updates()


# ─── Instant Image OCR (Paste / Drop Screenshot) ─────────────

@api_router.get("/ocr/status")
async def ocr_status():
    """Report the active 3-tier OCR engine on this host."""
    from parser.ocr_engine import available_engine
    engine = await asyncio.to_thread(available_engine)
    return {"available": engine != "none", "engine": engine}


@api_router.post("/ocr/image")
async def ocr_image_endpoint(data: dict):
    """Run 3-tier OCR on a base64-encoded image (clipboard paste or drag-and-drop)."""
    import base64
    import tempfile
    import time
    from parser.ocr_engine import ocr_image

    raw_b64 = str((data or {}).get("image_base64") or "").strip()
    if not raw_b64:
        raise HTTPException(status_code=400, detail="image_base64 is required")

    ext = ".png"
    if raw_b64.startswith("data:"):
        header, _, payload = raw_b64.partition(",")
        raw_b64 = payload.strip()
        if "jpeg" in header or "jpg" in header:
            ext = ".jpg"
        elif "webp" in header:
            ext = ".webp"
        elif "bmp" in header:
            ext = ".bmp"
    else:
        fname = str((data or {}).get("filename") or "").lower()
        for candidate in (".jpg", ".jpeg", ".webp", ".bmp", ".png"):
            if fname.endswith(candidate):
                ext = candidate
                break

    try:
        img_bytes = base64.b64decode(raw_b64, validate=True)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid base64 image data: {e}") from e

    if not img_bytes:
        raise HTTPException(status_code=400, detail="Empty image payload")
    if len(img_bytes) > 15 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Image exceeds 15 MB limit")

    t0 = time.monotonic()
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
            tmp.write(img_bytes)
            tmp_path = Path(tmp.name)
        lines, engine = await asyncio.to_thread(ocr_image, tmp_path)
    except Exception as e:
        logger.exception("OCR image failed")
        raise HTTPException(status_code=500, detail=f"OCR failed: {e}") from e
    finally:
        if tmp_path and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass

    text = "\n".join(lines).strip()
    return {
        "text": text,
        "lines": lines,
        "engine": engine,
        "char_count": len(text),
        "latency_ms": int((time.monotonic() - t0) * 1000),
    }


# ─── Batch Folder Import / Export (1.2) ──────────────────────

_SKIP_FOLDER_NAMES = {".git", "node_modules", "__pycache__", ".venv", "venv", ".idea", ".vscode"}


@api_router.post("/projects/{project_id}/import-folder")
async def import_folder(project_id: str, data: dict):
    """Recursively import all supported files from a folder (or uploaded file list)
    and save a relative-path manifest so export-folder can mirror the tree."""
    import json
    from orchestration.project_manager import get_project_manager
    from orchestration.import_service import get_import_service, _PARSER_SPECS

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    root = Path(project["root_path"])
    manifest_path = root / "source" / "_folder_manifest.json"
    manifest: dict[str, str] = {}
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            manifest = {}

    importer = get_import_service()
    imported: list[dict] = []
    skipped: list[dict] = []
    total_chunks = 0

    files_payload = (data or {}).get("files")
    if isinstance(files_payload, list) and files_payload:
        for entry in files_payload:
            rel = str((entry or {}).get("relative_path") or (entry or {}).get("name") or "").replace("\\", "/").lstrip("/")
            content = (entry or {}).get("content")
            if not rel or content is None:
                continue
            ext = Path(rel).suffix.lower()
            if ext not in _PARSER_SPECS:
                skipped.append({"path": rel, "reason": f"unsupported extension {ext}"})
                continue
            try:
                res = await asyncio.to_thread(
                    importer.import_file,
                    None,
                    root,
                    Path(rel).name,
                    str(content),
                )
                fid = res["file_id"]
                manifest[fid] = rel
                n_chunks = int((res.get("chunks") or {}).get("total_chunks", 0))
                total_chunks += n_chunks
                imported.append({"file_id": fid, "relative_path": rel, "chunks": n_chunks, "format": res.get("format")})
            except Exception as e:
                skipped.append({"path": rel, "reason": str(e)})
    else:
        folder_raw = str((data or {}).get("folder_path") or "").strip()
        if not folder_raw:
            raise HTTPException(status_code=400, detail="folder_path or files list is required")
        folder = Path(folder_raw).resolve()
        if not folder.is_dir():
            raise HTTPException(status_code=400, detail=f"Folder not found: {folder}")
        recursive = bool((data or {}).get("recursive", True))
        iterator = folder.rglob("*") if recursive else folder.glob("*")
        candidates = sorted(p for p in iterator if p.is_file())
        for fp in candidates:
            if any(part in _SKIP_FOLDER_NAMES for part in fp.relative_to(folder).parts):
                continue
            rel = fp.relative_to(folder).as_posix()
            ext = fp.suffix.lower()
            if ext not in _PARSER_SPECS:
                skipped.append({"path": rel, "reason": f"unsupported extension {ext}"})
                continue
            try:
                res = await asyncio.to_thread(importer.import_file, fp, root)
                fid = res["file_id"]
                manifest[fid] = rel
                n_chunks = int((res.get("chunks") or {}).get("total_chunks", 0))
                total_chunks += n_chunks
                imported.append({"file_id": fid, "relative_path": rel, "chunks": n_chunks, "format": res.get("format")})
            except Exception as e:
                skipped.append({"path": rel, "reason": str(e)})

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "imported": imported,
        "skipped": skipped,
        "total_imported": len(imported),
        "total_chunks": total_chunks,
    }


@api_router.post("/projects/{project_id}/export-folder")
async def export_folder(project_id: str, data: dict):
    """Export all translated files in a project, mirroring their original relative folder structure."""
    import importlib
    import json
    from datetime import datetime
    from orchestration.project_manager import get_project_manager
    from _deps import ensure_optional

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    root = Path(project["root_path"])
    mode = str((data or {}).get("mode") or "translation_only")
    if mode not in {"translation_only", "bilingual"}:
        raise HTTPException(status_code=400, detail="Invalid export mode")
    target_fmt = str((data or {}).get("format") or "auto").lower().lstrip(".")

    out_dir_raw = str((data or {}).get("output_dir") or "").strip()
    if out_dir_raw:
        out_root = Path(out_dir_raw).resolve()
    else:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_root = root / "exports" / f"folder_{stamp}"
    out_root.mkdir(parents=True, exist_ok=True)

    manifest_path = root / "source" / "_folder_manifest.json"
    manifest: dict[str, str] = {}
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            manifest = {}

    exporter_specs: dict[str, tuple[str, str, str | None]] = {
        "epub": ("export.epub_exporter", "EpubExporter", "ebooklib"),
        "docx": ("export.docx_exporter", "DocxExporter", "docx"),
        "txt": ("export.txt_exporter", "TxtExporter", None),
        "md": ("export.markdown_exporter", "MarkdownExporter", None),
        "srt": ("export.srt_exporter", "SrtExporter", None),
        "ass": ("export.ass_exporter", "AssExporter", None),
        "vtt": ("export.vtt_exporter", "VttExporter", None),
        "csv": ("export.csv_exporter", "CsvExporter", None),
        "json": ("export.json_exporter", "JsonExporter", None),
        "po": ("export.po_exporter", "PoExporter", None),
        "html": ("export.html_exporter", "HtmlExporter", None),
        "rtf": ("export.rtf_exporter", "RtfExporter", None),
        "xlsx": ("export.xlsx_exporter", "XlsxExporter", "openpyxl"),
        "ods": ("export.ods_exporter", "OdsExporter", "odf"),
        "yaml": ("export.yaml_exporter", "YamlExporter", "yaml"),
        "yml": ("export.yaml_exporter", "YamlExporter", "yaml"),
        "xml": ("export.xml_exporter", "XmlExporter", None),
        "ini": ("export.ini_exporter", "IniExporter", None),
        "properties": ("export.ini_exporter", "IniExporter", None),
        "rpy": ("export.rpy_exporter", "RpyExporter", None),
        "pptx": ("export.pptx_exporter", "PptxExporter", None),
    }

    translated_dir = root / "translated"
    translated_files = sorted(translated_dir.glob("*_translated.json")) if translated_dir.exists() else []
    if not translated_files:
        raise HTTPException(status_code=404, detail="No translated files available to export")

    exported: list[dict] = []
    for tf in translated_files:
        file_id = tf.name[: -len("_translated.json")]
        raw = json.loads(tf.read_text(encoding="utf-8"))
        chunks = raw.get("chunks", raw) if isinstance(raw, dict) else raw
        if not chunks:
            continue

        rel = manifest.get(file_id) or f"{file_id}.txt"
        rel_path = Path(rel)
        # Guard against path traversal in manifest
        safe_parts = [p for p in rel_path.parts if p not in ("..", ".", "/", "\\")]
        rel_safe = Path(*safe_parts) if safe_parts else Path(f"{file_id}.txt")
        orig_ext = rel_safe.suffix.lower().lstrip(".")
        fmt = orig_ext if target_fmt == "auto" else target_fmt
        if fmt not in exporter_specs:
            fmt = "txt"

        dest = (out_root / rel_safe).with_suffix(f".{fmt}")
        dest.parent.mkdir(parents=True, exist_ok=True)

        module_name, class_name, dep = exporter_specs[fmt]
        if dep:
            ensure_optional(dep)
        exporter = getattr(importlib.import_module(module_name), class_name)()
        kwargs: dict = {"mode": mode}
        if fmt in ("epub", "docx", "md"):
            kwargs["title"] = rel_safe.stem
        if fmt == "epub":
            kwargs["language"] = project.get("target_lang") or "vi"
        if fmt == "pptx":
            src_matches = sorted((root / "source").glob(f"{file_id}_*.pptx"))
            if src_matches:
                kwargs["source_path"] = src_matches[0]
        await asyncio.to_thread(exporter.export, chunks, dest, **kwargs)
        exported.append({"file_id": file_id, "output_path": str(dest), "relative_path": dest.relative_to(out_root).as_posix(), "format": fmt})

    return {
        "exported_count": len(exported),
        "output_dir": str(out_root),
        "files": exported,
    }


# ─── 1-Click Local AI Auto-Detect (1.3) ──────────────────────

@api_router.get("/providers/discover-local")
async def discover_local_providers():
    """Probe local Ollama (:11434) and LM Studio (:1234) servers for ready models."""
    import httpx

    async def _probe_ollama() -> dict:
        try:
            async with httpx.AsyncClient(timeout=1.5) as client:
                r = await client.get("http://localhost:11434/api/tags")
                if r.status_code == 200:
                    models = [
                        {
                            "id": m.get("name", ""),
                            "size_gb": round(float(m.get("size", 0)) / (1024 ** 3), 1) if m.get("size") else None,
                        }
                        for m in (r.json().get("models") or [])
                        if isinstance(m, dict) and m.get("name")
                    ]
                    return {"running": True, "base_url": "http://localhost:11434/v1", "models": models}
        except Exception:
            pass
        return {"running": False, "base_url": "http://localhost:11434/v1", "models": []}

    async def _probe_lmstudio() -> dict:
        try:
            async with httpx.AsyncClient(timeout=1.5) as client:
                r = await client.get("http://localhost:1234/v1/models")
                if r.status_code == 200:
                    models = [
                        {"id": m.get("id", ""), "size_gb": None}
                        for m in (r.json().get("data") or [])
                        if isinstance(m, dict) and m.get("id")
                    ]
                    return {"running": True, "base_url": "http://localhost:1234/v1", "models": models}
        except Exception:
            pass
        return {"running": False, "base_url": "http://localhost:1234/v1", "models": []}

    ollama, lmstudio = await asyncio.gather(_probe_ollama(), _probe_lmstudio())
    return {
        "ollama": ollama,
        "lmstudio": lmstudio,
        "total_models": len(ollama["models"]) + len(lmstudio["models"]),
    }


# ─── Live Screen Region OCR & Translate (2.2) ────────────────

@api_router.post("/ocr/screen-region")
async def ocr_screen_region(data: dict):
    """Capture a screen bounding box (x, y, width, height), run 3-tier OCR,
    and optionally translate immediately (for Live Floating Overlay OCR)."""
    import tempfile
    import time
    from parser.ocr_engine import ocr_image

    try:
        x = int((data or {}).get("x", 0))
        y = int((data or {}).get("y", 0))
        w = int((data or {}).get("width", 0))
        h = int((data or {}).get("height", 0))
    except (TypeError, ValueError) as e:
        raise HTTPException(status_code=400, detail=f"Invalid screen region coordinates: {e}") from e

    if w < 10 or h < 10:
        raise HTTPException(status_code=400, detail="Region width and height must be >= 10 pixels")

    t0 = time.monotonic()
    tmp_path: Path | None = None
    try:
        from PIL import ImageGrab
        img = await asyncio.to_thread(ImageGrab.grab, bbox=(x, y, x + w, y + h))
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            tmp_path = Path(tmp.name)
        await asyncio.to_thread(img.save, str(tmp_path))
        lines, engine = await asyncio.to_thread(ocr_image, tmp_path)
    except Exception as e:
        logger.exception("Screen region OCR failed")
        raise HTTPException(status_code=500, detail=f"Screen capture/OCR failed: {e}") from e
    finally:
        if tmp_path and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass

    text = "\n".join(lines).strip()
    translation = ""
    translate_backend = ""
    if text and bool((data or {}).get("translate", True)):
        mode = str((data or {}).get("mode") or "instant")
        src_lang = str((data or {}).get("source_lang") or "auto")
        tgt_lang = str((data or {}).get("target_lang") or "vi")
        if mode == "fast":
            translation, _, translate_backend = await _fast_translate_dispatch(text, src_lang, tgt_lang)
        else:
            translation, translate_backend = await _instant_translate_dispatch(text, src_lang, tgt_lang)

    return {
        "text": text,
        "translation": translation,
        "ocr_engine": engine,
        "translate_backend": translate_backend,
        "latency_ms": int((time.monotonic() - t0) * 1000),
    }


# ─── Video / Audio Whisper ASR -> SRT Import (2.3) ───────────

@api_router.post("/projects/{project_id}/transcribe-media")
async def transcribe_media_endpoint(project_id: str, data: dict):
    """Transcribe a local video/audio file to SRT via Whisper (local faster-whisper or API)
    and import the resulting SRT directly into the project."""
    from orchestration.project_manager import get_project_manager
    from orchestration.import_service import get_import_service
    from orchestration.global_config import load_global_config
    from parser.media_transcriber import transcribe_media_to_srt

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    file_path = str((data or {}).get("file_path") or "").strip()
    if not file_path:
        raise HTTPException(status_code=400, detail="file_path is required")

    backend = str((data or {}).get("backend") or "auto")
    language = str((data or {}).get("language") or "auto")
    api_base_url = str((data or {}).get("api_base_url") or "").strip()
    api_key = str((data or {}).get("api_key") or "").strip()
    api_model = str((data or {}).get("api_model") or "whisper-1").strip()

    if not api_base_url and not api_key:
        cfg = load_global_config()
        rc = cfg.get_role_config("translator")
        if rc.provider in ("openai", "groq", "custom") and rc.api_key:
            api_base_url = rc.base_url
            api_key = rc.api_key
            if rc.provider == "groq" and api_model == "whisper-1":
                api_model = "whisper-large-v3-turbo"

    try:
        srt_text, used_backend = await transcribe_media_to_srt(
            media_path=file_path,
            backend=backend,
            language=language,
            api_base_url=api_base_url,
            api_key=api_key,
            api_model=api_model,
        )
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    except Exception as e:
        logger.exception("Media transcription failed")
        raise HTTPException(status_code=500, detail=f"Transcription failed: {e}") from e

    if not srt_text.strip():
        raise HTTPException(status_code=422, detail="No speech detected in media file")

    import base64
    srt_name = f"{Path(file_path).stem}.srt"
    srt_b64 = base64.b64encode(srt_text.encode("utf-8")).decode("ascii")
    importer = get_import_service()
    result = await asyncio.to_thread(
        importer.import_file,
        None,
        project["root_path"],
        srt_name,
        srt_b64,
    )
    return {**result, "asr_backend": used_backend}


# ─── Glossary Import / Export (CSV / TSV / JSON) (2A) ────────

@api_router.get("/projects/{project_id}/dictionary/export")
async def export_glossary_endpoint(project_id: str, format: str = Query("csv")):
    """Export project dictionary as CSV, TSV, or JSON for sharing across projects."""
    import csv
    import io
    import json
    from orchestration.project_manager import get_project_manager
    from memory import DictionaryManager

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    dm = DictionaryManager(Path(project["root_path"]), target_lang=project.get("target_lang") or "vi")
    entries = list(dm.get_all().values())
    fmt = format.lower().strip()

    if fmt == "json":
        rows = [
            {
                "source": e.get("source", ""),
                "target": e.get("target", ""),
                "category": e.get("category", "general"),
                "locked": bool(e.get("locked", False)),
            }
            for e in entries
        ]
        return {"format": "json", "count": len(rows), "content": json.dumps(rows, ensure_ascii=False, indent=2)}

    if fmt in ("csv", "tsv"):
        buf = io.StringIO()
        writer = csv.writer(buf, delimiter="\t" if fmt == "tsv" else ",")
        writer.writerow(["source", "target", "category", "locked"])
        for e in entries:
            writer.writerow([
                e.get("source", ""),
                e.get("target", ""),
                e.get("category", "general"),
                "true" if e.get("locked") else "false",
            ])
        return {"format": fmt, "count": len(entries), "content": buf.getvalue()}

    raise HTTPException(status_code=400, detail="Unsupported format. Use csv, tsv, or json.")


@api_router.post("/projects/{project_id}/dictionary/import")
async def import_glossary_endpoint(project_id: str, data: dict):
    """Import glossary terms from CSV, TSV, or JSON into the project's dictionary."""
    import csv
    import io
    import json
    from orchestration.project_manager import get_project_manager
    from memory import DictionaryManager, VersionTracker

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    content = str((data or {}).get("content") or "").strip()
    if not content:
        raise HTTPException(status_code=400, detail="content is required")

    fmt = str((data or {}).get("format") or "auto").lower().strip()
    lock_default = bool((data or {}).get("lock_imported", True))

    parsed: list[tuple[str, str, str, bool]] = []
    if fmt == "json" or (fmt == "auto" and content.startswith(("[", "{"))):
        try:
            raw = json.loads(content)
            if isinstance(raw, dict):
                raw = list(raw.values()) if all(isinstance(v, dict) for v in raw.values()) else [
                    {"source": k, "target": v} for k, v in raw.items()
                ]
            for row in raw:
                if not isinstance(row, dict):
                    continue
                src = str(row.get("source") or row.get("term") or row.get("src") or "").strip()
                tgt = str(row.get("target") or row.get("translation") or row.get("dst") or "").strip()
                cat = str(row.get("category") or "general").strip() or "general"
                locked = bool(row.get("locked", lock_default))
                if src and tgt:
                    parsed.append((src, tgt, cat, locked))
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Invalid JSON glossary: {e}") from e
    else:
        delim = "\t" if fmt == "tsv" or ("\t" in content.splitlines()[0] and "," not in content.splitlines()[0]) else ","
        reader = csv.reader(io.StringIO(content), delimiter=delim)
        for idx, row in enumerate(reader):
            if len(row) < 2:
                continue
            src = row[0].strip()
            tgt = row[1].strip()
            if idx == 0 and src.lower() in ("source", "src", "term", "original"):
                continue
            cat = row[2].strip() if len(row) >= 3 and row[2].strip() else "general"
            locked = row[3].strip().lower() in ("1", "true", "yes") if len(row) >= 4 and row[3].strip() else lock_default
            if src and tgt:
                parsed.append((src, tgt, cat, locked))

    root = Path(project["root_path"])
    dm = DictionaryManager(root, target_lang=project.get("target_lang") or "vi")
    added = 0
    updated = 0
    for src, tgt, cat, locked in parsed:
        existing = dm.find_term(src)
        if existing:
            dm.update_entry(existing["id"], target=tgt, category=cat, locked=locked)
            updated += 1
        else:
            dm.add_entry(source=src, target=tgt, category=cat, locked=locked)
            added += 1

    if added or updated:
        VersionTracker(root).increment("dictionary")

    return {"added": added, "updated": updated, "total_parsed": len(parsed)}
