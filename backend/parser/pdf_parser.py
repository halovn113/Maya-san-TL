"""
PDF parser — extracts text from PDF files.

Prefers PyMuPDF (fitz) or pdfplumber when installed for accurate word spacing,
falling back cleanly to PyPDF2. Returns paragraphs suitable for ChunkBuilder.from_txt().
"""

import logging
import re
from pathlib import Path

logger = logging.getLogger("novelflow.parser.pdf")

_SCENE_BREAK_RE = re.compile(r"\s*([•*⋆★❅✧✦─—=]{3,}(?:\s*[•*⋆★❅✧✦─—=]+)*)\s*")
_HYPHEN_SPACE_RE = re.compile(r"(?<=[A-Za-zÀ-ỹ])\s+-(?=[A-Za-zÀ-ỹ])")
_CONTRACTION_SPACE_RE = re.compile(r"([’'])(r|s|t|m|d|ll|ve)\s+([a-z])")


def _clean_pdf_paragraph(text: str) -> str:
    """Fix common PDF extraction artifacts (stray hyphen/contraction spaces, double spaces)."""
    text = _HYPHEN_SPACE_RE.sub("-", text)
    # Fix PyPDF2 kerning split inside contractions like "you’r e" -> "you’re"
    text = re.sub(r"([’'])r\s+e\b", r"\1re", text)
    text = re.sub(r"([’'])v\s+e\b", r"\1ve", text)
    text = re.sub(r"([’'])l\s+l\b", r"\1ll", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    # Strip trailing decorative scene dividers glued to the end of a paragraph
    text = _SCENE_BREAK_RE.sub(lambda m: "" if len(m.group(1)) >= 5 else m.group(0), text)
    return text.strip()


def _extract_pages(file_path: Path) -> list[str]:
    """Extract raw page texts using the best available PDF backend.

    Fast path: if the document is a normal text PDF (>=25% of pages or >=3 pages
    have selectable text), skip per-page OCR so blank/illustration pages don't
    waste 15-30s running OCR on artwork. Only run OCR fallback on true scanned PDFs.
    """
    try:
        import pymupdf  # PyMuPDF — best kerning/word-spacing accuracy
        import tempfile
        with pymupdf.open(str(file_path)) as doc:
            raw_pages: list[str] = [(page.get_text("text") or "").strip() for page in doc]
            total_pages = len(raw_pages)
            text_pages = sum(1 for t in raw_pages if len(t) >= 30)
            is_scanned_pdf = total_pages > 0 and text_pages < min(3, total_pages) and (text_pages / total_pages) < 0.25

            if not is_scanned_pdf:
                return raw_pages

            # Scanned / image-only PDF: run OCR fallback if an OCR engine is installed
            try:
                from parser.ocr_engine import available_engine, ocr_image
                if available_engine() == "none":
                    return raw_pages
            except Exception:
                return raw_pages

            pages: list[str] = []
            for idx, txt in enumerate(raw_pages):
                if len(txt) < 15:
                    try:
                        pix = doc[idx].get_pixmap(dpi=200)
                        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
                            tmp_png = Path(tf.name)
                        try:
                            pix.save(str(tmp_png))
                            ocr_lines, eng = ocr_image(tmp_png)
                            if ocr_lines:
                                txt = "\n\n".join(ocr_lines)
                                logger.debug("PDF page %d OCR'd via %s (%d lines)", idx + 1, eng, len(ocr_lines))
                        finally:
                            tmp_png.unlink(missing_ok=True)
                    except Exception as e:
                        logger.debug("Scanned PDF OCR skipped on page %d: %s", idx + 1, e)
                pages.append(txt)
            return pages
    except ImportError:
        pass
    try:
        import pdfplumber
        with pdfplumber.open(str(file_path)) as pdf:
            return [page.extract_text() or "" for page in pdf.pages]
    except ImportError:
        pass
    import PyPDF2
    reader = PyPDF2.PdfReader(str(file_path))
    return [page.extract_text() or "" for page in reader.pages]


class PdfParser:
    """Parses PDF files into paragraphs for translation."""

    def parse(self, file_path: str | Path) -> dict:
        """
        Parse a PDF file into paragraphs.

        Args:
            file_path: Path to the PDF file.

        Returns:
            {
                "paragraphs": [str, ...],
                "total_paragraphs": int,
                "page_count": int,
                "encoding": str,
            }
        """
        file_path = Path(file_path)
        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        page_texts = _extract_pages(file_path)
        page_count = len(page_texts)
        paragraphs: list[str] = []

        for text in page_texts:
            if not text or not text.strip():
                continue

            # Split page text into paragraphs by blank lines
            page_paras = self._extract_paragraphs(text)

            # Join short trailing line to previous paragraph (common PDF wrapping)
            merged: list[str] = []
            for para in page_paras:
                if merged and len(para) < 30 and not para.rstrip().endswith((".", "!", "?", '"', "」", "。", "！", "？", ")", "]")):
                    merged[-1] += " " + para
                else:
                    merged.append(para)
            paragraphs.extend(merged)

        # Clean PDF extraction artifacts and filter out very short fragments (page numbers/headers)
        paragraphs = [_clean_pdf_paragraph(p) for p in paragraphs]
        paragraphs = [p for p in paragraphs if len(p) >= 5]

        if not paragraphs:
            logger.warning("No extractable text in PDF (possibly scanned): %s", file_path)

        logger.info(
            f"Parsed PDF: {page_count} pages, {len(paragraphs)} paragraphs"
        )

        return {
            "paragraphs": paragraphs,
            "total_paragraphs": len(paragraphs),
            "page_count": page_count,
            "encoding": "utf-8",
        }

    def _extract_paragraphs(self, text: str) -> list[str]:
        """Split extracted text into paragraphs."""
        result: list[str] = []
        current: list[str] = []

        for line in text.split("\n"):
            stripped = line.strip()
            if not stripped:
                if current:
                    para = " ".join(current).strip()
                    if para:
                        result.append(para)
                    current = []
            else:
                current.append(stripped)

        if current:
            para = " ".join(current).strip()
            if para:
                result.append(para)

        return result
