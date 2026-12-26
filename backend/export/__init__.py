"""
Export system — EPUB, DOCX, SRT, ASS, VTT, TXT, Markdown, PDF, HTML, RTF, CSV, JSON, PO, XLSX, ODS exporters.
All exporters support bilingual and translation-only modes.

Submodules with third-party dependencies (docx, ebooklib, openpyxl, odfpy,
reportlab) are imported lazily so a missing optional package never breaks
importing an unrelated exporter (e.g. missing openpyxl must not break TXT/PDF
export).
"""

import importlib
from typing import Any

# (module_name, class_name) — imported lazily by _get_exporter().
_EXPORT_MODULES: list[tuple[str, str]] = [
    ("export.epub_exporter", "EpubExporter"),
    ("export.docx_exporter", "DocxExporter"),
    ("export.txt_exporter", "TxtExporter"),
    ("export.markdown_exporter", "MarkdownExporter"),
    ("export.pdf_exporter", "PdfExporter"),
    ("export.srt_exporter", "SrtExporter"),
    ("export.ass_exporter", "AssExporter"),
    ("export.vtt_exporter", "VttExporter"),
    ("export.csv_exporter", "CsvExporter"),
    ("export.json_exporter", "JsonExporter"),
    ("export.po_exporter", "PoExporter"),
    ("export.html_exporter", "HtmlExporter"),
    ("export.rtf_exporter", "RtfExporter"),
    ("export.xlsx_exporter", "XlsxExporter"),
    ("export.ods_exporter", "OdsExporter"),
    ("export.yaml_exporter", "YamlExporter"),
    ("export.xml_exporter", "XmlExporter"),
    ("export.ini_exporter", "IniExporter"),
    ("export.rpy_exporter", "RpyExporter"),
    ("export.pptx_exporter", "PptxExporter"),
]


def _get_exporter(module_name: str, class_name: str) -> Any:
    """Import a single exporter class lazily."""
    mod = importlib.import_module(module_name)
    return getattr(mod, class_name)


def __getattr__(name: str) -> Any:
    """Lazily resolve exporter classes as they are accessed.

    Keeps `from export import XlsxExporter` working while avoiding eager
    import of third-party packages at `import export` time.
    """
    for module_name, class_name in _EXPORT_MODULES:
        if name == class_name:
            return _get_exporter(module_name, class_name)
    raise AttributeError(f"module 'export' has no attribute {name!r}")


__all__ = [
    "EpubExporter", "DocxExporter", "TxtExporter", "MarkdownExporter",
    "PdfExporter", "SrtExporter", "AssExporter", "VttExporter",
    "CsvExporter", "JsonExporter", "PoExporter", "HtmlExporter",
    "RtfExporter", "XlsxExporter", "OdsExporter",
    "YamlExporter", "XmlExporter", "IniExporter", "RpyExporter", "PptxExporter",
]