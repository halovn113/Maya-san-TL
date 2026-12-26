"""
Markdown exporter — formatted markdown output of translated content.

Supports bilingual (blockquote source + translation) and translation-only modes.
"""

import logging
from pathlib import Path

logger = logging.getLogger("novelflow.export.markdown")


class MarkdownExporter:
    """Exports translated content as Markdown."""

    def export(
        self,
        chunks: list[dict],
        output_path: str | Path,
        title: str = "Translation",
        mode: str = "bilingual",
    ) -> Path:
        """
        Export translated chunks to Markdown.

        Args:
            chunks: List of chunk dicts
            output_path: Output MD file path
            title: Document title
            mode: 'bilingual' or 'translation_only'

        Returns:
            Path to generated Markdown
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        lines = [f"# {title}\n"]
        current_chapter = ""

        for chunk in chunks:
            ctx = chunk.get("context", {})
            chapter = ctx.get("chapter", "")

            if chapter and chapter != current_chapter:
                current_chapter = chapter
                lines.append(f"\n## {chapter}\n")

            items = chunk.get("items", [])
            translated = chunk.get("translated", False)

            for item in items:
                if mode == "bilingual":
                    source = item.get("text", "")
                    trans = item.get("translation", "")
                    lines.append(f"> {source}\n")
                    lines.append(f"{trans}\n")
                else:
                    text = item.get("translation", "") if translated else item.get("text", "")
                    if text:
                        lines.append(f"{text}\n")

        content = "\n".join(lines)
        output_path.write_text(content, encoding="utf-8")
        logger.info(f"Markdown exported: {output_path}")
        return output_path
