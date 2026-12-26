"""
Ren'Py (.rpy) parser — extracts dialogue and string-table entries from Ren'Py visual novel scripts.
Supports both raw dialogue (`speaker "text"` / `"narrator text"`) and translation blocks (`old "..."` / `new "..."`).
"""

import logging
import re
from pathlib import Path

logger = logging.getLogger("novelflow.parser.rpy")

_OLD_RE = re.compile(r'^\s*old\s+"((?:\\.|[^"\\])+)"\s*$')
_DIALOGUE_RE = re.compile(r'^(\s*)(?:([A-Za-z_][A-Za-z0-9_]*)\s+)?"((?:\\.|[^"\\])+)"\s*$')
_SKIP_PREFIXES = ("define ", "default ", "label ", "jump ", "call ", "scene ", "show ", "hide ", "play ", "stop ", "image ", "init ", "python", "screen ", "style ", "transform ", "translate ", "new ")


class RpyParser:
    """Parses Ren'Py .rpy visual novel script files."""

    def parse(self, file_path: str | Path) -> dict:
        file_path = Path(file_path)
        items: list[dict] = []

        for lineno, raw in enumerate(file_path.read_text(encoding="utf-8-sig", errors="replace").splitlines(), start=1):
            stripped = raw.strip()
            if not stripped or stripped.startswith("#"):
                continue

            m_old = _OLD_RE.match(raw)
            if m_old:
                text = m_old.group(1)
                items.append({
                    "i": len(items),
                    "text": text,
                    "key": f"L{lineno}:old",
                    "speaker": "",
                    "rpy_kind": "string",
                })
                continue

            if any(stripped.startswith(p) for p in _SKIP_PREFIXES):
                continue

            m_dlg = _DIALOGUE_RE.match(raw)
            if m_dlg:
                speaker = m_dlg.group(2) or ""
                text = m_dlg.group(3)
                if text.strip():
                    items.append({
                        "i": len(items),
                        "text": text,
                        "key": f"L{lineno}:{speaker or 'narrator'}",
                        "speaker": speaker,
                        "rpy_kind": "dialogue",
                    })

        return {"content_type": "game", "items": items}
