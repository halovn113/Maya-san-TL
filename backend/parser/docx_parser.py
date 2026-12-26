"""
DOCX parser — extracts structured text content from Word documents.

DOCX is a ZIP archive containing XML. We use python-docx to extract
paragraphs, headings, and basic formatting.
"""

import logging
from pathlib import Path

from docx import Document

logger = logging.getLogger("novelflow.parser.docx")


class DocxParser:
    """Parses DOCX files into structured paragraphs."""

    def parse(self, file_path: str | Path) -> dict:
        """
        Parse a DOCX file and return structured content.

        Returns:
            {
                "title": str,
                "paragraphs": [str, ...],
                "total_paragraphs": int,
                "sections": [{"heading": str, "paragraphs": [str, ...]}, ...],
            }
        """
        file_path = Path(file_path)
        if not file_path.exists():
            raise FileNotFoundError(f"DOCX not found: {file_path}")

        doc = Document(str(file_path))
        title = file_path.stem
        paragraphs: list[str] = []
        sections: list[dict] = []
        current_section: dict | None = None

        for para in doc.paragraphs:
            text = para.text.strip()
            if not text:
                continue

            # Detect headings as section markers
            if para.style.name.startswith("Heading") or (
                len(text) < 100 and text.isupper()
            ):
                if current_section and current_section.get("paragraphs"):
                    sections.append(current_section)
                current_section = {
                    "heading": text,
                    "paragraphs": [],
                }
                if not title or title == file_path.stem:
                    title = text
                continue

            if current_section is None:
                current_section = {"heading": "", "paragraphs": []}

            paragraphs.append(text)
            current_section["paragraphs"].append(text)

        if current_section and current_section.get("paragraphs"):
            sections.append(current_section)

        # Also extract from tables
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    text = cell.text.strip()
                    if text and len(text) >= 10:
                        paragraphs.append(text)

        logger.info(
            f"Parsed DOCX: {len(paragraphs)} paragraphs, "
            f"{len(sections)} sections"
        )

        return {
            "title": title,
            "paragraphs": paragraphs,
            "total_paragraphs": len(paragraphs),
            "sections": sections,
        }
