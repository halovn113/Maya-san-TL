"""
Import service — orchestrates file import, parsing, chunking, and storage.

Parsers are imported lazily: a missing optional package (e.g. openpyxl)
only raises when the user actually imports a file of that format, never
when importing a different format. When a dependency is missing we try
to auto-install it (see _deps.ensure_optional).
"""

import importlib
import logging
import shutil
import uuid
from pathlib import Path

from _deps import ensure_optional
from parser.chunk_builder import ChunkBuilder  # stdlib-only, safe to import eagerly

logger = logging.getLogger("novelflow.import_service")

# extension → (module_name, class_name, import_dep, content_type)
# `import_dep` is the name passed to ensure_optional (the installed import name
# of the third-party package, or None if only stdlib is needed).
_PARSER_SPECS: dict[str, tuple[str, str, str | None, str]] = {
    ".epub": ("parser.epub_parser", "EpubParser", "ebooklib", "novel"),
    ".srt": ("parser.srt_parser", "SrtParser", None, "subtitle"),
    ".ass": ("parser.ass_parser", "AssParser", None, "subtitle"),
    ".ssa": ("parser.ass_parser", "AssParser", None, "subtitle"),
    ".vtt": ("parser.vtt_parser", "VttParser", None, "subtitle"),
    ".txt": ("parser.txt_parser", "TxtParser", None, "novel"),
    ".md": ("parser.txt_parser", "TxtParser", None, "novel"),
    ".docx": ("parser.docx_parser", "DocxParser", "docx", "novel"),
    ".pdf": ("parser.pdf_parser", "PdfParser", "PyPDF2", "novel"),
    ".csv": ("parser.csv_parser", "CsvParser", None, "game"),
    ".json": ("parser.json_parser", "JsonParser", None, "game"),
    ".po": ("parser.po_parser", "PoParser", None, "game"),
    ".html": ("parser.html_parser", "HtmlParser", None, "docs"),
    ".htm": ("parser.html_parser", "HtmlParser", None, "docs"),
    ".rtf": ("parser.rtf_parser", "RtfParser", None, "docs"),
    ".xlsx": ("parser.xlsx_parser", "XlsxParser", "openpyxl", "game"),
    ".ods": ("parser.ods_parser", "OdsParser", "odf", "game"),
    ".yaml": ("parser.yaml_parser", "YamlParser", "yaml", "game"),
    ".yml": ("parser.yaml_parser", "YamlParser", "yaml", "game"),
    ".xml": ("parser.xml_parser", "XmlParser", None, "game"),
    ".ini": ("parser.ini_parser", "IniParser", None, "game"),
    ".properties": ("parser.ini_parser", "IniParser", None, "game"),
    ".rpy": ("parser.rpy_parser", "RpyParser", None, "game"),
    ".pptx": ("parser.pptx_parser", "PptxParser", None, "docs"),
    ".png": ("parser.image_parser", "ImageParser", None, "novel"),
    ".jpg": ("parser.image_parser", "ImageParser", None, "novel"),
    ".jpeg": ("parser.image_parser", "ImageParser", None, "novel"),
    ".webp": ("parser.image_parser", "ImageParser", None, "novel"),
    ".bmp": ("parser.image_parser", "ImageParser", None, "novel"),
}

# Cache of instantiated parser instances: (module_name, class_name) → instance.
_PARSER_CACHE: dict[tuple[str, str], object] = {}


def _load_parser(module_name: str, class_name: str, import_dep: str | None):
    """Import a parser class lazily, auto-installing its dependency if missing."""
    if import_dep and not ensure_optional(import_dep):
        # Dependency still missing after auto-install attempt — import will
        # raise the real ImportError from the submodule, which propagates up.
        pass
    mod = importlib.import_module(module_name)
    return getattr(mod, class_name)()


def _get_parser(ext: str):
    """Return (parser_instance, content_type) for the given extension."""
    spec = _PARSER_SPECS.get(ext.lower())
    if spec is None:
        return None, None
    module_name, class_name, import_dep, content_type = spec
    cache_key = (module_name, class_name)
    parser = _PARSER_CACHE.get(cache_key)
    if parser is None:
        parser = _load_parser(module_name, class_name, import_dep)
        _PARSER_CACHE[cache_key] = parser
    return parser, content_type


class ImportService:
    """Handles full import pipeline: copy → parse → chunk → store."""

    def __init__(self):
        self.chunk_builder = ChunkBuilder(max_items=20)

    def import_file(self, source_path: str | Path | None, project_root: str | Path, file_name: str | None = None, file_content: str | None = None) -> dict:
        """
        Import a file into a project.

        Steps:
        1. Copy file to project/source/
        2. Detect format and parse
        3. Build translation chunks
        4. Save chunks JSON to project/source/
        5. Return parsed data

        Returns:
            {
                "file_id": str,
                "original_name": str,
                "copied_path": str,
                "format": str,
                "parsed": {...},
                "chunks": {...},
                "chunks_file": str,
            }
        """
        source_path = Path(source_path) if source_path else None
        project_root = Path(project_root)

        # Determine source: either path (Electron) or content (browser)
        if source_path is None and file_content and file_name:
            # Browser mode: content is base64-encoded, decode and write
            import base64
            try:
                file_bytes = base64.b64decode(file_content, validate=True)
            except Exception as e:
                raise ValueError(f"Invalid base64 content: {e}")
            original_name = file_name
            ext = Path(original_name).suffix.lower()
        elif source_path:
            if not source_path.is_file():
                raise FileNotFoundError(f"Source file not found: {source_path}")
            original_name = source_path.name
            ext = source_path.suffix.lower()
        else:
            raise ValueError("Either file_path or (file_name + file_content) must be provided")

        if not original_name or Path(original_name).name != original_name or any(c in original_name for c in "\\/\x00:"):
            raise ValueError("Invalid import filename")
        if (source_path and source_path.stat().st_size == 0) or (source_path is None and not file_bytes):
            raise ValueError("Cannot import an empty file")

        if ext not in _PARSER_SPECS:
            raise ValueError(f"Unsupported file format: {ext}")

        from parser.source_document import SUPPORTED, read_document
        content_type = _PARSER_SPECS[ext][3]
        parser = None
        if ext.lstrip(".") not in SUPPORTED:
            parser, content_type = _get_parser(ext)
            if parser is None:
                raise NotImplementedError(f"Parser for {ext} not yet implemented")

        # Generate unique file ID
        file_id = str(uuid.uuid4())[:8]
        dest_dir = project_root / "source"
        dest_dir.mkdir(parents=True, exist_ok=True)

        # Copy with safe filename
        safe_name = f"{file_id}_{original_name}"
        dest_path = dest_dir / safe_name

        if source_path:
            shutil.copy2(source_path, dest_path)
        else:
            dest_path.write_bytes(file_bytes)
        logger.info(f"Copied {original_name} → {dest_path}")

        # Parse
        logger.info(f"Parsing {dest_path}")
        try:
            manifest, source_items = read_document(dest_path)
            parsed = {"items": source_items, "paragraphs": [i["text"] for i in source_items]} if manifest["preserves_source"] else parser.parse(str(dest_path))
            if manifest["preserves_source"] and not source_items:
                raise ValueError("No safely translatable text found in this document")
        except Exception:
            dest_path.unlink(missing_ok=True)
            raise

        # Build chunks
        if manifest["preserves_source"]:
            chunks = self.chunk_builder.from_items(parsed, content_type)
        elif content_type == "novel":
            chunks = self.chunk_builder.from_epub(parsed) if ext == ".epub" else self.chunk_builder.from_txt(parsed)
        elif content_type == "subtitle":
            chunks = self.chunk_builder.from_subtitles(parsed, ext.lstrip("."))
        else:
            # game, docs — use generic from_items
            chunks = self.chunk_builder.from_items(parsed, content_type)

        chunks["source_document"] = manifest

        # Save chunks JSON
        chunks_file = dest_dir / f"{file_id}_chunks.json"
        self.chunk_builder.save_json(chunks, chunks_file)

        return {
            "file_id": file_id,
            "original_name": original_name,
            "copied_path": str(dest_path),
            "format": ext.lstrip("."),
            "content_type": content_type,
            "parsed": parsed,
            "chunks": chunks,
            "chunks_file": str(chunks_file),
        }

    def list_source_files(self, project_root: str | Path) -> list[dict]:
        """List imported source files for a project."""
        source_dir = Path(project_root) / "source"
        if not source_dir.exists():
            return []

        files: list[dict] = []
        for f in source_dir.iterdir():
            if not f.is_file():
                continue
            name = f.name
            # Skip chunks JSON and other metadata files
            if name.endswith("_chunks.json") or name == "config.json":
                continue
            files.append({
                "name": name,
                "path": str(f),
                "size": f.stat().st_size,
                "format": f.suffix.lstrip("."),
            })

        return sorted(files, key=lambda x: x["name"])

    def load_chunks(self, project_root: str | Path, file_id: str) -> dict:
        """Load previously generated chunks for a file."""
        chunks_file = Path(project_root) / "source" / f"{file_id}_chunks.json"
        if not chunks_file.exists():
            raise FileNotFoundError(f"Chunks file not found: {chunks_file}")
        return self.chunk_builder.load_json(chunks_file)


_import_service: ImportService | None = None


def get_import_service() -> ImportService:
    global _import_service
    if _import_service is None:
        _import_service = ImportService()
    return _import_service
