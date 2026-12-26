"""
Global AI config — stored in backend/data/ai_config.json
Used when no project is open or as template for new projects.
"""

import json
import logging
from pathlib import Path

from director.ai_provider import AiConfig

logger = logging.getLogger("novelflow.global_config")

CONFIG_PATH = Path(__file__).resolve().parent.parent / "data" / "ai_config.json"


def _coerce_numeric_fields(data: dict) -> dict:
    """Coerce stringified numeric fields (e.g. '0.3', '4096') saved by older UI forms."""
    out = dict(data)
    if isinstance(out.get("temperature"), str):
        try:
            out["temperature"] = float(out["temperature"])
        except ValueError:
            out.pop("temperature", None)
    if isinstance(out.get("max_tokens"), str):
        try:
            out["max_tokens"] = int(float(out["max_tokens"]))
        except ValueError:
            out.pop("max_tokens", None)
    for role in ("director", "translator", "assistant"):
        if isinstance(out.get(role), dict):
            out[role] = _coerce_numeric_fields(out[role])
    return out


def load_global_config(*, strict: bool = False) -> AiConfig:
    """Load global AI config, or return defaults."""
    if CONFIG_PATH.exists():
        try:
            data = _coerce_numeric_fields(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
            return AiConfig.from_dict(data)
        except Exception as e:
            if strict:
                raise ValueError('Invalid global AI configuration') from None
            logger.warning(f"Failed to load global AI config: {e}")
    return AiConfig()


def load_project_config(project_root: Path, *, strict: bool = False) -> AiConfig:
    """Load a project override, falling back to the global AI config."""
    config_path = Path(project_root) / "config.json"
    if config_path.exists():
        try:
            data = json.loads(config_path.read_text(encoding="utf-8"))
            project_config = data.get("ai")
            if strict and project_config is not None and not isinstance(project_config, dict):
                raise ValueError('Invalid project AI configuration')
            if isinstance(project_config, dict) and project_config:
                return AiConfig.from_dict(project_config)
        except Exception as e:
            if strict:
                raise ValueError('Invalid project AI configuration') from None
            logger.warning(f"Failed to load project AI config: {e}")
    return load_global_config(strict=True) if strict else load_global_config()


def save_global_config(config: dict) -> None:
    """Save global AI config."""
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info("Global AI config saved")
