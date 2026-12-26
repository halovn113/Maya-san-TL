"""
WebVTT exporter — creates VTT subtitle files from translated content.
"""

import logging
from pathlib import Path

logger = logging.getLogger("novelflow.export.vtt")


class VttExporter:
    """Exports translated content as WebVTT subtitles."""

    def export(
        self,
        chunks: list[dict],
        output_path: str | Path,
        mode: str = "translation_only",
    ) -> Path:
        """
        Export translated chunks to WebVTT format.

        Args:
            chunks: List of subtitle chunk dicts
            output_path: Output VTT file path
            mode: 'bilingual' or 'translation_only'

        Returns:
            Path to generated VTT
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        lines = ["WEBVTT", ""]
        entry_index = 0

        for chunk in chunks:
            items = chunk.get("items", [])
            translated = chunk.get("translated", False)

            for item in items:
                entry_index += 1

                # VTT uses dots in timestamps (not commas like SRT)
                start = item.get("start", "00:00:00.000").replace(",", ".")
                end = item.get("end", "00:00:00.000").replace(",", ".")

                if mode == "bilingual":
                    source = item.get("text", "")
                    trans = item.get("translation", "") if translated else ""
                    text = f"{source}\n{trans}"
                else:
                    text = item.get("translation", "") if translated else item.get("text", "")

                # Optional cue identifier
                lines.append(f"{entry_index}")
                lines.append(f"{start} --> {end}")
                lines.append(text)
                lines.append("")

        content = "\n".join(lines)
        output_path.write_text(content, encoding="utf-8")
        logger.info(f"VTT exported: {output_path} ({entry_index} entries)")
        return output_path
