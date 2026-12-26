"""
PO parser — parses .po / .pot gettext localization files.
Hand-rolled (no polib). Multiline strings, msgctxt, plural forms supported.
"""

import logging
import re
from pathlib import Path

logger = logging.getLogger("novelflow.parser.po")

# Regex to find a complete PO entry: optional comments, optional msgctxt, msgid, msgstr.
# Uses (?:[^"\\]|\\.)* inside quoted strings so escaped quotes (\" ) don't prematurely
# terminate the string match.
_ENTRY_RE = re.compile(
    r'(?P<pre>(?:\s*\#.*\n)*\s*(?:msgctxt\s+(?:"(?:[^"\\]|\\.)*"\s*)+\n\s*)?)'
    r'msgid\s+(?P<msgid>(?:"(?:[^"\\]|\\.)*"\s*)+)\n'
    r'(?:\s*msgid_plural\s+(?P<plural>(?:"(?:[^"\\]|\\.)*"\s*)+)\n)?'
    r'(?P<msgstr>msgstr(?:\[\d+\])?\s+(?:"(?:[^"\\]|\\.)*"\s*)+(?:\n\s*msgstr\[\d+\]\s+(?:"(?:[^"\\]|\\.)*"\s*)+)*)',
    re.MULTILINE,
)


def _concat(s: str) -> str:
    """Concatenate PO-style multiline strings: \"foo\\n\" \"bar\" → foo\\nbar."""
    parts = re.findall(r'"((?:[^"\\]|\\.)*)"', s)
    result = "".join(parts)
    result = result.replace("\\n", "\n").replace("\\t", "\t").replace('\\"', '"').replace("\\\\", "\\")
    return result


class PoParser:
    """Parses PO/POT gettext files.

    Extracts msgctxt (optional → key), msgid (→ text), msgstr (ignored).
    Skips the empty header entry.
    """

    def parse(self, file_path: str | Path) -> dict:
        """Parse a PO/POT file into items."""
        file_path = Path(file_path)
        content = file_path.read_text(encoding="utf-8")

        items: list[dict] = []
        for m in _ENTRY_RE.finditer(content):
            msgid_raw = m.group("msgid")
            msgid = _concat(msgid_raw)
            if not msgid:
                continue  # skip header entry

            pre = m.group("pre") or ""
            # Capture the full multi-line msgctxt string as one group so _concat
            # can find all quoted pieces (repeated capturing group returns only
            # the last match, so we use a non-capturing inner repetition).
            msgctxt_match = re.search(r'msgctxt\s+((?:"(?:[^"\\]|\\.)*"\s*)+)', pre)
            msgctxt = _concat(msgctxt_match.group(1)) if msgctxt_match else ""

            items.append({
                "i": len(items),
                "text": msgid,
                "key": msgctxt if msgctxt else msgid,
            })

        return {"content_type": "game", "items": items}
