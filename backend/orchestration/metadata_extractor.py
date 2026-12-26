"""
Auto-extract project cover image and short synopsis from the first imported file.
Supports EPUB, PDF (page 1 thumbnail via PyMuPDF), images, and text-based formats.
Never raises — failures are logged and skipped safely.
"""

from __future__ import annotations

import logging
import re
import shutil
import zipfile
from pathlib import Path
from typing import Optional

logger = logging.getLogger("novelflow.metadata_extractor")

_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def _clean_synopsis(text: str, max_len: int = 240) -> str:
    text = _HTML_TAG_RE.sub(" ", text or "")
    text = _WS_RE.sub(" ", text).strip()
    if len(text) <= max_len:
        return text
    cut = text[:max_len].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return (cut or text[:max_len]) + "…"


def _extract_epub_cover(epub_path: Path, project_root: Path) -> Optional[str]:
    try:
        with zipfile.ZipFile(epub_path, "r") as zf:
            names = zf.namelist()
            img_candidates = [
                n for n in names
                if Path(n).suffix.lower() in _IMAGE_EXTS and not n.startswith("__MACOSX")
            ]
            if not img_candidates:
                return None
            # Prefer filenames containing 'cover'
            chosen = next((n for n in img_candidates if "cover" in Path(n).name.lower()), None)
            if not chosen:
                # Otherwise pick the largest image > 4 KB (usually cover/title illustration)
                sized = [(zf.getinfo(n).file_size, n) for n in img_candidates]
                sized.sort(reverse=True)
                chosen = sized[0][1] if sized and sized[0][0] >= 4096 else img_candidates[0]
            ext = Path(chosen).suffix.lower()
            if ext == ".jpeg":
                ext = ".jpg"
            dest = project_root / f"cover{ext}"
            dest.write_bytes(zf.read(chosen))
            return dest.name
    except Exception as e:
        logger.debug("EPUB cover extraction skipped: %s", e)
        return None


def _extract_pdf_cover(pdf_path: Path, project_root: Path) -> Optional[str]:
    try:
        import fitz  # PyMuPDF
        doc = fitz.open(str(pdf_path))
        try:
            if len(doc) == 0:
                return None
            page = doc[0]
            # Render compact cover thumbnail (~360-480px wide)
            scale = min(1.6, 420.0 / max(page.rect.width, 1.0))
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
            dest = project_root / "cover.jpg"
            pix.save(str(dest), jpg_quality=85)
            return dest.name
        finally:
            doc.close()
    except Exception as e:
        logger.debug("PDF cover extraction skipped: %s", e)
        return None


def _extract_synopsis_from_chunks(parsed: Optional[dict], chunks: Optional[dict]) -> Optional[str]:
    # 1. Explicit metadata description (e.g. EPUB dc:description)
    if isinstance(parsed, dict):
        meta = parsed.get("metadata") or {}
        if isinstance(meta, dict):
            raw_desc = meta.get("description") or meta.get("summary") or ""
            if isinstance(raw_desc, str) and len(raw_desc.strip()) >= 20:
                return _clean_synopsis(raw_desc)

    # 2. First meaningful narrative paragraph(s) from chunks
    chunk_list = (chunks or {}).get("chunks") if isinstance(chunks, dict) else None
    if not isinstance(chunk_list, list):
        return None

    picked: list[str] = []
    total_len = 0
    for ch in chunk_list[:3]:
        for item in (ch.get("items") or []):
            txt = (item.get("text") or "").strip() if isinstance(item, dict) else ""
            # Skip short headers, TOC bullets, page numbers
            if len(txt) < 35:
                continue
            if txt.lower().startswith(("table of contents", "mục lục", "chapter ", "chương ")):
                continue
            picked.append(txt)
            total_len += len(txt)
            if total_len >= 220 or len(picked) >= 2:
                return _clean_synopsis(" ".join(picked))

    if picked:
        return _clean_synopsis(" ".join(picked))
    return None


def auto_extract_project_metadata(
    project_root: Path,
    file_path: Path,
    existing_metadata: Optional[dict] = None,
    parsed: Optional[dict] = None,
    chunks: Optional[dict] = None,
) -> dict:
    """Extract missing cover and/or synopsis from an imported file.

    Returns a dict containing only newly populated keys ('cover', 'description').
    """
    existing = existing_metadata or {}
    updates: dict[str, str] = {}

    # Cover extraction (only if project doesn't already have one)
    if not existing.get("cover") and file_path.is_file():
        ext = file_path.suffix.lower()
        cover_name: Optional[str] = None
        if ext == ".epub":
            cover_name = _extract_epub_cover(file_path, project_root)
        elif ext == ".pdf":
            cover_name = _extract_pdf_cover(file_path, project_root)
        elif ext in _IMAGE_EXTS:
            try:
                norm_ext = ".jpg" if ext == ".jpeg" else ext
                dest = project_root / f"cover{norm_ext}"
                shutil.copy2(file_path, dest)
                cover_name = dest.name
            except Exception as e:
                logger.debug("Image cover copy skipped: %s", e)
        if cover_name:
            updates["cover"] = cover_name

    # Synopsis extraction (only if project doesn't already have a description)
    if not (existing.get("description") or "").strip():
        synopsis = _extract_synopsis_from_chunks(parsed, chunks)
        if synopsis:
            updates["description"] = synopsis

    return updates
