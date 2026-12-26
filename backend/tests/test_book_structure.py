"""Heading/TOC views never modify source, translation or original XML."""
import copy
import json
import zipfile
from xml.etree import ElementTree as ET

import pytest

from export.book_structure import heading_kind, preview, build_view


def fixture():
    texts = ['Table of Contents', '• Chapter 1: One • Chapter II: Two', 'Foreword prose remains.',
             'Chapter 1: One', 'First body & <text>.', 'Chapter II: Two', 'Second body.',
             'Epilogue', 'Ending.', 'Table of Contents', '• Chapter 1: One • Chapter II: Two']
    titles = {3: 'Chương 1: Một', 5: 'Chương II: Hai', 7: 'Lời cuối'}
    items = [{'text': text} for text in texts]
    source = {'chunks': [{'chunk_index': 0, 'items': items[:5]}, {'chunk_index': 1, 'items': items[5:]}]}
    count = 0
    draft = []
    for chunk in source['chunks']:
        output = []
        for item in chunk['items']:
            output.append({**item, 'translation': titles.get(count, 'Dịch: ' + item['text'])})
            count += 1
        draft.append({**chunk, 'items': output, 'translated': True})
    return source, draft


def options(mapping):
    return {'snapshot': mapping['snapshot'], 'selected_heading_ids': [h['id'] for h in mapping['headings']],
            'title_overrides': {}, 'omit_toc_region_ids': [r['id'] for r in mapping['toc_regions']]}


@pytest.mark.parametrize('text', ['Chapter I: Start', 'Chapter 2: A subtitle — still part of title', 'Chương III: Tiếp', 'Prologue', 'Ngoại truyện', '# Preface'])
def test_heading_candidates(text):
    assert heading_kind({'text': text})


@pytest.mark.parametrize('text', ['He read Chapter 1: Start.', '• Chapter 1: Start', '"Chapter I: Start"', 'Chapter 1: One Chapter 2: Two', 'Table of Contents', 'https://example.com/chapter/1'])
def test_false_heading_candidates(text):
    assert not heading_kind({'text': text})


def test_mapping_midchunk_and_explicit_toc_omission(tmp_path):
    source, draft = fixture()
    before = copy.deepcopy((source, draft))
    mapping = preview(tmp_path, 'book', source, draft)
    assert len(mapping['headings']) == 3 and len(mapping['toc_regions']) == 2
    assert mapping['headings'][0]['item_index'] == 3
    view = build_view(tmp_path, 'book', source, draft, options(mapping))
    assert [h['text'] for h in view['headings']] == ['Chương 1: Một', 'Chương II: Hai', 'Lời cuối']
    assert len(view['blocks']) == 7
    assert 'Foreword' in view['blocks'][0]['text']
    assert not any('Table of Contents' in block['text'] for block in view['blocks'])
    assert (source, draft) == before
    keep = options(mapping)
    keep['omit_toc_region_ids'] = []
    assert len(build_view(tmp_path, 'book', source, draft, keep)['blocks']) == 11


def test_snapshot_selection_and_title_validation(tmp_path):
    source, draft = fixture()
    mapping = preview(tmp_path, 'book', source, draft)
    opts = options(mapping)
    opts['title_overrides'][mapping['headings'][0]['id']] = 'A & <safe title>'
    assert build_view(tmp_path, 'book', source, draft, opts)['headings'][0]['text'] == 'A & <safe title>'
    for bad in [['foreign'], [mapping['headings'][0]['id']] * 2]:
        with pytest.raises(ValueError):
            build_view(tmp_path, 'book', source, draft, {**opts, 'selected_heading_ids': bad})
    with pytest.raises(ValueError, match='Invalid heading title'):
        build_view(tmp_path, 'book', source, draft, {**opts, 'title_overrides': {mapping['headings'][0]['id']: 'bad\nheading'}})
    draft[0]['items'][0]['translation'] = 'changed'
    with pytest.raises(ValueError, match='preview book structure again'):
        build_view(tmp_path, 'book', source, draft, opts)


def test_pdf_toc_links_and_body_heading_share_title(tmp_path):
    pytest.importorskip('reportlab')
    reader = pytest.importorskip('PyPDF2')
    from export.pdf_exporter import PdfExporter
    source, draft = fixture()
    mapping = preview(tmp_path, 'book', source, draft)
    view = build_view(tmp_path, 'book', source, draft, options(mapping))
    try:
        PdfExporter._font_map([b['text'] for b in view['blocks']])
    except ValueError as error:
        pytest.skip(str(error))
    path = tmp_path / 'toc.pdf'
    PdfExporter().export(draft, path, book_structure=view)
    pdf = reader.PdfReader(path)
    text = '\n'.join(page.extract_text() or '' for page in pdf.pages)
    for heading in view['headings']:
        assert text.count(heading['text']) == 2
    assert len(pdf.outline) == 3
    links = [annotation.get_object() for page in pdf.pages for annotation in page.get('/Annots', [])]
    assert sum(link.get('/Subtype') == '/Link' for link in links) == 3
    assert 'First body & <text>.' in text


def test_epub_distinct_duplicate_titles_and_escaped_content(tmp_path):
    pytest.importorskip('ebooklib')
    from export.epub_exporter import EpubExporter
    source, draft = fixture()
    mapping = preview(tmp_path, 'book', source, draft)
    opts = options(mapping)
    opts['title_overrides'] = {h['id']: 'Repeated & <title>' for h in mapping['headings']}
    view = build_view(tmp_path, 'book', source, draft, opts)
    path = tmp_path / 'toc.epub'
    EpubExporter().export(draft, path, book_structure=view, language='vi')
    with zipfile.ZipFile(path) as archive:
        sections = [name for name in archive.namelist() if '/section_' in name and name.endswith('.xhtml')]
        assert len(sections) == 4  # preamble + three independent headings
        content = '\n'.join(archive.read(name).decode() for name in sections)
        assert content.count('First body &amp; &lt;text&gt;.') == 1
        for name in sections:
            ET.fromstring(archive.read(name))
        nav_name = next(name for name in archive.namelist() if name.endswith('/nav.xhtml'))
        nav = ET.fromstring(archive.read(nav_name))
        ns = {'h': 'http://www.w3.org/1999/xhtml'}
        links = nav.findall('.//h:nav[@id="id"]/h:ol//h:a', ns) or nav.findall('.//h:nav//h:a', ns)
        hrefs = [link.get('href') for link in links if '#' in link.get('href', '')]
        assert len(hrefs) == 4
        for href in hrefs:
            filename, anchor = href.split('#')
            section_name = next(name for name in sections if name.endswith('/' + filename))
            root = ET.fromstring(archive.read(section_name))
            assert root.find(f'.//*[@id="{anchor}"]') is not None


def test_structure_api_is_readonly_and_rejects_preserving_or_stale_export(tmp_path, monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock
    from fastapi import HTTPException
    from api.models import ExportRequest
    from api.router import preview_export_structure, export_translation
    from orchestration import project_manager
    source, draft = fixture()
    (tmp_path / 'source').mkdir()
    (tmp_path / 'translated').mkdir()
    (tmp_path / 'source/book_chunks.json').write_text(json.dumps(source), encoding='utf-8')
    path = tmp_path / 'translated/book_translated.json'
    path.write_text(json.dumps(draft), encoding='utf-8')
    before = path.read_bytes()
    manager = AsyncMock()
    manager.get_project.return_value = {'root_path': str(tmp_path), 'name': 'Test', 'target_lang': 'vi'}
    monkeypatch.setattr(project_manager, 'get_project_manager', AsyncMock(return_value=manager))
    mapping = asyncio.run(preview_export_structure('p', 'book'))
    assert path.read_bytes() == before
    opts = options(mapping)
    for preserve, mode in [(True, 'translation_only'), (False, 'bilingual')]:
        with pytest.raises(HTTPException) as error:
            asyncio.run(export_translation('p', ExportRequest(project_id='p', file_id='book', format='pdf', preserve_source=preserve, mode=mode, book_structure=opts)))
        assert error.value.status_code == 400
    pytest.importorskip('reportlab')
    response = asyncio.run(export_translation('p', ExportRequest(project_id='p', file_id='book', format='pdf', preserve_source=False, book_structure=opts)))
    from pathlib import Path
    assert Path(response.output_path).read_bytes().startswith(b'%PDF')
    assert path.read_bytes() == before
    path.write_text(json.dumps(draft, indent=2), encoding='utf-8')
    # Snapshot is content-based, so formatting-only changes are harmless.
    assert asyncio.run(preview_export_structure('p', 'book'))['snapshot'] == mapping['snapshot']
    draft[0]['items'][0]['translation'] = 'Changed'
    path.write_text(json.dumps(draft), encoding='utf-8')
    with pytest.raises(HTTPException) as error:
        asyncio.run(export_translation('p', ExportRequest(project_id='p', file_id='book', format='pdf', preserve_source=False, book_structure=opts)))
    assert error.value.status_code == 409


def test_markdown_import_retains_short_heading_for_mapping(tmp_path):
    from parser.txt_parser import TxtParser
    path = tmp_path / 'sample.md'
    path.write_text('# I\n\nA paragraph with enough content.\n\n## Epilogue\n\nThe ending remains here.', encoding='utf-8')
    parsed = TxtParser().parse(path)
    assert parsed['paragraphs'][0] == '# I'
    assert '## Epilogue' in parsed['paragraphs']
    source = {'chunks': [{'items': [{'text': text} for text in parsed['paragraphs']]}]}
    result = preview(tmp_path, 'book', source, [])
    assert len(result['headings']) == 2


def test_untranslated_heading_and_uncertain_toc_warn_without_deletion(tmp_path):
    source = {'chunks': [{'items': [{'text': 'Table of Contents'}, {'text': 'Ordinary prose'}, {'text': 'Chapter 1: Start'}]}]}
    mapping = preview(tmp_path, 'book', source, [])
    assert mapping['toc_regions'] == []
    assert {warning['code'] for warning in mapping['warnings']} == {'uncertain_toc', 'source_heading_fallback'}
