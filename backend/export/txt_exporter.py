"""
TXT exporter — plain text output of translated content.
"""

import logging
from pathlib import Path

logger = logging.getLogger("novelflow.export.txt")


class TxtExporter:
    """Exports translated content as plain text."""

    def export(
        self,
        chunks: list[dict],
        output_path: str | Path,
        mode: str = "translation_only",
    ) -> Path:
        """
        Export translated chunks to TXT.

        Args:
            chunks: List of chunk dicts
            output_path: Output TXT file path
            mode: 'bilingual' or 'translation_only'

        Returns:
            Path to generated TXT
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        lines: list[str] = []
        current_chapter = ""

        for chunk in chunks:
            ctx = chunk.get("context", {})
            chapter = ctx.get("chapter", "")
            if chapter and chapter != current_chapter:
                current_chapter = chapter
                lines.append(f"\n\n## {chapter}\n")

            items = chunk.get("items", [])
            translated = chunk.get("translated", False)

            for item in items:
                if mode == "bilingual":
                    source = item.get("text", "")
                    trans = item.get("translation", "")
                    lines.append(f"[SRC] {source}")
                    lines.append(f"[TRN] {trans}")
                    lines.append("")
                else:
                    text = item.get("translation", "") if translated else item.get("text", "")
                    if text:
                        lines.append(text)
                        lines.append("")

        content = "\n".join(lines)
        output_path.write_text(content, encoding="utf-8")
        logger.info(f"TXT exported: {output_path}")
        return output_path
