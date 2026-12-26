"""
YAML parser — parses .yaml / .yml localization files (Unity, Rails, RPG Maker, i18n).
Recursively walks nested mappings and lists to extract leaf string values with dot-path keys.
"""

import logging
from pathlib import Path

import yaml

logger = logging.getLogger("novelflow.parser.yaml")


class YamlParser:
    """Parses YAML localization files into translatable items."""

    def parse(self, file_path: str | Path) -> dict:
        file_path = Path(file_path)
        data = yaml.safe_load(file_path.read_text(encoding="utf-8"))
        items: list[dict] = []
        self._walk(data, "", items)
        return {"content_type": "game", "items": items}

    def _walk(self, obj, prefix: str, items: list[dict]) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                key = f"{prefix}.{k}" if prefix else str(k)
                self._walk(v, key, items)
        elif isinstance(obj, list):
            for idx, v in enumerate(obj):
                key = f"{prefix}[{idx}]"
                self._walk(v, key, items)
        elif isinstance(obj, str) and obj.strip():
            items.append({"i": len(items), "text": obj.strip(), "key": prefix or f"[{len(items)}]"})
