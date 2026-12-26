"""Glyph coverage and PDF output regression. No network/font installation."""
import copy
import re
from pathlib import Path

import pytest

pytest.importorskip('reportlab')
from export.pdf_exporter import PdfExporter


def test_fallback_spans_preserve_text_and_escape_markup():
    text = 'A & <闘> ご主人様 ‑'
    mapping = {ord(char): ('cjk' if ord(char) > 127 else 'latin') for char in text}
    markup = PdfExporter._font_markup(text, mapping, 'latin')
    assert '&amp;' in markup and '&lt;' in markup
    assert '<font name="cjk">闘</font>' in markup
    import html
    assert html.unescape(re.sub(r'</?font[^>]*>', '', markup)) == text


def test_missing_font_fails_without_overwriting(tmp_path, monkeypatch):
    monkeypatch.setattr(PdfExporter, '_font_paths', staticmethod(lambda: []))
    output = tmp_path / 'book.pdf'
    output.write_bytes(b'original-export')
    chunks = [{'translated': True, 'items': [{'text': 'Hello', 'translation': 'Long Khí (闘気)'}]}]
    before = copy.deepcopy(chunks)
    with pytest.raises(ValueError, match='U\\+95D8'):
        PdfExporter().export(chunks, output)
    assert output.read_bytes() == b'original-export'
    assert chunks == before
    assert list(tmp_path.iterdir()) == [output]


def test_ascii_without_system_fonts_and_build_failure_cleanup(tmp_path, monkeypatch):
    from reportlab.platypus import SimpleDocTemplate
    monkeypatch.setattr(PdfExporter, '_font_paths', staticmethod(lambda: []))
    mapping, primary = PdfExporter._font_map(['plain ASCII'])
    assert primary == 'Helvetica' and set(mapping.values()) == {'Helvetica'}
    output = tmp_path / 'old.pdf'
    output.write_bytes(b'old')

    def fail(self, story):
        Path(self.filename).write_bytes(b'partial')
        raise RuntimeError('render failed')

    monkeypatch.setattr(SimpleDocTemplate, 'build', fail)
    with pytest.raises(RuntimeError, match='render failed'):
        PdfExporter().export([{'items': [{'text': 'Hello'}]}], output)
    assert output.read_bytes() == b'old'
    assert list(tmp_path.iterdir()) == [output]


@pytest.mark.parametrize('mode', ['translation_only', 'bilingual'])
def test_real_multilingual_pdf_roundtrip(tmp_path, mode):
    reader = pytest.importorskip('PyPDF2')
    texts = ['Tiếng Việt & <chú thích> (闘気) (ご主人様) 魔物 様 χάος ‑', '章 ご主人様', 'Long Khí (闘)']
    try:
        mapping, _ = PdfExporter._font_map(texts)
    except ValueError as error:
        pytest.skip(f'Compatible system fonts unavailable: {error}')
    assert all(ord(char) in mapping for text in texts for char in text)
    chunks = [{'translated': True, 'context': {'chapter': texts[1]},
               'items': [{'text': 'Original (魔物)', 'translation': texts[0]}]},
              {'translated': False, 'items': [{'text': texts[2], 'translation': 'must not be used'}]}]
    before = copy.deepcopy(chunks)
    output = tmp_path / 'unicode.pdf'
    PdfExporter().export(chunks, output, mode=mode, title='Tiếng Việt (闘)')
    extracted = '\n'.join(page.extract_text() or '' for page in reader.PdfReader(output).pages)
    for expected in ['Tiếng Việt', '闘気', 'ご主人様', '魔物', '様', '‑', '<chú thích>']:
        assert expected in extracted
    assert ('Original' in extracted) == (mode == 'bilingual')
    assert chunks == before


def test_preflight_checks_title_and_untranslated_source(tmp_path, monkeypatch):
    monkeypatch.setattr(PdfExporter, '_font_paths', staticmethod(lambda: []))
    exporter = PdfExporter()
    with pytest.raises(ValueError, match='U\\+95D8'):
        exporter.export([], tmp_path / 'title.pdf', title='Title (闘)')
    with pytest.raises(ValueError, match='U\\+95D8'):
        exporter.export([{'translated': False, 'items': [{'text': 'Source 闘', 'translation': 'Draft'}]}], tmp_path / 'source.pdf')
    assert not list(tmp_path.iterdir())
