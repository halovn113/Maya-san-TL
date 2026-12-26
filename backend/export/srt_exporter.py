"""
SRT exporter — creates SRT subtitle files from translated content.

Preserves original timestamps, replaces text with translations.
"""

import logging
from pathlib import Path

logger = logging.getLogger("novelflow.export.srt")


class SrtExporter:
    """Exports translated content as SRT subtitles."""

    def export(
        self,
        chunks: list[dict],
        output_path: str | Path,
        mode: str = "translation_only",
    ) -> Path:
        """
        Export translated chunks to SRT format.

        Args:
            chunks: List of subtitle chunk dicts with items containing
                    index, start, end, text, translation fields
            output_path: Output SRT file path
            mode: 'bilingual' (source\\ntranslation) or 'translation_only'

        Returns:
            Path to generated SRT
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        blocks: list[str] = []
        entry_index = 0

        for chunk in chunks:
            items = chunk.get("items", [])
            translated = chunk.get("translated", False)

            for item in items:
                entry_index += 1
                start = item.get("start", "00:00:00,000")
                end = item.get("end", "00:00:00,000")

                if mode == "bilingual":
                    source = item.get("text", "")
                    trans = item.get("translation", "") if translated else ""
                    text = f"{source}\n{trans}"
                else:
                    from export.subtitle_wrap import wrap_subtitle_line
                    raw_text = item.get("translation", "") if translated else item.get("text", "")
                    text = wrap_subtitle_line(raw_text, max_chars_per_line=42, line_break="\n")

                # Clean timestamps for SRT format (use comma)
                start_srt = start.replace(".", ",")
                end_srt = end.replace(".", ",")

                blocks.append(f"{entry_index}\n{start_srt} --> {end_srt}\n{text}")

        content = "\n\n".join(blocks) + "\n"
        output_path.write_text(content, encoding="utf-8")
        logger.info(f"SRT exported: {output_path} ({entry_index} entries)")
        return output_path
