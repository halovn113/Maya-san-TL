"""
ASS exporter — creates ASS/SSA subtitle files from translated content.

Preserves original styles, speaker names, and formatting.
"""

import logging
from pathlib import Path

logger = logging.getLogger("novelflow.export.ass")


class AssExporter:
    """Exports translated content as ASS subtitles."""

    def export(
        self,
        chunks: list[dict],
        output_path: str | Path,
        original_ass_path: str | Path | None = None,
        mode: str = "translation_only",
    ) -> Path:
        """
        Export translated chunks to ASS format.

        Args:
            chunks: List of subtitle chunk dicts
            output_path: Output ASS file path
            original_ass_path: Path to original ASS file (to preserve header/styles)
            mode: 'bilingual' or 'translation_only'

        Returns:
            Path to generated ASS
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # Build header if we have an original
        header_lines: list[str] = []
        if original_ass_path:
            original = Path(original_ass_path)
            if original.exists():
                content = original.read_text(encoding="utf-8-sig")
                in_events = False
                for line in content.split("\n"):
                    if line.strip().lower().startswith("[events]"):
                        in_events = True
                        header_lines.append(line)
                        continue
                    if in_events:
                        if line.strip().lower().startswith("format:"):
                            header_lines.append(line)
                        elif line.strip().lower().startswith("dialogue:"):
                            break  # stop at first dialogue
                        else:
                            header_lines.append(line)
                    else:
                        header_lines.append(line)
        else:
            # Default ASS header
            header_lines = [
                "[Script Info]",
                "Title: NovelFlow AI Translation",
                "ScriptType: v4.00+",
                "WrapStyle: 0",
                "PlayResX: 1920",
                "PlayResY: 1080",
                "",
                "[V4+ Styles]",
                "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
                "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
                "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
                "Alignment, MarginL, MarginR, MarginV, Encoding",
                "Style: Default,Arial,20,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,"
                "0,0,0,0,100,100,0,0,1,2,2,2,10,10,10,1",
                "",
                "[Events]",
                "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
            ]

        # Build dialogue lines
        dialogue_lines: list[str] = []
        entry_index = 0

        for chunk in chunks:
            items = chunk.get("items", [])
            translated = chunk.get("translated", False)

            for item in items:
                entry_index += 1
                start = item.get("start", "0:00:00.00")
                end = item.get("end", "0:00:00.00")
                speaker = item.get("speaker", "")
                style = item.get("style", "Default")

                if mode == "bilingual":
                    source = item.get("text", "").replace("\n", "\\N")
                    trans = item.get("translation", "").replace("\n", "\\N") if translated else ""
                    text = f"{source}\\N{trans}"
                else:
                    text = item.get("translation", "") if translated else item.get("text", "")
                    text = text.replace("\n", "\\N")

                dialogue_lines.append(
                    f"Dialogue: 0,{start},{end},{style},{speaker},0,0,0,,{text}"
                )

        content = "\n".join(header_lines) + "\n" + "\n".join(dialogue_lines)
        output_path.write_text(content, encoding="utf-8")
        logger.info(f"ASS exported: {output_path} ({entry_index} entries)")
        return output_path
