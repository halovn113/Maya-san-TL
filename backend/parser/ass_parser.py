"""
ASS/SSA subtitle parser — extracts styled dialogue lines with metadata.

ASS format:
    [Events]
    Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
    Dialogue: 0,0:00:01.00,0:00:04.00,Default,,0,0,0,,Hello, how are you?
"""

import logging
import re
from pathlib import Path

logger = logging.getLogger("novelflow.parser.ass")


class AssEntry:
    """A single ASS dialogue entry."""

    def __init__(
        self,
        index: int,
        start: str,
        end: str,
        style: str,
        name: str,
        text: str,
        raw_line: str,
    ):
        self.index = index
        self.start = start
        self.end = end
        self.style = style
        self.name = name  # character name / actor
        self.text = self._clean_tags(text)
        self.raw_line = raw_line

    @staticmethod
    def _clean_tags(text: str) -> str:
        """Remove ASS override tags like {\\i1}, {\\b0}, etc."""
        return re.sub(r"\{[^}]*\}", "", text).strip()

    def to_dict(self) -> dict:
        return {
            "index": self.index,
            "start": self.start,
            "end": self.end,
            "style": self.style,
            "name": self.name,
            "text": self.text,
        }


class AssParser:
    """Parses ASS/SSA subtitle files."""

    DIALOGUE_RE = re.compile(
        r"^Dialogue:\s*"
        r"(\d+),\s*"  # Layer
        r"([^,]+),\s*"  # Start
        r"([^,]+),\s*"  # End
        r"([^,]*),\s*"  # Style
        r"([^,]*),\s*"  # Name/Actor
        r"(\d+),\s*"  # MarginL
        r"(\d+),\s*"  # MarginR
        r"(\d+),\s*"  # MarginV
        r"([^,]*),\s*"  # Effect
        r"(.*)"  # Text
    )

    def parse(self, file_path: str | Path) -> dict:
        """
        Parse an ASS file and return structured subtitle data.

        Returns:
            {
                "entries": [AssEntry.to_dict(), ...],
                "total_entries": int,
                "styles": [...],
                "info": {...},
            }
        """
        file_path = Path(file_path)
        if not file_path.exists():
            raise FileNotFoundError(f"ASS not found: {file_path}")

        content = file_path.read_text(encoding="utf-8-sig")
        entries, info, styles = self._parse_content(content)

        logger.info(f"Parsed ASS: {len(entries)} dialogue entries")
        return {
            "entries": [e.to_dict() for e in entries],
            "total_entries": len(entries),
            "info": info,
            "styles": styles,
        }

    def _parse_content(self, content: str) -> tuple[list[AssEntry], dict, list[str]]:
        """Parse full ASS content."""
        entries: list[AssEntry] = []
        info: dict = {}
        styles: list[str] = []
        current_section = ""
        format_fields: list[str] = []

        for line in content.split("\n"):
            line = line.strip()

            # Track sections
            if line.startswith("[") and line.endswith("]"):
                current_section = line[1:-1].lower()
                continue

            if current_section == "script info":
                if ":" in line:
                    key, _, val = line.partition(":")
                    info[key.strip().lower()] = val.strip()
                continue

            if current_section == "v4+ styles" or current_section == "v4 styles":
                if line.lower().startswith("style:"):
                    parts = line.split(",", 1)
                    if len(parts) > 1:
                        styles.append(parts[0].replace("Style:", "").strip())
                continue

            if current_section != "events":
                continue

            # Track format definition
            if line.lower().startswith("format:"):
                format_fields = [
                    f.strip() for f in line.split(":", 1)[1].split(",")
                ]
                continue

            # Parse dialogue
            if line.lower().startswith("dialogue:"):
                match = self.DIALOGUE_RE.match(line)
                if match:
                    groups = match.groups()
                    start = groups[1].strip()
                    end = groups[2].strip()
                    style = groups[3].strip()
                    name = groups[4].strip()
                    text = groups[9].strip()

                    if text:  # skip empty dialogues
                        entries.append(
                            AssEntry(
                                len(entries),
                                start,
                                end,
                                style,
                                name,
                                text,
                                line,
                            )
                        )

        return entries, info, styles

    def to_ass(
        self, entries: list[AssEntry], original_content: str
    ) -> str:
        """Reconstruct ASS file with translated text (preserves formatting)."""
        output_lines: list[str] = []
        entry_idx = 0

        for line in original_content.split("\n"):
            if line.lower().startswith("dialogue:") and entry_idx < len(entries):
                # Replace text portion with translated text
                match = self.DIALOGUE_RE.match(line.strip())
                if match:
                    parts = line.strip().split(",", 9)
                    if len(parts) == 10:
                        parts[9] = entries[entry_idx].text
                        output_lines.append(",".join(parts))
                        entry_idx += 1
                        continue
            output_lines.append(line)

        return "\n".join(output_lines)
