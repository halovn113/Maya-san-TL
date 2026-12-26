"""
CSV exporter — comma-separated values for spreadsheet import.
Writes UTF-8 BOM so Excel opens Vietnamese correctly.
"""

import csv
import logging
from pathlib import Path

logger = logging.getLogger("novelflow.export.csv")


class CsvExporter:
    """Exports translated content as CSV."""

    def export(
        self,
        chunks: list[dict],
        output_path: str | Path,
        *,
        mode: str = "translation_only",
        **_ignored,
    ) -> Path:
        """
        Export translated chunks to CSV.

        Args:
            chunks: List of chunk dicts
            output_path: Output CSV file path
            mode: 'bilingual' or 'translation_only'

        Returns:
            Path to generated CSV
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        rows: list[list[str]] = []
        if mode == "bilingual":
            rows.append(["key", "source", "target"])
        else:
            rows.append(["key", "target"])

        for chunk in chunks:
            items = chunk.get("items", [])
            translated = chunk.get("translated", False)
            context = chunk.get("context", {})
            chapter = context.get("chapter", "")
            chunk_id = chunk.get("id", chapter if chapter else "chunk")

            for item in items:
                # Determine key
                key = item.get("key")
                if key is None:
                    key = f"{chunk_id}.{item.get('i', 0)}"

                source = item.get("text", "")
                target = item.get("translation", "")
                if not translated:
                    target = source

                if mode == "bilingual":
                    rows.append([key, source, target])
                else:
                    rows.append([key, target])

        with output_path.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
            writer.writerows(rows)

        logger.info(f"CSV exported: {output_path} ({len(rows) - 1} rows)")
        return output_path
