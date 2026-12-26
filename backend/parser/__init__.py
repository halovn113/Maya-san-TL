"""
Import pipeline — parses EPUB, DOCX, SRT, ASS, VTT, TXT, PDF, CSV, JSON, PO, HTML, RTF, XLSX, ODS files
into structured content and builds translatable chunks.

Parsers with third-party dependencies (docx, ebooklib, PyPDF2, openpyxl, odfpy)
are imported lazily so a missing optional package never breaks importing an
unrelated parser (e.g. missing openpyxl must not break TXT import).
"""

import importlib
from typing import Any

_PARSER_MODULES: list[tuple[str, str]] = [
    ("parser.epub_parser", "EpubParser"),
    ("parser.srt_parser", "SrtParser"),
    ("parser.ass_parser", "AssParser"),
    ("parser.txt_parser", "TxtParser"),
    ("parser.docx_parser", "DocxParser"),
    ("parser.vtt_parser", "VttParser"),
    ("parser.pdf_parser", "PdfParser"),
    ("parser.chunk_builder", "ChunkBuilder"),
    ("parser.csv_parser", "CsvParser"),
    ("parser.json_parser", "JsonParser"),
    ("parser.po_parser", "PoParser"),
    ("parser.html_parser", "HtmlParser"),
    ("parser.rtf_parser", "RtfParser"),
    ("parser.xlsx_parser", "XlsxParser"),
    ("parser.ods_parser", "OdsParser"),
]


def __getattr__(name: str) -> Any:
    for module_name, class_name in _PARSER_MODULES:
        if name == class_name:
            mod = importlib.import_module(module_name)
            return getattr(mod, class_name)
    raise AttributeError(f"module 'parser' has no attribute {name!r}")


__all__ = [
    "EpubParser", "SrtParser", "AssParser", "TxtParser", "DocxParser",
    "VttParser", "PdfParser", "ChunkBuilder", "CsvParser", "JsonParser",
    "PoParser", "HtmlParser", "RtfParser", "XlsxParser", "OdsParser",
]
