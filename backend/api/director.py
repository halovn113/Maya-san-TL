"""
Director endpoints - AI analysis and configuration.

v0.2 Note: Director in v0.2 is "delta only" - no full analysis.
Bootstrap is the initial analysis, Director Delta updates after each chunk.
"""

import asyncio
import json
import logging
import time
from usage.meter import UsageMeter, track_usage
from usage.runtime import processing_scope
from pathlib import Path
from fastapi import APIRouter, HTTPException

from api.models import DirectorAnalyzeRequest, DirectorStatusResponse, AiConfigUpdate

logger = logging.getLogger("novelflow.api.director")
router = APIRouter(prefix="", tags=["director"])

# In-memory orchestrator registry
_orchestrators: dict[str, "DirectorOrchestrator"] = {}


def _get_orchestrator(project: dict) -> "DirectorOrchestrator":
    """Get or create a DirectorOrchestrator for a project."""
    from director.orchestrator import DirectorOrchestrator
    from orchestration.global_config import load_project_config

    project_id = project["id"]
    ai_config = load_project_config(Path(project["root_path"]))
    cached = _orchestrators.get(project_id)
    if cached is None or cached.config.to_dict() != ai_config.to_dict():
        _orchestrators[project_id] = DirectorOrchestrator(
            project_root=Path(project["root_path"]),
            ai_config=ai_config,
            target_lang=project.get("target_lang", "vi"),
        )
    return _orchestrators[project_id]


@router.get("/projects/{project_id}/director/status", response_model=DirectorStatusResponse)
async def director_status(project_id: str):
    """Check Director AI connection status."""
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    orchestrator = _get_orchestrator(project)
    connected = await orchestrator.check_connection()

    return DirectorStatusResponse(
        connected=connected,
        provider=orchestrator.config.provider,
        model=orchestrator.config.model,
        status="ready" if connected else "disconnected",
    )


@router.get("/projects/{project_id}/director/config")
async def get_ai_config(project_id: str):
    """Get current AI configuration for a project (plus whether it overrides global)."""
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    from orchestration.global_config import load_project_config
    root = Path(project["root_path"])
    is_override = False
    cfg_path = root / "config.json"
    if cfg_path.exists():
        try:
            raw = json.loads(cfg_path.read_text(encoding="utf-8"))
            is_override = bool(isinstance(raw.get("ai"), dict) and raw["ai"])
        except Exception:
            pass
    out = load_project_config(root).to_dict()
    out["is_override"] = is_override
    return out


@router.put("/projects/{project_id}/director/config")
async def update_ai_config(project_id: str, data: AiConfigUpdate):
    """Update AI configuration for a project."""
    from orchestration.project_manager import get_project_manager
    from director.ai_provider import AiConfig

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    config_path = Path(project["root_path"]) / "config.json"
    config_data = {}
    if config_path.exists():
        try:
            config_data = json.loads(config_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    ai_config = AiConfig.from_dict(data.model_dump(exclude_none=True))
    config_data["ai"] = ai_config.to_dict()
    config_path.write_text(json.dumps(config_data, ensure_ascii=False, indent=2), encoding="utf-8")

    # Invalidate cached orchestrator
    if project_id in _orchestrators:
        del _orchestrators[project_id]

    return {"updated": True, "is_override": True}


@router.delete("/projects/{project_id}/director/config")
async def reset_ai_config(project_id: str):
    """Clear per-project AI override so the project falls back to global AI config."""
    from orchestration.project_manager import get_project_manager

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    config_path = Path(project["root_path"]) / "config.json"
    if config_path.exists():
        try:
            config_data = json.loads(config_path.read_text(encoding="utf-8"))
            if "ai" in config_data:
                del config_data["ai"]
                config_path.write_text(json.dumps(config_data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as e:
            logger.warning("Failed to clear project AI override: %s", e)

    if project_id in _orchestrators:
        del _orchestrators[project_id]

    return {"reset": True, "is_override": False}


@router.post("/ai/models")
async def fetch_provider_models(data: dict):
    """Stateless model discovery — works with or without an open project."""
    from director.ai_provider import RoleConfig, create_provider_from_role
    try:
        rc = RoleConfig.from_dict({
            "provider": (data or {}).get("provider", "ollama"),
            "model": (data or {}).get("model", ""),
            "base_url": (data or {}).get("base_url", ""),
            "api_key": (data or {}).get("api_key", ""),
            "api_format": (data or {}).get("api_format", "openai"),
            "api_version": (data or {}).get("api_version", ""),
        })
        provider = create_provider_from_role(rc)
        try:
            models = await provider.list_models()
            return {"models": models if models else []}
        finally:
            await provider.close()
    except Exception as e:
        return {"models": [], "error": str(e)}


@router.get("/projects/{project_id}/director/models")
async def list_available_models(project_id: str):
    """Fetch available models from the configured AI provider."""
    from orchestration.project_manager import get_project_manager
    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    orchestrator = _get_orchestrator(project)
    try:
        models = await orchestrator.provider.list_models()
        return {"models": models if models else []}
    except Exception as e:
        return {"models": [], "error": str(e)}


@router.post("/projects/{project_id}/director/analyze")
@track_usage
async def director_analyze(project_id: str, data: DirectorAnalyzeRequest):
    """
    Run Director AI analysis on imported chunks (non-blocking).

    v0.2 Note: This is the legacy full analysis. In v0.2, use bootstrap + delta updates.
    This endpoint kept for backward compatibility.
    """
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
        raise HTTPException(status_code=400, detail="No chunks to analyze")

    orchestrator = _get_orchestrator(project)
    if not await orchestrator.check_connection():
        raise HTTPException(status_code=503, detail="AI backend not reachable")

    task_id = _create_task_id()
    _task_status[task_id] = {"status": "running", "progress": 0, "total": len(chunks), "phase": "analyzing", "step": "", "results": []}

    async def run_analysis():
        UsageMeter.set_context(role="director")
        try:
            results = []
            had_errors = False
            for i, chunk in enumerate(chunks):
                try:
                    _task_status[task_id]["step"] = f"Analyzing chunk {i + 1}/{len(chunks)}"
                    result = await orchestrator.analyze_chunk(chunk, i, len(chunks))
                    chunk_result = {
                        "chunk_index": i,
                        "glossary_new": len(result["glossary_new"]),
                        "chars_new": len(result["characters_new"]),
                    }
                    if result.get("errors"):
                        had_errors = True
                        chunk_result["error"] = "; ".join(result["errors"][:3])
                    results.append(chunk_result)
                except Exception as e:
                    had_errors = True
                    results.append({"chunk_index": i, "error": str(e)})
                _task_status[task_id]["progress"] = i + 1
                _task_status[task_id]["results"] = results
            _task_status[task_id]["step"] = "Finalizing memory files"
            final = await orchestrator.finalize()
            # Sync wiki entries → memory markdown so the World tab shows data
            try:
                from api.translation import _sync_knowledge_to_memory
                _sync_knowledge_to_memory(Path(project["root_path"]))
            except Exception as se:
                logger.warning(f"Bootstrap memory sync skipped: {se}")
            final_errors = final.get("errors", [])
            has_useful_output = (
                final.get("glossary_terms", 0) > 0 or
                final.get("characters", 0) > 0
            )
            if final_errors and not has_useful_output:
                _task_status[task_id]["status"] = "failed"
                _task_status[task_id]["error"] = "; ".join(final_errors[:3])
            else:
                _task_status[task_id]["status"] = "completed"
                if had_errors or final_errors:
                    _task_status[task_id]["warning"] = "; ".join(final_errors[:3]) if final_errors else "Analysis completed with partial errors"
            _task_status[task_id]["final"] = final
        except Exception as e:
            _task_status[task_id]["status"] = "failed"
            _task_status[task_id]["error"] = str(e)

    async def timed_analysis():
        async with processing_scope(project_id, data.file_id, "director_analysis"):
            await run_analysis()
    asyncio.create_task(timed_analysis())
    return {"task_id": task_id, "status": "started", "total_chunks": len(chunks)}


@router.post("/projects/{project_id}/director/bootstrap")
@track_usage
async def director_bootstrap(project_id: str, data: dict):
    """
    Run bootstrap analysis on source text.

    v0.2 new endpoint - replaces full analysis for initial knowledge generation.
    """
    from orchestration.project_manager import get_project_manager
    from director.bootstrap import BootstrapAnalyzer

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    source_text = data.get("source_text", "")
    if not source_text:
        raise HTTPException(status_code=400, detail="source_text required")

    from orchestration.global_config import load_project_config
    ai_config = load_project_config(Path(project["root_path"]))

    target_lang = project.get("target_lang", "vi")
    bootstrap = BootstrapAnalyzer(
        project_root=Path(project["root_path"]),
        ai_config=ai_config,
        target_lang=target_lang,
        source_lang=project.get("source_lang", ""),
    )

    task_id = _create_task_id()
    _task_status[task_id] = {"status": "running", "phase": "bootstrap", "step": "Running bootstrap analysis"}

    async def run_bootstrap():
        try:
            # Attribute token usage from this director run to the project.
            from usage.meter import UsageMeter
            UsageMeter.set_context(project_id=project_id, role="director")
            result = await bootstrap.run(
                source_text,
                on_progress=lambda step: _task_status[task_id].update(step=step),
            )
            _task_status[task_id]["status"] = "completed"
            _task_status[task_id]["result"] = {
                "dictionary_count": result.dictionary_count,
                "character_count": result.character_count,
                "location_count": result.location_count,
                "faction_count": result.faction_count,
                "style": result.style,
            }
        except Exception as e:
            _task_status[task_id]["status"] = "failed"
            _task_status[task_id]["error"] = str(e)
        finally:
            await bootstrap.close()

    async def timed_bootstrap():
        async with processing_scope(project_id, "", "director_bootstrap"):
            await run_bootstrap()
    asyncio.create_task(timed_bootstrap())
    return {"task_id": task_id, "status": "started"}


# ─── Providers & Global Config ───────────────────────────────

@router.get("/providers")
async def list_providers():
    """Return available AI provider presets for the settings UI."""
    from director.ai_provider import get_provider_presets
    presets = get_provider_presets()
    providers = [
        {
            "id": pid,
            "label": p.get("label", pid),
            "base_url": p.get("base_url", ""),
            "default_model": p.get("default_model", ""),
            "requires_key": p.get("requires_key", False),
            "type": p.get("type", "cloud"),
        }
        for pid, p in presets.items()
    ]
    return {"providers": providers}


@router.post("/ai/test-translate")
@track_usage
async def test_ai_translate(body: dict):
    """Test translation with the given AI config (no project required).

    Sends one fixed short sentence and returns the output + latency.
    Never returns the API key. Callers must not log the key.
    """
    from director.ai_provider import AiConfig
    from translator.translator_ai import TranslatorAI

    config = body.get("config") or {}
    text = (body.get("text") or "").strip() or "Hello, how are you today?"
    source_lang = body.get("source_lang") or "en"
    target_lang = body.get("target_lang") or "vi"

    if not config:
        raise HTTPException(status_code=400, detail="config is required")

    ai_config = AiConfig.from_dict(config)
    role = ai_config.get_role_config("translator")
    started = time.time()
    translator = TranslatorAI(ai_config=ai_config)
    try:
        result = await translator.translate(
            text,
            target_lang=target_lang,
            context="",
            glossary="",
            characters="",
            source_lang=source_lang,
        )
        latency_ms = int((time.time() - started) * 1000)
        return {
            "ok": True,
            "output": result.get("translation", ""),
            "latency_ms": latency_ms,
            "provider": role.provider,
            "model": role.model,
        }
    except Exception as e:
        latency_ms = int((time.time() - started) * 1000)
        return {
            "ok": False,
            "output": "",
            "latency_ms": latency_ms,
            "provider": role.provider,
            "model": role.model,
            "error": str(e),
        }
    finally:
        await translator.close()


@router.post("/ai/test-config")
async def test_ai_config(config: dict):
    """Test an AI configuration (no project required). Returns connection status."""
    from director.ai_provider import AiConfig, create_provider
    ai_config = AiConfig.from_dict(config)
    provider = create_provider(ai_config)
    role = ai_config.get_role_config("director")
    try:
        connected = await provider.check_connection()
    except Exception:
        connected = False
    finally:
        try:
            await provider.close()
        except Exception:
            pass
    return {
        "connected": connected,
        "provider": role.provider,
        "model": role.model,
        "status": "ready" if connected else "disconnected",
    }


# Global AI config lives at /config/global (router.py). Do not duplicate it here.


# ─── Helpers ─────────────────────────────────────────────────

_task_status: dict[str, dict] = {}


def _create_task_id() -> str:
    import uuid
    return str(uuid.uuid4())[:8]