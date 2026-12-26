"""
XML parser — parses .xml localization files (Android strings.xml, Unity, RPG XML).
Uses stdlib xml.etree.ElementTree. Extracts leaf element text nodes with XPath-like keys.
"""

import logging
import xml.etree.ElementTree as ET
from pathlib import Path

logger = logging.getLogger("novelflow.parser.xml")


class XmlParser:
    """Parses XML localization files into translatable items."""

    def parse(self, file_path: str | Path) -> dict:
        file_path = Path(file_path)
        tree = ET.parse(str(file_path))
        root = tree.getroot()
        items: list[dict] = []
        self._walk(root, root.tag, items)
        return {"content_type": "game", "items": items}

    def _walk(self, elem: ET.Element, path: str, items: list[dict]) -> None:
        name_attr = elem.attrib.get("name") or elem.attrib.get("id") or elem.attrib.get("key")
        # Respect Android translatable="false"
        if elem.attrib.get("translatable", "").lower() == "false":
            return
        label = f"{path}[@name={name_attr}]" if name_attr else path
        if elem.text and elem.text.strip():
            items.append({
                "i": len(items),
                "text": elem.text.strip(),
                "key": label,
                "tag": elem.tag,
                "name_attr": name_attr or "",
            })
        counts: dict[str, int] = {}
        for child in elem:
            c = counts.get(child.tag, 0)
            counts[child.tag] = c + 1
            child_path = f"{path}/{child.tag}[{c}]"
            self._walk(child, child_path, items)
