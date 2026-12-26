"""
EPUB parser — extracts structured text content from EPUB novels.

Returns content organized by chapter/section with metadata.
"""

import logging
from pathlib import Path
from typing import Optional

from bs4 import BeautifulSoup
from ebooklib import epub, ITEM_DOCUMENT

logger = logging.getLogger("novelflow.parser.epub")


class EpubChapter:
    """A single chapter extracted from EPUB."""

    def __init__(self, index: int, title: str, paragraphs: list[str]):
        self.index = index
        self.title = title
        self.paragraphs = paragraphs  # list of text paragraphs

    def to_dict(self) -> dict:
        return {
            "index": self.index,
            "title": self.title,
            "paragraphs": self.paragraphs,
            "paragraph_count": len(self.paragraphs),
        }


class EpubParser:
    """Parses EPUB files into structured chapter content."""

    def parse(self, file_path: str | Path) -> dict:
        """
        Parse an EPUB file and return structured content.

        Returns:
            {
                "title": str,
                "author": str,
                "language": str,
                "chapters": [EpubChapter.to_dict(), ...],
                "total_paragraphs": int,
            }
        """
        file_path = Path(file_path)
        if not file_path.exists():
            raise FileNotFoundError(f"EPUB not found: {file_path}")

        book = epub.read_epub(str(file_path))
        title = self._get_metadata(book, "title", file_path.stem)
        author = self._get_metadata(book, "creator", "Unknown")
        language = self._get_metadata(book, "language", "unknown")

        chapters: list[EpubChapter] = []
        chapter_index = 0

        for item in book.get_items():
            if item.get_type() != ITEM_DOCUMENT:
                continue

            content = item.get_content().decode("utf-8", errors="replace")
            soup = BeautifulSoup(content, "html.parser")

            # Remove script/style tags
            for tag in soup(["script", "style", "nav", "head"]):
                tag.decompose()

            # Try to find chapter title
            chapter_title = self._find_title(soup, item.get_name(), chapter_index)

            # Extract paragraphs — look for <p>, <div> with text, <h1>-<h6>
            paragraphs = self._extract_paragraphs(soup)

            if paragraphs:
                chapters.append(
                    EpubChapter(chapter_index, chapter_title, paragraphs)
                )
                chapter_index += 1

        logger.info(
            f"Parsed EPUB '{title}': {len(chapters)} chapters, "
            f"{sum(len(c.paragraphs) for c in chapters)} paragraphs"
        )

        return {
            "title": title,
            "author": author,
            "language": language,
            "chapters": [c.to_dict() for c in chapters],
            "total_paragraphs": sum(len(c.paragraphs) for c in chapters),
        }

    def _get_metadata(self, book, key: str, default: str) -> str:
        """Safely extract Dublin Core metadata."""
        try:
            items = book.get_metadata("DC", key)
            if items:
                return str(items[0][0])
        except Exception:
            pass
        return default

    def _find_title(self, soup: BeautifulSoup, fallback: str, index: int) -> str:
        """Find a chapter title from heading tags."""
        for tag_name in ("h1", "h2", "h3"):
            tag = soup.find(tag_name)
            if tag and tag.get_text(strip=True):
                return tag.get_text(strip=True)
        # Try to extract meaningful name from file
        name = fallback.replace(".xhtml", "").replace(".html", "").replace("_", " ")
        if name and name not in ("index", "nav", "cover", "toc"):
            return name
        return f"Chapter {index + 1}"

    def _extract_paragraphs(self, soup: BeautifulSoup) -> list[str]:
        """Extract meaningful text paragraphs from HTML soup."""
        paragraphs: list[str] = []

        for tag in soup.find_all(["p", "div"]):
            text = tag.get_text(strip=True)
            # Skip empty, too short, or navigation-like content
            if not text or len(text) < 10:
                continue
            # Skip obvious nav/toc lines
            skip_patterns = ("table of contents", "table des matières", "目次")
            if any(text.lower().startswith(p) for p in skip_patterns):
                continue
            paragraphs.append(text)

        return paragraphs
