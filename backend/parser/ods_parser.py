"""
ODS parser — parses .ods spreadsheet files for translation.
Only the first table is imported; header schema detection same as XlsxParser.
"""

import logging
from pathlib import Path

from odf.table import Table, TableRow, TableCell
from odf.text import P

logger = logging.getLogger("novelflow.parser.ods")

_KEY_COLS = {"key", "id", "code"}
_SOURCE_COLS = {"source", "text", "original", "source_text", "en", "english"}


class OdsParser:
    """Parses ODS spreadsheets into translatable items.

    Expects a header row with 'key' and/or 'source' columns.
    Only the first table is processed.
    """

    def parse(self, file_path: str | Path) -> dict:
        """Parse an ODS file into items."""
        import odf.opendocument as od

        file_path = Path(file_path)
        doc = od.load(file_path)

        items: list[dict] = []
        tables = doc.spreadsheet.getElementsByType(Table)

        for table in tables:
            rows = table.getElementsByType(TableRow)
            if not rows:
                continue

            header_info = self._find_header_row(rows)
            if not header_info:
                continue

            _, header_row_idx, key_col, source_col = header_info
            if source_col is None:
                source_col = 0

            for row in rows[header_row_idx + 1:]:
                cells = row.getElementsByType(TableCell)
                if not cells or len(cells) <= source_col:
                    continue

                source_text = self._cell_text(cells[source_col])
                if not source_text:
                    continue

                key = ""
                if key_col is not None and key_col < len(cells):
                    key = self._cell_text(cells[key_col])

                items.append({"i": len(items), "text": source_text, "key": key})

            if items:
                break

        return {"content_type": "game", "items": items}

    def _find_header_row(self, rows) -> tuple[list[str], int, int | None, int | None] | None:
        """Scan first rows for a header with recognizable columns."""
        for row_idx, row in enumerate(rows):
            if row_idx > 10:
                break
            cells = row.getElementsByType(TableCell)
            if not cells:
                continue
            fieldnames = [self._cell_text(c).lower() for c in cells]
            if not any(fieldnames):
                continue
            key_col = next((i for i, v in enumerate(fieldnames) if v in _KEY_COLS), None)
            source_col = next((i for i, v in enumerate(fieldnames) if v in _SOURCE_COLS), None)
            if key_col is not None or source_col is not None or fieldnames[0]:
                return fieldnames, row_idx, key_col, source_col
        return None

    def _cell_text(self, cell) -> str:
        """Extract text content from an ODF table cell."""
        texts = []
        for p in cell.getElementsByType(P):
            for child in p.childNodes:
                if child.nodeType == child.TEXT_NODE:
                    texts.append(child.data)
        return " ".join(texts).strip()
