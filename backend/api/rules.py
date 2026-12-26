"""
Rules API Router — CRUD + preview + draft for custom translation rules.
"""

import logging
from pathlib import Path
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

logger = logging.getLogger("novelflow.api.rules")

router = APIRouter()


class RuleCreate(BaseModel):
    name: str
    custom_instructions: str = ""
    toggles: dict = {}
    role: str = "translator"
    scope: str = "project"


class RuleUpdate(BaseModel):
    name: str | None = None
    custom_instructions: str | None = None
    toggles: dict | None = None
    role: str | None = None
    scope: str | None = None


class RuleDraftRequest(BaseModel):
    description: str


class RulePreviewRequest(BaseModel):
    rule_id: str | None = None
    rule: dict | None = None


def _get_rule_manager(project_id: str):
    from orchestration.project_manager import get_project_manager
    import asyncio

    async def _load():
        pm = await get_project_manager()
        project = await pm.get_project(project_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
        from memory.rules import RuleManager
        return RuleManager(Path(project["root_path"]))

    return _load


@router.get("/projects/{project_id}/rules")
async def list_rules(project_id: str):
    """List all custom rules for a project."""
    pm_loader = _get_rule_manager(project_id)
    rm = await pm_loader()
    rules = rm.list_all()
    return {"rules": rules}


@router.post("/projects/{project_id}/rules")
async def create_rule(project_id: str, data: RuleCreate):
    """Create a new custom rule."""
    pm_loader = _get_rule_manager(project_id)
    rm = await pm_loader()
    rule = rm.add(
        name=data.name,
        custom_instructions=data.custom_instructions,
        toggles=data.toggles,
        role=data.role,
        scope=data.scope,
    )
    return {"rule": rule}


@router.put("/projects/{project_id}/rules/{rule_id}")
async def update_rule(project_id: str, rule_id: str, data: RuleUpdate):
    """Update an existing rule."""
    pm_loader = _get_rule_manager(project_id)
    rm = await pm_loader()
    kwargs = {k: v for k, v in data.model_dump().items() if v is not None}
    rule = rm.update(rule_id, **kwargs)
    if not rule:
        raise HTTPException(status_code=404, detail="Rule not found")
    return {"rule": rule}


@router.delete("/projects/{project_id}/rules/{rule_id}")
async def delete_rule(project_id: str, rule_id: str):
    """Delete a rule."""
    pm_loader = _get_rule_manager(project_id)
    rm = await pm_loader()
    removed = rm.delete(rule_id)
    if not removed:
        raise HTTPException(status_code=404, detail="Rule not found")
    return {"deleted": rule_id}


@router.post("/projects/{project_id}/rules/{rule_id}/duplicate")
async def duplicate_rule(project_id: str, rule_id: str):
    """Duplicate a rule."""
    pm_loader = _get_rule_manager(project_id)
    rm = await pm_loader()
    new_rule = rm.duplicate(rule_id)
    if not new_rule:
        raise HTTPException(status_code=404, detail="Rule not found")
    return {"rule": new_rule}


@router.post("/projects/{project_id}/rules/preview")
async def preview_rule(project_id: str, data: RulePreviewRequest):
    """Preview the final prompt for a rule.

    Uses the actual code path to build the prompt — no manual assembly.
    """
    pm_loader = _get_rule_manager(project_id)
    rm = await pm_loader()

    if data.rule_id:
        rule = rm.get(data.rule_id)
        if not rule:
            raise HTTPException(status_code=404, detail="Rule not found")
    elif data.rule:
        rule = data.rule
    else:
        raise HTTPException(status_code=400, detail="Provide rule_id or rule")

    custom_rule = rm.compile(rule)

    # Build a sample prompt using the actual builders (static system + user block)
    from translator.translator_ai import _build_system_prompt, _build_user_block
    sample_prompt = _build_system_prompt(
        target_lang="Vietnamese (Tieng Viet)",
        genre="",
        honorific_rule="preserve as-is",
        name_rule="preserve original order",
        style_guide="(sample style)",
        custom_rule=custom_rule or "(none)",
    ) + "\n\n--- USER MESSAGE ---\n\n" + _build_user_block(
        context="(sample context for preview)",
        glossary="(sample glossary)",
        characters="(sample characters)",
    )
    return {"prompt": sample_prompt, "custom_rule": custom_rule}


@router.post("/projects/{project_id}/rules/draft")
async def draft_rule(project_id: str, data: RuleDraftRequest):
    """AI-assisted: generate custom_instructions from natural language description.

    Returns a draft rule for the user to review/edit before saving.
    Does NOT auto-save — user must call create_rule after reviewing.
    """
    from orchestration.project_manager import get_project_manager
    from director.ai_provider import create_provider_from_role, AiConfig
    from orchestration.global_config import load_global_config

    pm = await get_project_manager()
    project = await pm.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Use director role to draft
    from pathlib import Path as P
    config_path = P(project["root_path"]) / "config.json"
    ai_config = load_global_config()
    if config_path.exists():
        import json
        pcfg = json.loads(config_path.read_text(encoding="utf-8"))
        ai_cfg = pcfg.get("ai")
        if ai_cfg:
            from director.ai_provider import AiConfig as AC
            ai_config = AC.from_dict(ai_cfg)

    provider = create_provider_from_role(ai_config.get_role_config("director"))

    system = (
        "You are a translation assistant. The user wants to create a custom translation rule. "
        "Given their description in natural language, produce a JSON object with: "
        '{"custom_instructions": "concise rule text for the translator", '
        '"toggles": {"formality": "casual|neutral|formal", "honorific": "keep|localize", '
        '"prose": "literal|balanced|liberal", "forbidden": ["word1","word2"]}}. '
        "Output ONLY valid JSON, no markdown."
    )

    result = await provider.generate(
        system_prompt=system,
        user_prompt=data.description,
        temperature=0.3,
        # High on purpose: DeepSeek V4 (thinking on) spends the budget on its
        # reasoning trace first; at 500 the content came back empty → draft failed.
        max_tokens=4000,
    )

    import json
    import re
    # Strip thinking tags
    result = re.sub(r"<think>.*?</think>", "", result, flags=re.DOTALL | re.IGNORECASE).strip()
    # Strip markdown code blocks
    result = re.sub(r"^```(?:json)?\s*", "", result, flags=re.IGNORECASE)
    result = re.sub(r"\s*```$", "", result)

    try:
        draft = json.loads(result)
    except json.JSONDecodeError:
        draft = {
            "custom_instructions": data.description,
            "toggles": {},
        }

    # Ensure required structure
    draft.setdefault("name", data.description[:60])
    draft.setdefault("custom_instructions", data.description)
    draft.setdefault("toggles", {})

    return {"draft": draft}
