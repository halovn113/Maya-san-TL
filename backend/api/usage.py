"""
Usage & Cost API endpoints.

Mount in router.py under /api prefix.
"""

import logging
from fastapi import APIRouter, HTTPException

from usage.meter import UsageMeter
from usage.pricing import (
    PRICING,
    cost as pricing_cost,
    set_user_overrides,
    get_user_overrides,
)

logger = logging.getLogger("novelflow.api.usage")
router = APIRouter(prefix="/usage", tags=["usage"])


# ─── Helpers ─────────────────────────────────────────────────


async def _resolve_names(project_id: str | None = None) -> tuple[dict[str, str], dict[str, str]]:
    """Resolve project_id → name and file_id → original filename for usage display."""
    project_names: dict[str, str] = {}
    file_names: dict[str, str] = {}
    try:
        from pathlib import Path
        from orchestration.project_manager import get_project_manager
        pm = await get_project_manager()
        projects = await pm.list_projects()
        for p in projects:
            pid = p.get("id", "")
            if pid:
                project_names[pid] = p.get("name", pid)
            if project_id and pid != project_id:
                continue
            root = p.get("root_path", "")
            if not root:
                continue
            src_dir = Path(root) / "source"
            if src_dir.is_dir():
                for f in src_dir.iterdir():
                    if not f.is_file() or f.name.endswith("_chunks.json") or f.name.startswith("_"):
                        continue
                    parts = f.name.split("_", 1)
                    if len(parts) == 2 and parts[0]:
                        file_names[parts[0]] = parts[1]
    except Exception:
        pass
    return project_names, file_names


# ─── Summary ─────────────────────────────────────────────────


@router.get("/summary")
async def get_usage_summary(project_id: str = ""):
    """Get aggregated usage summary for a project or globally."""
    pid = project_id.strip() or None
    from usage.runtime import summary as processing_summary
    project_names, file_names = await _resolve_names(pid)
    return {
        **UsageMeter.summary(project_id=pid),
        "timing": processing_summary(project_id=pid),
        "project_names": project_names,
        "file_names": file_names,
    }


# ─── History ─────────────────────────────────────────────────


@router.get("/history")
async def get_usage_history(limit: int = 100, project_id: str = ""):
    """Get recent usage events, newest first."""
    pid = project_id.strip() or None
    project_names, file_names = await _resolve_names(pid)
    events = UsageMeter.history(limit=limit, project_id=pid)
    for ev in events:
        epid = ev.get("project_id", "")
        efid = ev.get("file_id", "")
        ev["project_name"] = project_names.get(epid, epid) if epid else ""
        ev["file_name"] = file_names.get(efid, efid) if efid else ""
    return {"events": events}


# ─── Reset ───────────────────────────────────────────────────


@router.delete("")
async def reset_usage(project_id: str = ""):
    """Reset usage data for a project or globally."""
    pid = project_id.strip() or None
    removed = UsageMeter.reset(project_id=pid)
    return {"removed": removed, "project_id": pid or "global"}


# ─── Pricing ─────────────────────────────────────────────────


@router.get("/pricing")
async def get_pricing():
    """Get default pricing + user overrides."""
    default = PRICING.copy()
    overrides = get_user_overrides()
    effective = dict(default)
    effective.update(overrides)
    return {
        "default": default,
        "overrides": overrides,
        "effective": effective,
    }


@router.post("/pricing/refresh")
async def refresh_pricing():
    """Force-refresh the auto pricing table from the LiteLLM community source."""
    from usage.pricing import refresh_fetched_prices
    n = await refresh_fetched_prices(force=True)
    return {"models": n}


@router.put("/pricing")
async def update_pricing(data: dict):
    """Set user pricing overrides.

    Body: { overrides: { "model": {"in": 0.5, "out": 1.0, "cache": 0.1} } }
    """
    overrides = data.get("overrides", {})
    if not isinstance(overrides, dict):
        raise HTTPException(status_code=400, detail="overrides must be a dict")

    validated = {}
    for model_key, rates in overrides.items():
        if not isinstance(rates, dict):
            continue
        validated[model_key] = {
            "in": float(rates.get("in", 0)),
            "out": float(rates.get("out", 0)),
            "cache": float(rates.get("cache", 0)),
        }
    set_user_overrides(validated)

    # Persist to global config
    try:
        from orchestration.global_config import load_global_config, save_global_config
        cfg = load_global_config()
        if hasattr(cfg, 'to_dict') and callable(cfg.to_dict):
            d = cfg.to_dict()
        else:
            d = cfg if isinstance(cfg, dict) else {}
        d["pricing_overrides"] = validated
        save_global_config(d)
    except Exception as e:
        logger.warning("Failed to persist pricing overrides: %s", e)

    return {"updated": True, "overrides": validated}
