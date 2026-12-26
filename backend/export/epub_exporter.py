"""
EPUB exporter — creates EPUB files from translated content.

Preserves original chapter structure and creates a bilingual
or translation-only EPUB output.
"""

import logging
import uuid
import html
import os
import tempfile
from pathlib import Path

from ebooklib import epub

logger = logging.getLogger("novelflow.export.epub")


class EpubExporter:
    """Exports translated content as EPUB."""

    def export(
        self,
        chunks: list[dict],
        output_path: str | Path,
        title: str = "Translation",
        author: str = "NovelFlow AI",
        language: str = "en",
        mode: str = "translation_only",  # "bilingual" | "translation_only"
        book_structure: dict | None = None,
    ) -> Path:
        """
        Export translated chunks to EPUB.

        Args:
            chunks: List of chunk dicts with translated items
            output_path: Output EPUB file path
            title: Book title
            author: Author name
            language: Target language code
            mode: 'bilingual' (source + translation) or 'translation_only'

        Returns:
            Path to generated EPUB
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        book = epub.EpubBook()
        book.set_identifier(str(uuid.uuid4()))
        book.set_title(title)
        book.set_language(language)
        book.add_author(author)

        # Build chapters from chunks
        spine = ["nav"]
        toc = []

        if book_structure is not None:
            if mode != 'translation_only':
                raise ValueError('Structured EPUB export supports translation-only mode')
            sections = []
            for block in book_structure['blocks']:
                if block['kind'] == 'heading':
                    sections.append({'id': block['id'], 'title': block['text'], 'blocks': []})
                elif not sections:
                    sections.append({'id': 'preamble', 'title': title, 'blocks': [block]})
                else:
                    sections[-1]['blocks'].append(block)
            for index, section in enumerate(sections):
                chapter = epub.EpubHtml(title=section['title'], file_name=f'section_{index + 1}.xhtml', lang=language)
                anchor = section['id']
                content = f'<h2 id="{anchor}">{html.escape(section["title"])}</h2>'
                content += ''.join(f'<p>{html.escape(block["text"])}</p>' for block in section['blocks'])
                chapter.content = content
                book.add_item(chapter)
                spine.append(chapter)
                toc.append(epub.Link(f'{chapter.file_name}#{anchor}', section['title'], anchor))
            chapters = {}
        else:
            chapters = self._group_by_chapter(chunks)

        for ch_idx, (chapter_title, chapter_chunks) in enumerate(chapters.items()):
            chapter = epub.EpubHtml(
                title=chapter_title or f"Chapter {ch_idx + 1}",
                file_name=f"chapter_{ch_idx + 1}.xhtml",
                lang=language,
            )

            content_parts = [f"<h2>{html.escape(chapter_title or f'Chapter {ch_idx + 1}')}</h2>"]

            for chunk in chapter_chunks:
                items = chunk.get("items", [])
                translated = chunk.get("translated", False)

                for item in items:
                    if mode == "bilingual":
                        source = item.get("text", "")
                        trans = item.get("translation", "")
                        content_parts.append(
                            f'<p class="source">{html.escape(source)}</p>\n'
                            f'<p class="translation">{html.escape(trans)}</p>'
                        )
                    else:
                        text = item.get("translation", "") if translated else item.get("text", "")
                        content_parts.append(f"<p>{html.escape(text)}</p>")

                # Separator between chunks
                content_parts.append("<hr/>")

            chapter.content = "\n".join(content_parts)
            book.add_item(chapter)
            spine.append(chapter)
            toc.append(chapter)

        # Add CSS
        css = epub.EpubItem(
            uid="style",
            file_name="style/default.css",
            media_type="text/css",
            content="""
                body { font-family: serif; line-height: 1.8; margin: 2em; }
                p { margin: 0.5em 0; }
                p.source { color: #444; font-style: italic; }
                p.translation { color: #000; }
                h2 { margin-top: 2em; }
                hr { border: none; border-top: 1px solid #ddd; margin: 1em 0; }
            """,
        )
        book.add_item(css)

        # Navigation
        book.toc = toc
        book.add_item(epub.EpubNcx())
        book.add_item(epub.EpubNav())
        book.spine = spine

        # Write
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=output_path.parent, suffix='.epub', delete=False) as handle:
                temporary = Path(handle.name)
            epub.write_epub(str(temporary), book)
            os.replace(temporary, output_path)
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)
        logger.info(f"EPUB exported: {output_path}")
        return output_path

    def _group_by_chapter(self, chunks: list[dict]) -> dict[str, list[dict]]:
        """Group chunks by their chapter context."""
        chapters: dict[str, list[dict]] = {}
        current_chapter = "Chapter 1"

        for chunk in chunks:
            ctx = chunk.get("context", {})
            chapter = ctx.get("chapter", "")
            if chapter:
                current_chapter = chapter
            chapters.setdefault(current_chapter, []).append(chunk)

        return chapters
