"""
XML exporter — exports translated chunks as Android/Unity-compatible <resources> XML.
Uses stdlib xml.etree.ElementTree.
"""

import logging
import xml.etree.ElementTree as ET
from pathlib import Path

logger = logging.getLogger("novelflow.export.xml")


class XmlExporter:
    """Exports translated content as UTF-8 XML."""

    def export(
        self,
        chunks: list[dict],
        output_path: str | Path,
        *,
        mode: str = "translation_only",
        **_ignored,
    ) -> Path:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        root = ET.Element("resources")
        count = 0
        for chunk in chunks:
            translated = chunk.get("translated", False)
            for item in chunk.get("items", []):
                src = item.get("text", "")
                tgt = item.get("translation", "") if translated and item.get("translation") else src
                name = str(item.get("name_attr") or item.get("key") or f"str_{count}")
                tag = str(item.get("tag") or "string")
                if not tag.isidentifier():
                    tag = "string"
                if mode == "bilingual" and src:
                    root.append(ET.Comment(f" {src.replace('--', '- -')} "))
                el = ET.SubElement(root, tag, {"name": name})
                el.text = tgt
                count += 1

        ET.indent(root, space="  ")
        tree = ET.ElementTree(root)
        tree.write(str(output_path), encoding="utf-8", xml_declaration=True)
        logger.info(f"XML exported: {output_path} ({count} entries)")
        return output_path
