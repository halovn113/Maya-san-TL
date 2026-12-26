"""
XLSX exporter — creates Excel workbooks from translated content.

Supports bilingual (side-by-side sheets) and translation-only modes.
"""

import logging
from pathlib import Path

from openpyxl import Workbook

logger = logging.getLogger("novelflow.export.xlsx")


class XlsxExporter:
    """Exports translated content as XLSX."""

    def export(
        self,
        chunks: list[dict],
        output_path: str | Path,
        *,
        mode: str = "translation_only",
        **_ignored,
    ) -> Path:
        """
        Export translated chunks to XLSX.

        Args:
            chunks: List of chunk dicts with translated items
            output_path: Output XLSX file path
            mode: 'bilingual' (Source + Target sheets) or 'translation_only' (Target sheet only)

        Returns:
            Path to generated XLSX
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        wb = Workbook()

        if mode == "bilingual":
            self._export_bilingual(wb, chunks)
        else:
            self._export_translation_only(wb, chunks)

        wb.save(output_path)
        logger.info("XLSX exported: %s", output_path)
        return output_path

    def _key_for_item(self, item: dict, chunk_id: str) -> str:
        """Build a row key for *item*."""
        item_key = item.get("key")
        if item_key is not None:
            return str(item_key)
        return f"{chunk_id}.{item.get('i', 0)}"

    def _export_translation_only(self, wb: Workbook, chunks: list[dict]) -> None:
        """Populate *wb* with a single 'Target' sheet."""
        ws = wb.active
        ws.title = "Target"
        ws.append(["key", "target"])

        for chunk in chunks:
            items = chunk.get("items", [])
            translated = chunk.get("translated", False)
            chunk_id = chunk.get("id", "chunk")

            for item in items:
                key = self._key_for_item(item, chunk_id)
                text = (
                    item.get("translation", "")
                    if translated
                    else item.get("text", "")
                )
                ws.append([key, text])

    def _export_bilingual(self, wb: Workbook, chunks: list[dict]) -> None:
        """Populate *wb* with 'Source' and 'Target' sheets, row-aligned by key.

        Blank separator rows are inserted between chunks in *both* sheets so
        the row counts stay identical.
        """
        ws_source = wb.active
        ws_source.title = "Source"
        ws_target = wb.create_sheet("Target")

        ws_source.append(["key", "source"])
        ws_target.append(["key", "target"])

        for chunk_index, chunk in enumerate(chunks):
            items = chunk.get("items", [])
            translated = chunk.get("translated", False)
            chunk_id = chunk.get("id", "chunk")

            for item in items:
                key = self._key_for_item(item, chunk_id)
                source_text = item.get("text", "")
                target_text = (
                    item.get("translation", "")
                    if translated
                    else source_text
                )

                ws_source.append([key, source_text])
                ws_target.append([key, target_text])

            # Blank separator row between chunks (omitted after last chunk)
            if items and chunk_index < len(chunks) - 1:
                ws_source.append(["", ""])
                ws_target.append(["", ""])
