"""
CSV parser — parses .csv / .tsv localization files for game/software translations.
Auto-detects column schema via header inspection.
"""

import csv
import io
import logging
from pathlib import Path

logger = logging.getLogger("novelflow.parser.csv")

_KEY_COLS = {"key", "id", "code"}
_SOURCE_COLS = {"source", "text", "original", "source_text", "en", "english"}


class CsvParser:
    """Parses CSV/TSV files with configurable column layout.

    Accepts header schemas (case-insensitive):
    - key, source, target  → text = source
    - key, source          → text = source
    - source               → text = source (no key)
    """

    def parse(self, file_path: str | Path) -> dict:
        """Parse a CSV/TSV file into items."""
        file_path = Path(file_path)
        content = file_path.read_text(encoding="utf-8-sig")

        delimiter = "," if file_path.suffix.lower() == ".csv" else "\t"
        reader = csv.DictReader(io.StringIO(content), delimiter=delimiter)
        # Build both lowercase and original-case fieldname lists so we can detect
        # column names case-insensitively while using original case for row access
        # (DictReader keys rows by the original header strings, not lowercased).
        orig_fieldnames = [f.strip() for f in (reader.fieldnames or [])]
        lower_fieldnames = [f.lower() for f in orig_fieldnames]
        field_map = {low: orig for low, orig in zip(lower_fieldnames, orig_fieldnames)}

        # Detect columns by lowercase name, resolve back to original case
        key_col_low = next((c for c in lower_fieldnames if c in _KEY_COLS), None)
        source_col_low = next((c for c in lower_fieldnames if c in _SOURCE_COLS), None)
        if source_col_low is None and lower_fieldnames:
            source_col_low = lower_fieldnames[0]  # fallback: first column

        key_col = field_map.get(key_col_low) if key_col_low else None
        source_col = field_map.get(source_col_low) if source_col_low else None

        items: list[dict] = []
        for i, row in enumerate(reader):
            source = row.get(source_col, "") if source_col else ""
            if not source or not source.strip():
                continue
            key = row.get(key_col, "") if key_col else ""
            items.append({"i": i, "text": source.strip(), "key": key.strip() if key else ""})

        return {
            "content_type": "game",
            "items": items,
        }
