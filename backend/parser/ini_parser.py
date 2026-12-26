"""
INI / Properties parser — parses .ini and .properties localization files.
Preserves [Section] prefixes in keys (e.g. `UI.StartButton`).
"""

import logging
from pathlib import Path

logger = logging.getLogger("novelflow.parser.ini")


class IniParser:
    """Parses .ini and Java .properties files into translatable items."""

    def parse(self, file_path: str | Path) -> dict:
        file_path = Path(file_path)
        items: list[dict] = []
        section = ""

        for raw in file_path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith(("#", ";", "//")):
                continue
            if line.startswith("[") and line.endswith("]"):
                section = line[1:-1].strip()
                continue
            if "=" in line:
                k, v = line.split("=", 1)
            elif ":" in line and file_path.suffix.lower() == ".properties":
                k, v = line.split(":", 1)
            else:
                continue
            k = k.strip()
            v = v.strip()
            if not k or not v:
                continue
            full_key = f"{section}.{k}" if section else k
            items.append({"i": len(items), "text": v, "key": full_key, "section": section, "raw_key": k})

        return {"content_type": "game", "items": items}
