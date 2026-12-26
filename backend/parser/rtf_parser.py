"""
RTF parser — minimal RTF text extraction using stdlib re.
Best-effort: drops control words, extracts text content.
"""

import logging
import re
from pathlib import Path

logger = logging.getLogger("novelflow.parser.rtf")

# Strip RTF control words, groups, font tables, color tables
_CONTROL_RE = re.compile(r"\\([a-z]+)(-?\d+)?(?:\s|(?=\W))?")
_GROUP_RE = re.compile(r"[{}]")
_SPECIAL_RE = re.compile(r"\\(['~`^])(.)")  # \'e9 → é (approx)
_SKIP_BLOCKS = re.compile(
    r"\\fonttbl.*?\\par\s|\\colortbl.*?\\par\s|\\stylesheet.*?\\par\s|\\listtable.*?\\par\s|\\revtbl.*?\\par\s",
    re.DOTALL,
)
_UNICODE_ESC = re.compile(r"\\u(\d+)")

# Known control words that produce whitespace
_PAR_BREAK = re.compile(r"\\(par|line)\s?")


class RtfParser:
    r"""Minimal RTF parser — extracts readable text.

    Strips RTF formatting control words, groups, and metadata blocks.
    \par and \line become newlines (item separators).
    """

    def parse(self, file_path: str | Path) -> dict:
        """Parse an RTF file into items."""
        file_path = Path(file_path)
        content = file_path.read_text(encoding="utf-8", errors="replace")

        # Skip large metadata blocks
        content = _SKIP_BLOCKS.sub("", content)

        # Replace \par and \line with newline markers
        content = _PAR_BREAK.sub("\n", content)

        # Replace unicode escapes \uNNNN with the actual char
        def _fix_unicode(m):
            try:
                return chr(int(m.group(1)))
            except (ValueError, OverflowError):
                return "?"

        content = _UNICODE_ESC.sub(_fix_unicode, content)

        # Remove remaining control words \word, \'xx, etc.
        content = _CONTROL_RE.sub("", content)
        content = _SPECIAL_RE.sub(r"\2", content)

        # Remove group braces
        content = _GROUP_RE.sub("", content)

        # Collapse whitespace
        content = re.sub(r"\s*\n\s*", "\n", content)
        content = re.sub(r"[ \t]+", " ", content)
        content = content.strip()

        # Split by newline → items
        paragraphs = [p.strip() for p in content.split("\n") if p.strip()]
        items = [{"i": i, "text": p} for i, p in enumerate(paragraphs) if len(p) >= 2]

        return {"content_type": "docs", "items": items}
