"""
Parser Adapters — normalize all file formats into simple text segments.

Each format adapter returns:
{
    "segments": [str, ...],    # text segments (lines / paragraphs / subtitle entries)
    "format": str,             # "srt" | "txt" | "epub" | "docx" | "pdf" | "vtt" | "ass"
    "metadata": dict,          # format-specific metadata
}
"""

import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger("novelflow.learning.parsers")

SUPPORTED_FORMATS = {
    ".srt": "srt",
    ".txt": "txt",
    ".md": "txt",
    ".epub": "epub",
    ".docx": "docx",
    ".pdf": "pdf",
    ".vtt": "vtt",
    ".ass": "ass",
}


def parse_file(file_path: str | Path) -> dict:
    """
    Parse any supported file into text segments for learning.

    Returns:
        {
            "segments": [str, ...],
            "format": str,
            "metadata": dict,
        }
    """
    file_path = Path(file_path)
    suffix = file_path.suffix.lower()

    if suffix not in SUPPORTED_FORMATS:
        raise ValueError(
            f"Unsupported format: {suffix}. Supported: {', '.join(SUPPORTED_FORMATS.keys())}"
        )

    fmt = SUPPORTED_FORMATS[suffix]

    if fmt == "srt":
        return _parse_srt(file_path)
    elif fmt == "txt":
        return _parse_txt(file_path)
    elif fmt == "epub":
        return _parse_epub(file_path)
    elif fmt == "docx":
        return _parse_docx(file_path)
    elif fmt == "pdf":
        return _parse_pdf(file_path)
    elif fmt == "vtt":
        return _parse_vtt(file_path)
    elif fmt == "ass":
        return _parse_ass(file_path)
    else:
        raise ValueError(f"No parser for format: {fmt}")


def _parse_srt(file_path: Path) -> dict:
    """Parse SRT subtitle file."""
    from parser.srt_parser import SrtParser
    parser = SrtParser()
    data = parser.parse(str(file_path))
    segments = [e["text"] for e in data["entries"] if e.get("text")]
    return {
        "segments": segments,
        "format": "srt",
        "metadata": {"total_entries": data["total_entries"]},
    }


def _parse_txt(file_path: Path) -> dict:
    """Parse plain text or markdown file."""
    from parser.txt_parser import TxtParser
    parser = TxtParser()
    data = parser.parse(str(file_path))
    return {
        "segments": data["paragraphs"],
        "format": "txt",
        "metadata": {
            "total_paragraphs": data["total_paragraphs"],
            "encoding": data["encoding"],
        },
    }


def _parse_epub(file_path: Path) -> dict:
    """Parse EPUB file — extract all chapter paragraphs."""
    from parser.epub_parser import EpubParser
    parser = EpubParser()
    data = parser.parse(str(file_path))
    segments = []
    for ch in data.get("chapters", []):
        segments.extend(ch.get("paragraphs", []))
    return {
        "segments": segments,
        "format": "epub",
        "metadata": {
            "total_chapters": len(data.get("chapters", [])),
            "title": data.get("title", ""),
        },
    }


def _parse_docx(file_path: Path) -> dict:
    """Parse DOCX file."""
    from parser.docx_parser import DocxParser
    parser = DocxParser()
    data = parser.parse(str(file_path))
    paragraphs = data.get("paragraphs", [])
    # DocxParser returns paragraphs as plain strings; tolerate the {"text": ...}
    # dict shape too. (The old code assumed dicts and threw AttributeError on the
    # strings → swallowed by the caller → 0 segments → "no knowledge found".)
    segments = []
    for p in paragraphs:
        text = p if isinstance(p, str) else (p.get("text", "") if isinstance(p, dict) else "")
        if text and len(text) >= 10:
            segments.append(text)
    return {
        "segments": segments,
        "format": "docx",
        "metadata": {"total_paragraphs": len(paragraphs)},
    }


def _parse_pdf(file_path: Path) -> dict:
    """Parse PDF file using PyPDF2."""
    try:
        import PyPDF2  # type: ignore
    except ImportError:
        raise ImportError(
            "PyPDF2 is required for PDF parsing. Install with: pip install PyPDF2"
        )

    segments = []
    with open(file_path, "rb") as f:
        reader = PyPDF2.PdfReader(f)
        for page in reader.pages:
            text = page.extract_text()
            if text:
                # Split into paragraphs
                for para in text.split("\n\n"):
                    para = para.strip()
                    if para and len(para) >= 10:
                        segments.append(para)

    return {
        "segments": segments,
        "format": "pdf",
        "metadata": {"total_pages": len(reader.pages)},
    }


def _parse_vtt(file_path: Path) -> dict:
    """Parse VTT subtitle file."""
    from parser.vtt_parser import VttParser
    parser = VttParser()
    data = parser.parse(str(file_path))
    segments = [e["text"] for e in data.get("entries", []) if e.get("text")]
    return {
        "segments": segments,
        "format": "vtt",
        "metadata": {"total_entries": data.get("total_entries", 0)},
    }


def _parse_ass(file_path: Path) -> dict:
    """Parse ASS subtitle file."""
    from parser.ass_parser import AssParser
    parser = AssParser()
    data = parser.parse(str(file_path))
    segments = [e["text"] for e in data.get("entries", []) if e.get("text")]
    # Strip ASS formatting tags
    import re
    tag_re = re.compile(r"\{[^}]*\}")
    segments = [tag_re.sub("", s) for s in segments]
    return {
        "segments": segments,
        "format": "ass",
        "metadata": {"total_entries": data.get("total_entries", 0)},
    }