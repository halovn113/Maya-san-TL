"""
WebVTT subtitle parser — extracts timed text from VTT files.

VTT format:
    WEBVTT

    00:00:01.000 --> 00:00:04.000
    Hello, how are you?

    00:00:05.000 --> 00:00:08.000
    I'm fine, thank you.
"""

import logging
import re
from pathlib import Path

logger = logging.getLogger("novelflow.parser.vtt")

TIMESTAMP_RE = re.compile(
    r"(\d{2}:\d{2}:\d{2}\.\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2}\.\d{3})"
)


class VttEntry:
    """A single VTT subtitle entry."""

    def __init__(self, index: int, start: str, end: str, text: str):
        self.index = index
        self.start = start
        self.end = end
        self.text = text

    def to_dict(self) -> dict:
        return {
            "index": self.index,
            "start": self.start,
            "end": self.end,
            "text": self.text,
        }


class VttParser:
    """Parses WebVTT subtitle files."""

    def parse(self, file_path: str | Path) -> dict:
        """
        Parse a VTT file.

        Returns:
            {
                "entries": [VttEntry.to_dict(), ...],
                "total_entries": int,
                "header": str,
            }
        """
        file_path = Path(file_path)
        if not file_path.exists():
            raise FileNotFoundError(f"VTT not found: {file_path}")

        content = file_path.read_text(encoding="utf-8-sig")
        lines = content.strip().split("\n")

        header = ""
        entries: list[VttEntry] = []
        current_text: list[str] = []
        current_start = ""
        current_end = ""
        index = 0

        for line in lines:
            stripped = line.strip()

            # WEBVTT header
            if stripped.upper().startswith("WEBVTT") and index == 0:
                header = stripped
                continue

            # Skip metadata/note lines before the first cue
            if index == 0:
                if not TIMESTAMP_RE.match(stripped):
                    continue
                index = 1  # first timestamp found, stop skipping text

            # Timestamp line
            match = TIMESTAMP_RE.match(stripped)
            if match:
                # Save previous entry
                if current_text:
                    entries.append(
                        VttEntry(
                            len(entries),
                            current_start,
                            current_end,
                            "\n".join(current_text),
                        )
                    )
                current_start = match.group(1)
                current_end = match.group(2)
                current_text = []
                continue

            # Empty line = end of cue
            if not stripped:
                if current_text:
                    entries.append(
                        VttEntry(
                            len(entries),
                            current_start,
                            current_end,
                            "\n".join(current_text),
                        )
                    )
                current_start = ""
                current_end = ""
                current_text = []
                continue

            # Text content
            if current_start:
                # Strip VTT tags like <c>, <v>, etc.
                clean = re.sub(r"<[^>]+>", "", stripped)
                current_text.append(clean)

        # Last entry
        if current_text:
            entries.append(
                VttEntry(
                    len(entries),
                    current_start,
                    current_end,
                    "\n".join(current_text),
                )
            )

        logger.info(f"Parsed VTT: {len(entries)} entries")
        return {
            "entries": [e.to_dict() for e in entries],
            "total_entries": len(entries),
            "header": header,
        }

    def to_vtt(self, entries: list[VttEntry], header: str = "WEBVTT") -> str:
        """Convert entries back to VTT format."""
        lines = [header, ""]
        for e in entries:
            lines.append(f"{e.start} --> {e.end}")
            lines.append(e.text)
            lines.append("")
        return "\n".join(lines)
