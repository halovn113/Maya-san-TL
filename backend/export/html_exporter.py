"""
HTML exporter — semantic HTML5 output of translated content.

Supports bilingual and translation-only modes. Uses html.escape for all text.
"""

import logging
from html import escape
from pathlib import Path

logger = logging.getLogger("novelflow.export.html")


class HtmlExporter:
    """Exports translated content as a standalone HTML5 document."""

    def export(
        self,
        chunks: list[dict],
        output_path: str | Path,
        *,
        mode: str = "translation_only",
        title: str = "Translation",
        language: str = "vi",
        **_ignored,
    ) -> Path:
        """
        Export translated chunks to a standalone HTML file.

        Args:
            chunks: List of chunk dicts
            output_path: Output HTML file path
            mode: 'bilingual' or 'translation_only'
            title: Document title / <h1> heading
            language: html lang attribute value

        Returns:
            Path to generated HTML
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        parts: list[str] = []
        parts.append("<!DOCTYPE html>")
        parts.append(f'<html lang="{escape(language, quote=True)}">')
        parts.append("<head>")
        parts.append('<meta charset="utf-8">')
        parts.append(f"<title>{escape(title)}</title>")
        parts.append("</head>")
        parts.append("<body>")
        parts.append(f"<h1>{escape(title)}</h1>")

        current_chapter = ""

        for chunk in chunks:
            ctx = chunk.get("context", {})
            chapter = ctx.get("chapter", "")

            if chapter and chapter != current_chapter:
                current_chapter = chapter
                parts.append(f"<h2>{escape(chapter)}</h2>")

            items = chunk.get("items", [])
            translated = chunk.get("translated", False)

            for item in items:
                if mode == "bilingual":
                    source = escape(item.get("text", ""))
                    target = escape(item.get("translation", "") if translated else item.get("text", ""))
                    parts.append('<div class="i">')
                    parts.append(f'<p class="src">{source}</p>')
                    parts.append(f'<p class="trn">{target}</p>')
                    parts.append("</div>")
                else:
                    text = item.get("translation", "") if translated else item.get("text", "")
                    parts.append(f"<p>{escape(text)}</p>")

        parts.append("</body>")
        parts.append("</html>")

        output_path.write_text("\n".join(parts), encoding="utf-8")
        logger.info(f"HTML exported: {output_path}")
        return output_path
