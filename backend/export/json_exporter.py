"""
JSON exporter — exports translated content as a structured JSON array.

Supports bilingual and translation-only modes. Uses stdlib json module.
"""

import json
import logging
from pathlib import Path

logger = logging.getLogger("novelflow.export.json")


class JsonExporter:
    """Exports translated content as a JSON array."""

    def export(
        self,
        chunks: list[dict],
        output_path: str | Path,
        *,
        mode: str = "translation_only",
        **_ignored,
    ) -> Path:
        """
        Export translated chunks to JSON.

        Args:
            chunks: List of chunk dicts with items
            output_path: Output JSON file path
            mode: 'bilingual' or 'translation_only'

        Returns:
            Path to generated JSON
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        entries: list[dict] = []

        for chunk in chunks:
            items = chunk.get("items", [])
            translated = chunk.get("translated", False)

            for item in items:
                key = item.get("key")
                if key is None:
                    key = f"{chunk.get('id', 'chunk')}.{item.get('i', 0)}"

                if mode == "bilingual":
                    entries.append({
                        "key": key,
                        "source": item.get("text", ""),
                        "target": item.get("translation", "") if translated else item.get("text", ""),
                    })
                else:
                    text = item.get("translation", "") if translated else item.get("text", "")
                    entries.append({
                        "key": key,
                        "target": text,
                    })

        output_path.write_text(
            json.dumps(entries, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        logger.info(f"JSON exported: {output_path} ({len(entries)} entries)")
        return output_path
