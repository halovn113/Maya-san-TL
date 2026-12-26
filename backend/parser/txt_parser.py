"""
Plain text parser — splits text files into paragraphs.

Supports TXT and Markdown files.
"""

import logging
from pathlib import Path

logger = logging.getLogger("novelflow.parser.txt")


class TxtParser:
    """Parses plain text files into paragraphs."""

    def parse(self, file_path: str | Path) -> dict:
        """
        Parse a plain text file.

        Returns:
            {
                "paragraphs": [str, ...],
                "total_paragraphs": int,
                "encoding": str,
                "line_count": int,
            }
        """
        file_path = Path(file_path)
        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        # Try common encodings
        content = None
        encoding = "utf-8"
        for enc in ("utf-8-sig", "utf-8", "shift_jis", "gbk", "latin-1"):
            try:
                content = file_path.read_text(encoding=enc)
                encoding = enc
                break
            except (UnicodeDecodeError, UnicodeError):
                continue

        if content is None:
            raise ValueError(f"Could not decode file: {file_path}")

        paragraphs = self._extract_paragraphs(content)
        lines = content.split("\n")

        logger.info(
            f"Parsed TXT: {len(paragraphs)} paragraphs, "
            f"{len(lines)} lines, encoding={encoding}"
        )

        return {
            "paragraphs": paragraphs,
            "total_paragraphs": len(paragraphs),
            "encoding": encoding,
            "line_count": len(lines),
        }

    def _extract_paragraphs(self, content: str) -> list[str]:
        """Split text into meaningful paragraphs."""
        paragraphs: list[str] = []
        current: list[str] = []

        for line in content.split("\n"):
            stripped = line.strip()

            # Empty line = paragraph break
            if not stripped:
                if current:
                    para = " ".join(current).strip()
                    if para and len(para) >= 10:
                        paragraphs.append(para)
                    current = []
                continue

            # Keep headings as addressable source paragraphs for translation/export mapping.
            if stripped.startswith("#"):
                if current:
                    para = " ".join(current).strip()
                    if para and len(para) >= 10:
                        paragraphs.append(para)
                    current = []
                paragraphs.append(stripped)
                continue

            current.append(stripped)

        # Don't forget last paragraph
        if current:
            para = " ".join(current).strip()
            if para and len(para) >= 10:
                paragraphs.append(para)

        return paragraphs
