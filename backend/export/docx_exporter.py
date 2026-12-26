"""
DOCX exporter — creates Word documents from translated content.

Supports bilingual (2-column table) and translation-only modes.
"""

import logging
from pathlib import Path

from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH

logger = logging.getLogger("novelflow.export.docx")


class DocxExporter:
    """Exports translated content as DOCX."""

    def export(
        self,
        chunks: list[dict],
        output_path: str | Path,
        title: str = "Translation",
        mode: str = "bilingual",  # "bilingual" | "translation_only"
    ) -> Path:
        """
        Export translated chunks to DOCX.

        Args:
            chunks: List of chunk dicts with translated items
            output_path: Output DOCX file path
            title: Document title
            mode: 'bilingual' (side-by-side table) or 'translation_only'

        Returns:
            Path to generated DOCX
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        doc = Document()

        # Title
        title_para = doc.add_heading(title, level=1)
        title_para.alignment = WD_ALIGN_PARAGRAPH.CENTER

        # Group by chapter
        chapters = self._group_by_chapter(chunks)

        for ch_title, chapter_chunks in chapters.items():
            if ch_title:
                doc.add_heading(ch_title, level=2)

            for chunk in chapter_chunks:
                items = chunk.get("items", [])
                translated = chunk.get("translated", False)

                if mode == "bilingual":
                    # Two-column table: source | translation
                    table = doc.add_table(rows=1, cols=2)
                    table.style = "Table Grid"

                    # Header row
                    hdr = table.rows[0].cells
                    hdr[0].text = "Source"
                    hdr[1].text = "Translation"
                    for cell in hdr:
                        for paragraph in cell.paragraphs:
                            for run in paragraph.runs:
                                run.bold = True
                                run.font.size = Pt(10)

                    for item in items:
                        row = table.add_row()
                        source_cell = row.cells[0]
                        trans_cell = row.cells[1]

                        source_cell.text = item.get("text", "")
                        trans_cell.text = item.get("translation", "") if translated else ""

                        # Style source as gray
                        for para in source_cell.paragraphs:
                            for run in para.runs:
                                run.font.size = Pt(10)
                                run.font.color.rgb = RGBColor(100, 100, 100)

                        for para in trans_cell.paragraphs:
                            for run in para.runs:
                                run.font.size = Pt(10)

                    doc.add_paragraph()  # spacer

                else:
                    # Translation only
                    for item in items:
                        text = item.get("translation", "") if translated else item.get("text", "")
                        if text:
                            doc.add_paragraph(text)

        doc.save(str(output_path))
        logger.info(f"DOCX exported: {output_path}")
        return output_path

    def _group_by_chapter(self, chunks: list[dict]) -> dict[str, list[dict]]:
        """Group chunks by chapter context."""
        chapters: dict[str, list[dict]] = {}
        current_chapter = ""

        for chunk in chunks:
            ctx = chunk.get("context", {})
            chapter = ctx.get("chapter", "")
            if chapter:
                current_chapter = chapter
            chapters.setdefault(current_chapter, []).append(chunk)

        return chapters
