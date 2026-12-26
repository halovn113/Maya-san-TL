"""Rebuilt PDF export with verified glyph coverage and embedded font fallback."""

import hashlib
import html
import logging
import os
import platform
import tempfile
import threading
from pathlib import Path

logger = logging.getLogger("novelflow.export.pdf")
_FONT_LOCK = threading.RLock()


class PdfExporter:
    """Export text without silently replacing unsupported Unicode with .notdef."""

    def export(self, chunks: list[dict], output_path: str | Path,
               mode: str = "translation_only", title: str = "Translation", book_structure: dict | None = None) -> Path:
        from _deps import ensure_optional
        if not ensure_optional("reportlab"):
            raise ImportError("PDF export requires reportlab; install the package and retry.")
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import cm
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak

        if mode not in {"translation_only", "bilingual"}:
            raise ValueError("Invalid PDF export mode")
        if book_structure is not None and mode != 'translation_only':
            raise ValueError('Structured PDF export supports translation-only mode')
        if book_structure is None:
            blocks = [(kind, text, None) for kind, text in self._blocks(chunks, mode, title)]
        else:
            blocks = [('title', title, None), ('chapter', book_structure['toc_title'], None)]
            blocks += [('toc', entry['text'], entry['id']) for entry in book_structure['headings']]
            blocks.append(('page', '', None))
            blocks += [('chapter' if entry['kind'] == 'heading' else 'body', entry['text'], entry['id'] if entry['kind'] == 'heading' else None)
                       for entry in book_structure['blocks']]
        # Verify precisely the strings that will be rendered, before touching output.
        glyph_fonts, primary = self._font_map(text for kind, text, anchor in blocks if text)
        styles = getSampleStyleSheet()
        body = ParagraphStyle("NFBody", parent=styles["Normal"], fontName=primary,
                              fontSize=10.5, leading=15.5, spaceAfter=6, alignment=0)
        block_styles = {
            "title": ParagraphStyle("NFTitle", parent=styles["Title"], fontName=primary,
                                    fontSize=20, leading=26, spaceAfter=18),
            "chapter": ParagraphStyle("NFChapter", parent=styles["Heading2"], fontName=primary,
                                      fontSize=14, leading=18, spaceBefore=14, spaceAfter=8),
            "body": body,
            "source": ParagraphStyle("NFSrc", parent=body, fontSize=9.5, leading=13),
        }
        story = []
        for kind, text, anchor in blocks:
            if kind == "page":
                story.append(PageBreak())
            elif kind == "gap":
                story.append(Spacer(1, 4))
            else:
                markup = self._font_markup(text, glyph_fonts, primary)
                if kind == 'toc':
                    markup = f'<link href="#{anchor}">{markup}</link>'
                elif anchor:
                    markup = f'<a name="{anchor}"/>' + markup
                paragraph = Paragraph(markup, block_styles['body' if kind == 'toc' else kind])
                paragraph.book_anchor = anchor if kind == 'chapter' else None
                paragraph.book_title = text
                story.append(paragraph)

        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=output_path.parent, suffix=".pdf", delete=False) as handle:
                temporary = Path(handle.name)
            class BookDocument(SimpleDocTemplate):
                def afterFlowable(self, flowable):
                    anchor = getattr(flowable, 'book_anchor', None)
                    if anchor:
                        self.canv.addOutlineEntry(flowable.book_title, anchor, level=0)

            doc = BookDocument(str(temporary), pagesize=A4,
                                    leftMargin=2 * cm, rightMargin=2 * cm,
                                    topMargin=2 * cm, bottomMargin=2 * cm, title=title)
            doc.build(story)
            os.replace(temporary, output_path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        logger.info("PDF exported: %s", output_path)
        return output_path

    @staticmethod
    def _blocks(chunks, mode, title):
        yield "title", title
        current_chapter = ""
        for chunk in chunks:
            chapter = (chunk.get("context") or {}).get("chapter", "")
            if chapter and chapter != current_chapter:
                if current_chapter:
                    yield "page", ""
                current_chapter = chapter
                yield "chapter", chapter
            for item in chunk.get("items", []):
                if mode == "bilingual":
                    source, translation = item.get("text", ""), item.get("translation", "")
                    if source:
                        yield "source", source
                    if translation:
                        yield "body", translation
                    if source or translation:
                        yield "gap", ""
                else:
                    text = item.get("translation", "") if chunk.get("translated") else item.get("text", "")
                    if text:
                        yield "body", text

    @staticmethod
    def _font_paths():
        """Use installed fonts only. No downloads or redistribution of system fonts."""
        system = platform.system()
        if system == "Windows":
            folder = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
            names = ["arial.ttf", "segoeui.ttf", "msgothic.ttc", "msyh.ttc", "simsun.ttc", "malgun.ttf"]
            paths = [folder / name for name in names]
            noto_dirs = [folder, Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Microsoft/Windows/Fonts"]
        elif system == "Darwin":
            paths = [Path(name) for name in [
                "/System/Library/Fonts/Supplemental/Arial.ttf",
                "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
                "/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc",
                "/System/Library/Fonts/PingFang.ttc",
            ]]
            noto_dirs = [Path("/Library/Fonts"), Path.home() / "Library/Fonts"]
        else:
            paths = [Path(name) for name in [
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
                "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
            ]]
            noto_dirs = [Path("/usr/share/fonts/truetype/noto"), Path("/usr/share/fonts/opentype/noto"),
                         Path.home() / ".local/share/fonts", Path.home() / ".fonts"]
        for folder in noto_dirs:
            paths.extend(sorted(folder.glob("Noto*.*"))[:100])
        return list(dict.fromkeys(path for path in paths if path.suffix.lower() in {".ttf", ".ttc", ".otf"} and path.is_file()))

    @classmethod
    def _font_map(cls, texts):
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont

        needed = set()
        for text in texts:
            if not isinstance(text, str):
                raise ValueError("PDF text must be a string")
            needed.update(ord(char) for char in text if char not in "\r\n\t")
        controls = sorted(code for code in needed if code < 32 or 0x7F <= code <= 0x9F)
        if controls:
            raise ValueError("PDF text contains unsupported control characters: " + ", ".join(f"U+{code:04X}" for code in controls[:10]))
        mapping, primary = {}, None
        missing = set(needed)
        for path in cls._font_paths():
            name = "NF_" + hashlib.sha256(str(path.resolve()).encode()).hexdigest()[:16]
            try:
                with _FONT_LOCK:
                    if name not in pdfmetrics.getRegisteredFontNames():
                        pdfmetrics.registerFont(TTFont(name, str(path)))
                    font = pdfmetrics.getFont(name)
                covered = {code for code in missing if font.face.charToGlyph.get(code, 0)}
                if not covered and needed:
                    continue
                if primary is None:
                    primary = name
                mapping.update({code: name for code in covered})
                missing -= covered
                if not missing:
                    break
            except Exception as error:
                logger.debug("PDF font %s unavailable (%s)", path.name, type(error).__name__)
        # Base-14 fallback is safe only for printable ASCII, never missing Unicode.
        mapping.update({code: "Helvetica" for code in missing if 32 <= code <= 126})
        missing -= set(mapping)
        if missing:
            codes = ", ".join(f"U+{code:04X}" for code in sorted(missing)[:20])
            raise ValueError(f"PDF font coverage missing for {codes}. Install a ReportLab-compatible Unicode/CJK TrueType font (for example Noto) and retry. No PDF was replaced.")
        return mapping, primary or "Helvetica"

    @staticmethod
    def _font_markup(text, glyph_fonts, primary):
        """Escape document markup and wrap only contiguous fallback spans."""
        spans, buffer, previous = [], [], None
        for char in text:
            font = glyph_fonts.get(ord(char), primary) if char in "\r\n\t" else glyph_fonts[ord(char)]
            if previous is not None and font != previous:
                spans.append((previous, "".join(buffer)))
                buffer = []
            buffer.append(char)
            previous = font
        if buffer:
            spans.append((previous, "".join(buffer)))
        return "".join(f'<font name="{font}">{html.escape(value, quote=False)}</font>' for font, value in spans)
