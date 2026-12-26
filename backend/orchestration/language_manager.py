"""
Language manager — loads built-in + custom language definitions from JSON files.

Languages are defined in backend/languages/*.json
Users can add custom languages by dropping JSON files in this directory.

Format:
{
  "code": "ja",
  "name": "Japanese",
  "native_name": "日本語",
  "direction": "ltr",
  "honorific_rule": "preserve",
  "name_rule": "family_first"
}
"""

import json
import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger("novelflow.languages")

LANGUAGES_DIR = Path(__file__).parent.parent / "languages"

_languages: dict[str, dict] = {}
_loaded = False


def load_languages() -> dict[str, dict]:
    """Load all language definitions from the languages directory."""
    global _languages, _loaded
    if _loaded:
        return _languages

    if not LANGUAGES_DIR.exists():
        LANGUAGES_DIR.mkdir(parents=True, exist_ok=True)
        logger.info(f"Created languages directory: {LANGUAGES_DIR}")

    _languages = {}
    for f in sorted(LANGUAGES_DIR.glob("*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            code = data.get("code", f.stem)
            _languages[code] = {
                "code": code,
                "name": data.get("name", code.upper()),
                "native_name": data.get("native_name", ""),
                "direction": data.get("direction", "ltr"),
                "honorific_rule": data.get("honorific_rule", "adapt"),
                "name_rule": data.get("name_rule", "family_first"),
            }
        except Exception as e:
            logger.warning(f"Failed to load language file {f.name}: {e}")

    _loaded = True
    logger.info(f"Loaded {len(_languages)} languages")
    return _languages


def get_languages() -> dict[str, dict]:
    """Get all available languages."""
    return load_languages()


def get_language(code: str) -> Optional[dict]:
    """Get a specific language by code."""
    return load_languages().get(code)


def get_language_list() -> list[dict]:
    """Get languages as a sorted list for UI dropdowns."""
    langs = load_languages()
    return sorted(langs.values(), key=lambda l: l["name"])


def reload_languages():
    """Force reload languages (after user adds custom files)."""
    global _loaded
    _loaded = False
    return load_languages()
