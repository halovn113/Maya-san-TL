"""
SRT subtitle parser — extracts dialogue lines with timestamps.

SRT format:
    1
    00:00:01,000 --> 00:00:04,000
    Hello, how are you?

    2
    00:00:05,000 --> 00:00:08,000
    I'm fine, thank you.
"""

import logging
import re
from pathlib import Path

logger = logging.getLogger("novelflow.parser.srt")

# Regex: 00:00:01,000 --> 00:00:04,000
TIMESTAMP_RE = re.compile(
    r"(\d{2}:\d{2}:\d{2}[,.]\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2}[,.]\d{3})"
)


class SrtEntry:
    """A single subtitle entry."""

    def __init__(
        self,
        index: int,
        start: str,
        end: str,
        text: str,
    ):
        self.index = index
        self.start = start
        self.end = end
        self.text = text  # can be multiline

    def to_dict(self) -> dict:
        return {
            "index": self.index,
            "start": self.start,
            "end": self.end,
            "text": self.text,
        }


class SrtParser:
    """Parses SRT subtitle files."""

    def parse(self, file_path: str | Path) -> dict:
        """
        Parse an SRT file and return structured subtitle data.

        Returns:
            {
                "entries": [SrtEntry.to_dict(), ...],
                "total_entries": int,
                "source_language": str,
            }
        """
        file_path = Path(file_path)
        if not file_path.exists():
            raise FileNotFoundError(f"SRT not found: {file_path}")

        content = file_path.read_text(encoding="utf-8-sig")
        entries = self._parse_entries(content)

        logger.info(f"Parsed SRT: {len(entries)} subtitle entries")
        return {
            "entries": [e.to_dict() for e in entries],
            "total_entries": len(entries),
        }

    def _parse_entries(self, content: str) -> list[SrtEntry]:
        """Parse raw SRT content into entries."""
        entries: list[SrtEntry] = []
        blocks = content.strip().split("\n\n")

        for block in blocks:
            lines = [l.strip() for l in block.strip().split("\n") if l.strip()]
            if len(lines) < 2:
                continue

            # Line 0: index number
            try:
                index = int(lines[0])
            except ValueError:
                # Might start directly with timestamp
                index = len(entries) + 1

            # Find timestamp line
            ts_line_idx = 1 if index == int(lines[0]) else 0
            match = TIMESTAMP_RE.search(lines[ts_line_idx] if ts_line_idx < len(lines) else "")
            if not match:
                # Try the next line
                for i, line in enumerate(lines):
                    match = TIMESTAMP_RE.search(line)
                    if match:
                        ts_line_idx = i
                        break

            if not match:
                continue

            start = match.group(1).replace(",", ".")
            end = match.group(2).replace(",", ".")

            # Remaining lines are text
            text_lines = lines[ts_line_idx + 1:]
            text = "\n".join(text_lines)

            if text:
                entries.append(SrtEntry(index, start, end, text))

        return entries

    def to_srt(self, entries: list[SrtEntry]) -> str:
        """Convert entries back to SRT format."""
        blocks: list[str] = []
        for e in entries:
            start = e.start.replace(".", ",")
            end = e.end.replace(".", ",")
            blocks.append(f"{e.index}\n{start} --> {end}\n{e.text}")
        return "\n\n".join(blocks) + "\n"
