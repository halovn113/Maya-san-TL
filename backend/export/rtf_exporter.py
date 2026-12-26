"""
RTF exporter — Rich Text Format output for Word/Writer compatibility.

Minimal hand-rolled RTF with UTF-8 escape via \\uN? for non-ASCII codepoints.
"""

import logging
from pathlib import Path

logger = logging.getLogger("novelflow.export.rtf")


def _rtf_escape_unicode(s: str) -> str:
    """Escape a string for RTF insertion.

    - Backslash, brace turned into RTF literals.
    - Newline → \\line\\n
    - ASCII printable (0x20-0x7E except specials) passed through.
    - Non-ASCII / control chars → \\uN? escape (N = signed 16-bit codepoint,
      fallback char '?').
    """
    buf: list[str] = []
    for ch in s:
        cp = ord(ch)
        if ch == "\\":
            buf.append("\\\\")
        elif ch == "{":
            buf.append("\\{")
        elif ch == "}":
            buf.append("\\}")
        elif ch == "\n":
            buf.append("\\line\n")
        elif 0x20 <= cp <= 0x7E:
            buf.append(ch)
        else:
            # RTF utf-8: \uN? where N is signed 16-bit value
            if cp > 0x7FFF:
                cp_signed = cp - 0x10000
            else:
                cp_signed = cp
            buf.append(f"\\u{cp_signed}?")
    return "".join(buf)


class RtfExporter:
    """Exports translated content as RTF (Rich Text Format)."""

    def export(
        self,
        chunks: list[dict],
        output_path: str | Path,
        *,
        mode: str = "translation_only",
        title: str = "Translation",
        **_ignored,
    ) -> Path:
        """Export translated chunks to RTF.

        Args:
            chunks: List of chunk dicts with items and context.
            output_path: Output RTF file path.
            mode: 'bilingual' or 'translation_only'.
            title: Document title (displayed as bold heading).
            **_ignored: Absorbs extra router kwargs.

        Returns:
            Path to generated RTF.
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        body_parts: list[str] = []

        # Title paragraph
        body_parts.append(
            f"{{\\pard\\qc\\fs48\\b {_rtf_escape_unicode(title)}\\par}}"
        )

        current_chapter = ""

        for chunk in chunks:
            ctx = chunk.get("context", {})
            chapter = ctx.get("chapter", "")
            if chapter and chapter != current_chapter:
                current_chapter = chapter
                body_parts.append(
                    f"{{\\pard\\fs40\\b {_rtf_escape_unicode(chapter)}\\par}}"
                )

            items = chunk.get("items", [])
            translated = chunk.get("translated", False)

            for item in items:
                source = item.get("text", "")

                if mode == "bilingual":
                    rtf_target = item.get("translation", "") if translated else source
                    body_parts.append(
                        f"{{\\pard\\b {_rtf_escape_unicode(source)}\\b0\\par}}"
                    )
                    body_parts.append(
                        f"{{\\pard {_rtf_escape_unicode(rtf_target)}\\par}}"
                    )
                else:
                    text = item.get("translation", "") if translated else source
                    body_parts.append(
                        f"{{\\pard {_rtf_escape_unicode(text)}\\par}}"
                    )

        content = (
            "{\\rtf1\\ansi\\ansicpg65001\\deff0\n"
            "{\\fonttbl{\\f0 Segoe UI;}}\n"
            f"\\f0\\fs24\n"
            f"{''.join(body_parts)}\n"
            "}"
        )

        output_path.write_text(content, encoding="utf-8")
        logger.info("RTF exported: %s", output_path)
        return output_path
