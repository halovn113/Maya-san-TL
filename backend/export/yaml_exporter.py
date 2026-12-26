"""
YAML exporter — exports translated chunks to .yaml / .yml format.
Supports translation_only (reconstructs nested keys) and bilingual modes.
"""

import logging
from pathlib import Path

import yaml

logger = logging.getLogger("novelflow.export.yaml")


def _set_nested(root: dict, dotted_key: str, value) -> None:
    parts = [p for p in dotted_key.split(".") if p]
    if not parts:
        return
    cur = root
    for part in parts[:-1]:
        if part not in cur or not isinstance(cur[part], dict):
            cur[part] = {}
        cur = cur[part]
    cur[parts[-1]] = value


class YamlExporter:
    """Exports translated content as YAML."""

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

        root: dict = {}
        count = 0
        for chunk in chunks:
            translated = chunk.get("translated", False)
            for item in chunk.get("items", []):
                key = str(item.get("key") or f"item_{count}")
                src = item.get("text", "")
                tgt = item.get("translation", "") if translated and item.get("translation") else src
                val = {"source": src, "target": tgt} if mode == "bilingual" else tgt
                _set_nested(root, key, val)
                count += 1

        output_path.write_text(
            yaml.safe_dump(root, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        logger.info(f"YAML exported: {output_path} ({count} entries)")
        return output_path
