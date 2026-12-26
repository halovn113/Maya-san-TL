"""
ODS exporter — creates OpenDocument spreadsheets from translated content.

Supports bilingual (side-by-side sheets) and translation-only modes.
"""

import logging
from pathlib import Path

from odf.opendocument import OpenDocumentSpreadsheet
from odf.table import Table, TableRow, TableCell
from odf.text import P

logger = logging.getLogger("novelflow.export.ods")


class OdsExporter:
    """Exports translated content as ODS."""

    def export(
        self,
        chunks: list[dict],
        output_path: str | Path,
        *,
        mode: str = "translation_only",
        **_ignored,
    ) -> Path:
        """
        Export translated chunks to ODS.

        Args:
            chunks: List of chunk dicts with translated items
            output_path: Output ODS file path
            mode: 'bilingual' (Source + Target sheets) or 'translation_only' (Target sheet only)

        Returns:
            Path to generated ODS
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        doc = OpenDocumentSpreadsheet()

        if mode == "bilingual":
            self._export_bilingual(doc, chunks)
        else:
            self._export_translation_only(doc, chunks)

        doc.save(output_path)
        logger.info("ODS exported: %s", output_path)
        return output_path

    @staticmethod
    def _key_for_item(item: dict, chunk_id: str) -> str:
        """Build a row key for *item*."""
        item_key = item.get("key")
        if item_key is not None:
            return str(item_key)
        return f"{chunk_id}.{item.get('i', 0)}"

    @staticmethod
    def _add_data_rows(
        doc: OpenDocumentSpreadsheet,
        sheet_name: str,
        header: tuple[str, str],
        rows: list[tuple[str, str]],
    ) -> None:
        """Add a named sheet with a header row followed by data rows."""
        table = Table(name=sheet_name)

        # Header row
        header_row = TableRow()
        for cell_text in header:
            cell = TableCell(valuetype="string")
            cell.addElement(P(text=cell_text))
            header_row.addElement(cell)
        table.addElement(header_row)

        # Data rows
        for row_data in rows:
            row = TableRow()
            for cell_text in row_data:
                cell = TableCell(valuetype="string")
                cell.addElement(P(text=str(cell_text)))
                row.addElement(cell)
            table.addElement(row)

        doc.spreadsheet.addElement(table)

    def _export_translation_only(
        self,
        doc: OpenDocumentSpreadsheet,
        chunks: list[dict],
    ) -> None:
        """Populate *doc* with a single 'Target' sheet."""
        rows: list[tuple[str, str]] = []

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
                rows.append((key, text))

        self._add_data_rows(doc, "Target", ("key", "target"), rows)

    def _export_bilingual(
        self,
        doc: OpenDocumentSpreadsheet,
        chunks: list[dict],
    ) -> None:
        """Populate *doc* with 'Source' and 'Target' sheets, row-aligned by key.

        Blank separator rows are inserted between chunks in *both* sheets so
        the row counts stay identical (mirrors XlsxExporter).
        """
        source_rows: list[tuple[str, str]] = []
        target_rows: list[tuple[str, str]] = []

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

                source_rows.append((key, source_text))
                target_rows.append((key, target_text))

            # Blank separator row between chunks in both sheets (omitted after last)
            if items and chunk_index < len(chunks) - 1:
                source_rows.append(("", ""))
                target_rows.append(("", ""))

        self._add_data_rows(doc, "Source", ("key", "source"), source_rows)
        self._add_data_rows(doc, "Target", ("key", "target"), target_rows)
