"""DOCX paragraph grouping preserves exact package and physical run structure."""
import io
import zipfile
from xml.etree import ElementTree as ET

import pytest
from docx import Document
from docx.shared import RGBColor

from parser.source_document import read_document, patch_document
from translator.text_guards import is_translatable


def test_numeric_range_split_across_runs_is_one_passthrough_segment(tmp_path):
    doc = Document()
    paragraph = doc.add_table(rows=1, cols=1).cell(0, 0).paragraphs[0]
    paragraph.add_run('32').bold = True
    paragraph.add_run(' - 60').font.color.rgb = RGBColor(255, 0, 0)
    path = tmp_path / 'range.docx'
    doc.save(path)
    manifest, items = read_document(path)
    assert manifest['version'] == 2
    assert len(items) == 1
    assert items[0]['display_text'] == '32 - 60'
    assert items[0]['node_kind'] == 'table_cell'
    assert not is_translatable(items[0]['text'])
    assert patch_document(path, manifest, [{'translated': True, 'items': [{**items[0], 'translation': items[0]['text']}]}]) == path.read_bytes()


def test_markers_preserve_run_properties_and_missing_markers_refused(tmp_path):
    doc = Document()
    paragraph = doc.add_paragraph()
    paragraph.add_run('Hello ').bold = True
    paragraph.add_run('world').font.color.rgb = RGBColor(255, 0, 0)
    path = tmp_path / 'styled.docx'
    doc.save(path)
    manifest, items = read_document(path)
    translated = '⟪R0⟫Xin chào ⟪/R0⟫⟪R1⟫thế giới⟪/R1⟫'
    chunks = [{'translated': True, 'items': [{**items[0], 'translation': translated}]}]
    output = patch_document(path, manifest, chunks)
    result = Document(io.BytesIO(output))
    assert result.paragraphs[0].text == 'Xin chào thế giới'
    assert result.paragraphs[0].runs[0].bold
    assert result.paragraphs[0].runs[1].font.color.rgb == RGBColor(255, 0, 0)
    with zipfile.ZipFile(path) as source, zipfile.ZipFile(io.BytesIO(output)) as target:
        for name in source.namelist():
            if name != 'word/document.xml':
                assert source.read(name) == target.read(name)
        namespace = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        def skeleton(raw):
            root = ET.fromstring(raw)
            for node in root.findall('.//w:t', namespace):
                node.text = ''
            return ET.tostring(root)
        assert skeleton(source.read('word/document.xml')) == skeleton(target.read('word/document.xml'))
    for invalid in ['Xin chào thế giới', '⟪R1⟫thế giới⟪/R1⟫⟪R0⟫Xin chào⟪/R0⟫']:
        chunks[0]['items'][0]['translation'] = invalid
        with pytest.raises(ValueError):
            patch_document(path, manifest, chunks)


def test_legacy_v1_mapping_still_exports_with_new_safety_checks(tmp_path):
    doc = Document()
    doc.add_paragraph('Hello')
    path = tmp_path / 'legacy.docx'
    doc.save(path)
    manifest, items = read_document(path, legacy=True)
    assert manifest['version'] == 1
    output = patch_document(path, manifest, [{'translated': True, 'items': [{**items[0], 'translation': 'Xin chào'}]}])
    assert Document(io.BytesIO(output)).paragraphs[0].text == 'Xin chào'
    with pytest.raises(ValueError, match='Unsafe'):
        patch_document(path, manifest, [{'translated': True, 'items': [{**items[0], 'translation': '#8.18: Context leak'}]}])


def test_complex_paragraph_skipped_not_rewritten(tmp_path):
    doc = Document()
    paragraph = doc.add_paragraph('Hello')
    paragraph.add_run().add_break()
    paragraph.add_run('World')
    path = tmp_path / 'break.docx'
    doc.save(path)
    manifest, items = read_document(path)
    assert items[0]['protected']
    assert patch_document(path, manifest, []) == path.read_bytes()
