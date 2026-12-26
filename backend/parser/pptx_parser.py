"""
PowerPoint (.pptx) parser — extracts slide text paragraphs using stdlib zipfile + ElementTree.
Zero third-party dependency required; preserves slide index and paragraph order.
"""

import logging
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

logger = logging.getLogger("novelflow.parser.pptx")

_A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_SLIDE_RE = re.compile(r"^ppt/slides/slide(\d+)\.xml$")


class PptxParser:
    """Parses .pptx presentation files into slide-ordered translatable items."""

    def parse(self, file_path: str | Path) -> dict:
        file_path = Path(file_path)
        items: list[dict] = []

        with zipfile.ZipFile(str(file_path), "r") as zf:
            slide_entries: list[tuple[int, str]] = []
            for name in zf.namelist():
                m = _SLIDE_RE.match(name)
                if m:
                    slide_entries.append((int(m.group(1)), name))
            slide_entries.sort(key=lambda pair: pair[0])

            for slide_num, entry_name in slide_entries:
                root = ET.fromstring(zf.read(entry_name))
                p_idx = 0
                for p_elem in root.iter(f"{_A_NS}p"):
                    runs = [t.text for t in p_elem.iter(f"{_A_NS}t") if t.text]
                    text = "".join(runs).strip()
                    if text:
                        items.append({
                            "i": len(items),
                            "text": text,
                            "key": f"slide{slide_num}.p{p_idx}",
                            "slide": slide_num,
                            "slide_entry": entry_name,
                            "paragraph_idx": p_idx,
                        })
                    p_idx += 1

        return {"content_type": "docs", "items": items}
