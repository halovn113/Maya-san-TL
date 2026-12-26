"""Offline checks: preserving export changes text spans, never document resources."""
import asyncio
import base64
import io
import json
import zipfile

import pytest

from parser.source_document import read_document, patch_document


def _zip(path, members):
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)


def _translated(items):
    from translator.text_guards import is_translatable, run_parts
    def translate(text):
        if not is_translatable(text):
            return text
        if '⟪R' in text:
            return ''.join(f'⟪R{i}⟫{translate(part)}⟪/R{i}⟫' for i, part in enumerate(run_parts(text)))
        return 'Dịch ' + text
    return [{"translated": True, "items": [{**item, "translation": translate(item["text"])} for item in items]}]


@pytest.mark.parametrize("format,member,xml", [
    ("docx", "word/document.xml", '<w:document xmlns:w="urn:word"><w:body><w:p><w:r><w:rPr><w:color w:val="FF0000"/></w:rPr><w:t>Hello</w:t></w:r></w:p><w:tbl><w:tr><w:tc><w:p><w:r><w:t>OK</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:body></w:document>'),
    ("epub", "book/ch.xhtml", '<html><head><style>p{color:red}</style></head><body><p>Hello <b>world</b><img src="a.png"/></p><table><tr><td>OK</td></tr></table></body></html>'),
    ("xlsx", "xl/sharedStrings.xml", '<sst><si><r><rPr><color rgb="FF0000"/></rPr><t>Hello</t></r></si></sst>'),
    ("ods", "content.xml", '<office:document xmlns:office="urn:o" xmlns:text="urn:t"><text:p>Hello <text:span>world</text:span></text:p></office:document>'),
])
def test_archive_changes_only_text(tmp_path, format, member, xml):
    path = tmp_path / ("book." + format)
    _zip(path, {member: xml.encode(), "media/image.png": b"original image", "styles.xml": b"original styles"})
    manifest, items = read_document(path)
    before = path.read_bytes()
    output = patch_document(path, manifest, _translated(items))
    assert path.read_bytes() == before
    with zipfile.ZipFile(io.BytesIO(output)) as archive:
        assert archive.read("media/image.png") == b"original image"
        assert archive.read("styles.xml") == b"original styles"
        expected = xml
        for slot in reversed(manifest["slots"]):
            import html
            expected = expected[:slot["start"]] + html.escape("Dịch " + slot["text"], quote=False) + expected[slot["end"]:]
        assert archive.read(member).decode() == expected
    assert patch_document(path, manifest, []) == before


def test_html_keeps_attributes_scripts_and_entities(tmp_path):
    path = tmp_path / "test.html"
    path.write_bytes(b'<style>.red{color:red}</style><table><td class="red">Hello&nbsp;<b>world</b></td></table><script>secret()</script><img src="a.png">')
    manifest, items = read_document(path)
    output = patch_document(path, manifest, _translated(items)).decode()
    assert '<td class="red">Dịch Hello&nbsp;<b>Dịch world</b>' in output
    assert '<script>secret()</script><img src="a.png">' in output


def test_ass_keeps_tags_event_fields_and_attachments(tmp_path):
    path = tmp_path / "test.ass"
    source = '﻿[Script Info]\r\nTitle: Test\r\n[Events]\r\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\r\nComment: untouched\r\nDialogue: 2,0:00:01.00,0:00:02.00,Red,A,1,2,3,fx,{\\c&HFF&}Hello\\Nworld\r\n[Fonts]\r\nfont-data\r\n'
    path.write_bytes(source.encode())
    manifest, items = read_document(path)
    output = patch_document(path, manifest, _translated(items)).decode()
    assert output == source.replace('Hello', 'Dịch Hello').replace('world', 'Dịch world')


def test_changed_source_and_bad_refs_refused(tmp_path):
    path = tmp_path / "text.txt"
    path.write_bytes(b"Hello\r\nHello\r\n")
    manifest, items = read_document(path)
    chunks = _translated(items)
    assert patch_document(path, manifest, chunks).decode() == "Dịch Hello\r\nDịch Hello\r\n"
    with pytest.raises(ValueError, match="Duplicate"):
        patch_document(path, manifest, chunks + chunks)
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed"):
        patch_document(path, manifest, chunks)


def test_import_preserves_refs_and_rejects_paths(tmp_path):
    from orchestration.import_service import ImportService
    result = ImportService().import_file(None, tmp_path, file_name="test.html", file_content=base64.b64encode(b"<table><td>OK</td></table>").decode())
    assert result["chunks"]["chunks"][0]["items"][0]["source_ref"] == "0"
    assert result["chunks"]["source_document"]["preserves_source"]
    for name in ("../bad.txt", "..\\bad.txt"):
        with pytest.raises(ValueError, match="filename"):
            ImportService().import_file(None, tmp_path, file_name=name, file_content="SGk=")


def test_open_portable_project_and_invalid_folder(tmp_path):
    from database.connection import Database
    from orchestration.project_manager import ProjectManager

    async def check():
        db = Database(tmp_path / "test.db")
        await db.initialize_schema()
        try:
            pm = ProjectManager(db)
            root = tmp_path / "copied"
            root.mkdir()
            config = json.dumps({"name": "Copied", "source_lang": "en", "target_lang": "vi", "ai": {"model": "kept"}})
            (root / "config.json").write_text(config, encoding="utf-8")
            (root / "translated").mkdir()
            (root / "translated" / "book.json").write_text("kept")
            first = await pm.open_project(str(root))
            second = await pm.open_project(str(root / "."))
            assert first["id"] == second["id"]
            assert (root / "config.json").read_text(encoding="utf-8") == config
            assert (root / "translated" / "book.json").read_text() == "kept"
            with pytest.raises(ValueError):
                await pm.open_project(str(tmp_path / "missing"))
            assert not (tmp_path / "missing").exists()
        finally:
            await db.close()

    asyncio.run(check())


def test_real_docx_roundtrip(tmp_path):
    from docx import Document
    from docx.shared import RGBColor
    document = Document()
    paragraph = document.add_paragraph()
    paragraph.add_run('Hello ').font.color.rgb = RGBColor(255, 0, 0)
    paragraph.add_run('world').bold = True
    document.add_table(rows=1, cols=1).cell(0, 0).text = 'OK'
    document.sections[0].header.paragraphs[0].text = 'Header'
    source = tmp_path / 'real.docx'
    document.save(source)
    manifest, items = read_document(source)
    output = tmp_path / 'out.docx'
    output.write_bytes(patch_document(source, manifest, _translated(items)))
    translated = Document(output)
    assert translated.paragraphs[0].text == 'Dịch Hello Dịch world'
    assert translated.paragraphs[0].runs[0].font.color.rgb == RGBColor(255, 0, 0)
    assert translated.paragraphs[0].runs[1].bold
    assert translated.tables[0].cell(0, 0).text == 'Dịch OK'
    assert translated.sections[0].header.paragraphs[0].text == 'Dịch Header'


def test_real_xlsx_keeps_formulas_merged_cells_and_sheets(tmp_path):
    import openpyxl
    from openpyxl.styles import Font
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet['A1'] = 'Hello'
    sheet['A1'].font = Font(color='FF0000', bold=True)
    sheet['B1'] = '=SUM(1,2)'
    sheet.merge_cells('A2:B2')
    sheet['A2'] = 'Merged'
    workbook.create_sheet('Second')['A1'] = 'World'
    path = tmp_path / 'real.xlsx'
    workbook.save(path)
    manifest, items = read_document(path)
    result = openpyxl.load_workbook(io.BytesIO(patch_document(path, manifest, _translated(items))))
    assert result.active['A1'].value == 'Dịch Hello'
    assert result.active['A1'].font.bold
    assert result.active['B1'].value == '=SUM(1,2)'
    assert str(result.active.merged_cells) == 'A2:B2'
    assert result['Second']['A1'].value == 'Dịch World'
    result.close()


def test_ods_formula_cached_text_not_translated(tmp_path):
    path = tmp_path / 'formula.ods'
    xml = '<o:doc xmlns:o="urn:o" xmlns:table="urn:t" xmlns:text="urn:x"><table:table-cell table:formula="of:=A1"><text:p>Cached</text:p></table:table-cell><table:table-cell><text:p>Hello</text:p></table:table-cell></o:doc>'
    _zip(path, {'content.xml': xml})
    manifest, items = read_document(path)
    assert [item['text'] for item in items] == ['Hello']
    with zipfile.ZipFile(io.BytesIO(patch_document(path, manifest, _translated(items)))) as archive:
        assert '<text:p>Cached</text:p>' in archive.read('content.xml').decode()


def test_fast_and_instant_preserve_source_refs(tmp_path, monkeypatch):
    from unittest.mock import AsyncMock
    from api import router, translation
    path = tmp_path / 'sample.txt'
    path.write_bytes(b'Hello')
    manifest, items = read_document(path)
    chunks = [{'chunk_index': 0, 'items': items}]
    project = {'id': 'p1', 'root_path': str(tmp_path), 'source_lang': 'en'}
    monkeypatch.setattr(router, '_fast_translate_dispatch', AsyncMock(return_value=('Xin chào', 1, 'mock')))
    monkeypatch.setattr(router, '_instant_translate_dispatch', AsyncMock(return_value=('Xin chào', 'mock')))
    for function in (translation._fast_translate_file, translation._instant_translate_file):
        result = asyncio.run(function(project, 'book', chunks, 'vi', lambda *args: None))
        assert patch_document(path, manifest, result['chunks']).decode() == 'Xin chào'


def test_export_route_preserves_original_and_rejects_conversion(tmp_path, monkeypatch):
    from unittest.mock import AsyncMock
    from fastapi import HTTPException
    from api.models import ExportRequest
    from api.router import export_translation
    from orchestration import project_manager
    from orchestration.import_service import ImportService

    imported = ImportService().import_file(None, tmp_path, file_name='book.txt', file_content=base64.b64encode(b'Hello\r\nworld\r\n').decode())
    file_id = imported['file_id']
    (tmp_path / 'translated').mkdir()
    chunks = _translated([item for chunk in imported['chunks']['chunks'] for item in chunk['items']])
    (tmp_path / 'translated' / f'{file_id}_translated.json').write_text(json.dumps(chunks), encoding='utf-8')
    manager = AsyncMock()
    manager.get_project.return_value = {'root_path': str(tmp_path), 'name': 'Test'}
    monkeypatch.setattr(project_manager, 'get_project_manager', AsyncMock(return_value=manager))
    response = asyncio.run(export_translation('p1', ExportRequest(project_id='p1', file_id=file_id, format='txt')))
    from pathlib import Path
    assert Path(response.output_path).read_bytes() == 'Dịch Hello\r\nDịch world\r\n'.encode()
    with pytest.raises(HTTPException) as error:
        asyncio.run(export_translation('p1', ExportRequest(project_id='p1', file_id=file_id, format='docx')))
    assert error.value.status_code == 400


def test_vtt_keeps_settings_notes_styles_and_tags(tmp_path):
    path = tmp_path / 'test.vtt'
    source = 'WEBVTT\r\n\r\nSTYLE\r\n::cue { color: red; }\r\n\r\nNOTE never translate\r\ncomment\r\n\r\nid\r\n00:01.000 --> 00:02.000 position:10%\r\n<v Narrator><b>Hello</b> world\r\n'
    path.write_bytes(source.encode())
    manifest, items = read_document(path)
    assert patch_document(path, manifest, _translated(items)).decode() == source.replace('Hello', 'Dịch Hello').replace('world', 'Dịch world')
