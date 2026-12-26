"""
PO exporter — creates gettext .po files from translated content.

Format: https://www.gnu.org/software/gettext/manual/html_node/PO-Files.html
Hand-rolled, no external dependencies.
"""

import logging
from pathlib import Path

logger = logging.getLogger("novelflow.export.po")


def _po_escape(s: str) -> str:
    """Escape special characters for use inside PO message strings.

    Backslashes must be doubled first, then double quotes and tabs
    are escaped to their PO representations.  Actual newline
    characters are left as-is for later splitting into continuation
    lines by _po_value_lines.
    """
    s = s.replace("\\", "\\\\")
    s = s.replace('"', '\\"')
    s = s.replace("\t", "\\t")
    return s


def _po_value_lines(value: str, first_prefix: str, max_col: int = 78) -> list[str]:
    """Wrap a raw message string into PO-format continuation lines.

    The first line uses *first_prefix* (e.g. ``'msgid "'``); subsequent
    continuation lines use just ``'"'``.  Actual newline characters in
    *value* are represented as ``\\n`` followed by a line break and a
    continuation quote, which is standard PO convention.

    Each line (including the prefix and trailing quote) is kept at or
    under *max_col* columns via soft wrapping.
    """
    escaped = _po_escape(value)
    segments = escaped.split("\n")

    lines: list[str] = []
    for idx, segment in enumerate(segments):
        # Represent the original newline by appending the \\n escape
        # to every segment except the last one.
        if idx < len(segments) - 1:
            segment += "\\n"

        prefix = first_prefix if idx == 0 else '"'
        # Available content characters on this line:
        #   total line length - opening prefix - closing quote
        avail = max_col - len(prefix) - 1

        while len(segment) > avail:
            cut = avail
            # Don't split mid-escape: if an odd number of backslashes trail
            # the cut point, the last \ is an escape start — back up one char.
            n_back = 0
            while n_back < cut and segment[cut - 1 - n_back] == "\\":
                n_back += 1
            if n_back % 2 == 1:
                cut = max(0, cut - 1)
            chunk, segment = segment[:cut], segment[cut:]
            lines.append(f'{prefix}{chunk}"')
            prefix = '"'
            avail = max_col - 2  # 2 == len('"')

        # Always emit one line, even for an empty segment (handles
        # the header ``msgid ""`` and empty values between two
        # explicit newlines).
        lines.append(f'{prefix}{segment}"')

    return lines


class PoExporter:
    """Exports translated content as a gettext .po file."""

    def export(
        self,
        chunks: list[dict],
        output_path: str | Path,
        *,
        mode: str = "translation_only",
        **_ignored,
    ) -> Path:
        """Export translated chunks to gettext PO format.

        Args:
            chunks: List of chunk dicts, each containing ``items``.
            output_path: Destination file path.
            mode: ``"translation_only"`` (default) or ``"bilingual"``.
                  PO is inherently bilingual — the msgid *is* the source
                  text, so both modes produce identical output.
            _ignored: Absorbs extra kwargs (e.g. ``title``, ``language``)
                      passed by the router without error.

        Returns:
            Resolved output Path.
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        max_col = 78

        # ── Header ──────────────────────────────────────────────────
        header = _po_value_lines("", 'msgid "', max_col)
        # The msgstr contains the PO metadata.
        meta = 'Content-Type: text/plain; charset=UTF-8\\n"\n"Language: vi\\n'
        # meta is already partially escaped for the PO file; we just
        # need to wrap it as a single long line.
        msgstr_body = (
            'Content-Type: text/plain; charset=UTF-8\\n"\n'
            f'"Language: vi\\n'
        )
        # Actually, let's construct this properly.
        # The header msgstr continuation lines look like:
        #   msgstr ""
        #   "Content-Type: text/plain; charset=UTF-8\n"
        #   "Language: vi\n"
        entries: list[str] = []
        entries.append('msgid ""')
        entries.append('msgstr ""')
        entries.append('"Content-Type: text/plain; charset=UTF-8\\n"')
        entries.append('"Language: vi\\n"')
        entries.append("")  # trailing blank line before entry blocks

        # ── Entries ─────────────────────────────────────────────────
        for chunk in chunks:
            items = chunk.get("items", [])
            translated = chunk.get("translated", False)
            chunk_id = chunk.get("id", "chunk")

            for item in items:
                source = item.get("text", "")
                translation = item.get("translation", "") if translated else source

                # Skip entries where both sides are empty / whitespace-only
                if not source and not translation:
                    continue

                # Determine key
                item_key = item.get("key")
                if item_key is None:
                    item_key = f"{chunk_id}.{item.get('i', 0)}"

                # Build the block
                entries.append(f'msgctxt "{_po_escape(str(item_key))}"')
                entries.extend(_po_value_lines(source, 'msgid "', max_col))
                entries.extend(_po_value_lines(translation, 'msgstr "', max_col))
                entries.append("")  # blank line after each entry

        # Join with newlines — entries already have their own newlines
        # except the trailing blank we added; we join with \n.
        content = "\n".join(entries)

        output_path.write_text(content, encoding="utf-8")
        logger.info(
            "PO exported: %s (%d entries)", output_path, len(entries) // 5
        )
        return output_path
