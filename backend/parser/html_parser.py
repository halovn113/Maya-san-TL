"""
HTML parser — parses .html/.htm files using stdlib html.parser.
Extracts text from <p>, <h1>-<h6>, <li>, <dt>, <dd> tags.
"""

import logging
from html.parser import HTMLParser
from pathlib import Path

logger = logging.getLogger("novelflow.parser.html")

_CONTENT_TAGS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "dt", "dd"}


class _TextAccumulator(HTMLParser):
    """HTML parser subclass that accumulates text from content tags."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items: list[str] = []
        self._current: list[str] = []
        self._in_content = False
        self._in_title = False
        self._in_script = False
        self._in_style = False
        self.title = ""

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            setattr(self, f"_in_{tag}", True)
        if tag in _CONTENT_TAGS:
            if self._current:
                text = "".join(self._current).strip()
                if text:
                    self.items.append(text)
                self._current = []
            self._in_content = True
        if tag == "title":
            self._in_title = True

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            setattr(self, f"_in_{tag}", False)
        if tag in _CONTENT_TAGS and self._in_content:
            text = "".join(self._current).strip()
            if text:
                self.items.append(text)
            self._current = []
            self._in_content = False
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title = data.strip()
        elif self._in_script or self._in_style:
            pass
        else:
            self._current.append(data)

    def close(self):
        if self._current:
            text = "".join(self._current).strip()
            if text:
                self.items.append(text)
        super().close()


class HtmlParser:
    """Parses HTML documents into translatable items.

    Extracts text from <p>, <h1>-<h6>, <li>, <dt>, <dd>.
    <title> content → returned in chapters metadata.
    """

    def parse(self, file_path: str | Path) -> dict:
        """Parse an HTML file into items."""
        file_path = Path(file_path)
        content = file_path.read_text(encoding="utf-8")

        acc = _TextAccumulator()
        acc.feed(content)
        acc.close()

        items = [{"i": i, "text": text} for i, text in enumerate(acc.items)]
        result: dict = {"content_type": "docs", "items": items}
        if acc.title:
            result["chapters"] = [{"title": acc.title}]
        return result
