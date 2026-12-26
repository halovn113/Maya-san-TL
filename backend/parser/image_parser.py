"""
Image parser — extracts translatable text from image files (.png, .jpg, .jpeg, .webp, .bmp, .tif)
using the pluggable OCR engine (RapidOCR → Tesseract → Windows native OCR).
"""

import logging
from pathlib import Path

from parser.ocr_engine import ocr_image

logger = logging.getLogger("novelflow.parser.image")


class ImageParser:
    """Parses image files via OCR into paragraphs suitable for ChunkBuilder.from_txt()."""

    def parse(self, file_path: str | Path) -> dict:
        file_path = Path(file_path)
        if not file_path.is_file():
            raise FileNotFoundError(f"Image file not found: {file_path}")

        lines, engine = ocr_image(file_path)
        if engine == "none":
            raise RuntimeError(
                "No OCR engine available. Install rapidocr-onnxruntime or tesseract, or run on Windows 10/11."
            )

        logger.info("Parsed image %s via %s: %d lines", file_path.name, engine, len(lines))
        return {
            "paragraphs": lines,
            "total_paragraphs": len(lines),
            "ocr_engine": engine,
            "encoding": "utf-8",
        }
