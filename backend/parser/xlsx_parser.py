"""
XLSX parser — parses .xlsx spreadsheet files for translation.
First sheet with a 'key' column is preferred; falls back to first sheet.
Only the first non-empty sheet is imported.
"""

import logging
from pathlib import Path

logger = logging.getLogger("novelflow.parser.xlsx")

_KEY_COLS = {"key", "id", "code"}
_SOURCE_COLS = {"source", "text", "original", "source_text", "en", "english"}


def _find_header_row(sheet) -> tuple[list[str], int, int | None, int | None] | None:
    """Scan first few rows to find a header with recognizable columns.

    Returns (fieldnames, header_row_idx, key_col_idx, source_col_idx) or None.
    """
    for row_idx in range(1, min(sheet.max_row or 100, 10) + 1):
        row = [str(cell.value or "").strip().lower() for cell in sheet[row_idx]]
        if not row or not any(row):
            continue
        key_col = next((i for i, v in enumerate(row) if v in _KEY_COLS), None)
        source_col = next((i for i, v in enumerate(row) if v in _SOURCE_COLS), None)
        if key_col is not None or source_col is not None or row[0]:
            return row, row_idx, key_col, source_col
    return None


class XlsxParser:
    """Parses XLSX workbooks into translatable items.

    Expects a header row with 'key' and/or 'source' columns.
    Only the first non-empty sheet is processed.
    """

    def parse(self, file_path: str | Path) -> dict:
        """Parse an XLSX file into items."""
        import openpyxl

        file_path = Path(file_path)
        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)

        items: list[dict] = []

        for sheet in wb.worksheets:
            header_info = _find_header_row(sheet)
            if not header_info:
                continue
            fieldnames, header_row, key_col, source_col = header_info

            if source_col is None:
                source_col = 0  # fallback: first column

            for row in sheet.iter_rows(min_row=header_row + 1, values_only=True):
                if not row or len(row) <= source_col:
                    continue
                source = row[source_col]
                if source is None:
                    continue
                text = str(source).strip()
                if not text:
                    continue
                key = str(row[key_col]).strip() if key_col is not None and key_col < len(row) and row[key_col] is not None else ""
                items.append({"i": len(items), "text": text, "key": key})

            # Only first non-empty sheet
            if items:
                break

        wb.close()
        return {"content_type": "game", "items": items}
