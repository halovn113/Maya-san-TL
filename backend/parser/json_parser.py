"""
JSON parser — parses .json localization files.
Accepts array-of-objects format or flat dict-of-strings format.
"""

import json
import logging
from pathlib import Path

logger = logging.getLogger("novelflow.parser.json")


class JsonParser:
    """Parses JSON localization files.

    Two top-level shapes accepted:
    1. Array of objects: [{"key":"...", "source":"..."}, ...]
    2. Dict: {"keyA": "sourceA", "keyB": ...}
    Nested values recursed 1 level deep for string values.
    """

    def parse(self, file_path: str | Path) -> dict:
        """Parse a JSON file into items."""
        file_path = Path(file_path)
        data = json.loads(file_path.read_text(encoding="utf-8"))

        items: list[dict] = []

        if isinstance(data, list):
            for i, entry in enumerate(data):
                if isinstance(entry, dict):
                    source = entry.get("source") or entry.get("text", "")
                    key = entry.get("key", "")
                    if source:
                        items.append({"i": i, "text": str(source), "key": str(key)})
                elif isinstance(entry, str):
                    items.append({"i": i, "text": entry, "key": f"[{i}]"})

        elif isinstance(data, dict):
            index = 0
            for key, value in data.items():
                if isinstance(value, str) and value.strip():
                    items.append({"i": index, "text": value.strip(), "key": key})
                    index += 1
                elif isinstance(value, (dict, list)):
                    # Walk 1 level deep
                    items, index = self._walk_nested(value, key, items, index)
        else:
            raise ValueError(f"Unsupported JSON root type: {type(data).__name__}")

        return {"content_type": "game", "items": items}

    def _walk_nested(self, obj, parent_key: str, items: list, index: int):
        """Walk nested dict/array 1 level for string values."""
        if isinstance(obj, dict):
            for k, v in obj.items():
                child_key = f"{parent_key}.{k}"
                if isinstance(v, str) and v.strip():
                    items.append({"i": index, "text": v.strip(), "key": child_key})
                    index += 1
                elif isinstance(v, list):
                    for idx, elem in enumerate(v):
                        if isinstance(elem, str) and elem.strip():
                            items.append({"i": index, "text": elem.strip(), "key": f"{child_key}[{idx}]"})
                            index += 1
        elif isinstance(obj, list):
            for idx, v in enumerate(obj):
                child_key = f"{parent_key}[{idx}]"
                if isinstance(v, str) and v.strip():
                    items.append({"i": index, "text": v.strip(), "key": child_key})
                    index += 1
        return items, index
