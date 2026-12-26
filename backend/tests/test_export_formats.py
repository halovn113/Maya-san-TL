"""
Tests for new export formats (CSV, JSON, PO, HTML, RTF, XLSX, ODS).
Offline, no LLM, no network.
"""

import pytest
import json
import csv
import io
import re
from pathlib import Path

# Sample chunk data for all tests
CHUNKS = [
    {
        "id": "ch1",
        "chunk_index": 0,
        "items": [
            {"i": 0, "text": "Hello", "translation": "Xin chào", "key": "greeting"},
            {"i": 1, "text": "World", "translation": "Thế giới", "key": "world"},
        ],
        "translated": True,
        "context": {"chapter": "Ch1"},
    },
    {
        "id": "ch2",
        "chunk_index": 1,
        "items": [
            {"i": 0, "text": "Goodbye", "translation": "Tạm biệt", "key": "farewell"},
            {"i": 1, "text": "Night", "translation": "Đêm"},
        ],
        "translated": True,
        "context": {"chapter": "Ch2"},
    },
]


# ─── CsvExporter ───────────────────────────────────────────

class TestCsvExporter:
    def test_export_translation_only(self, tmp_path: Path):
        from export.csv_exporter import CsvExporter
        out = tmp_path / "out.csv"
        CsvExporter().export(CHUNKS, out, mode="translation_only")
        content = out.read_text(encoding="utf-8-sig")
        rows = list(csv.reader(io.StringIO(content)))
        assert rows[0] == ["key", "target"]
        assert len(rows) == 5  # header + 4 items
        assert rows[1] == ["greeting", "Xin chào"]

    def test_export_bilingual(self, tmp_path: Path):
        from export.csv_exporter import CsvExporter
        out = tmp_path / "out.csv"
        CsvExporter().export(CHUNKS, out, mode="bilingual")
        rows = list(csv.reader(io.StringIO(out.read_text(encoding="utf-8-sig"))))
        assert rows[0] == ["key", "source", "target"]
        assert rows[1] == ["greeting", "Hello", "Xin chào"]


# ─── JsonExporter ───────────────────────────────────────────

class TestJsonExporter:
    def test_export_translation_only(self, tmp_path: Path):
        from export.json_exporter import JsonExporter
        out = tmp_path / "out.json"
        JsonExporter().export(CHUNKS, out, mode="translation_only")
        data = json.loads(out.read_text(encoding="utf-8"))
        assert len(data) == 4
        assert data[0] == {"key": "greeting", "target": "Xin chào"}

    def test_export_bilingual(self, tmp_path: Path):
        from export.json_exporter import JsonExporter
        out = tmp_path / "out.json"
        JsonExporter().export(CHUNKS, out, mode="bilingual")
        data = json.loads(out.read_text(encoding="utf-8"))
        assert data[0] == {"key": "greeting", "source": "Hello", "target": "Xin chào"}


# ─── PoExporter ───────────────────────────────────────────

class TestPoExporter:
    def test_export(self, tmp_path: Path):
        from export.po_exporter import PoExporter
        out = tmp_path / "out.po"
        PoExporter().export(CHUNKS, out, mode="translation_only")
        content = out.read_text(encoding="utf-8")
        assert 'msgid ""' in content
        assert 'msgid "Hello"' in content
        assert 'msgstr "Xin chào"' in content

    def test_count(self, tmp_path: Path):
        from export.po_exporter import PoExporter
        out = tmp_path / "out.po"
        PoExporter().export(CHUNKS, out, mode="translation_only")
        msgids = re.findall(r'^msgid "(.+)"', out.read_text(encoding="utf-8"), re.MULTILINE)
        assert len(msgids) == 4  # 4 items


# ─── HtmlExporter ───────────────────────────────────────────

class TestHtmlExporter:
    def test_export_translation_only(self, tmp_path: Path):
        from export.html_exporter import HtmlExporter
        out = tmp_path / "out.html"
        HtmlExporter().export(CHUNKS, out, mode="translation_only", title="My Book", language="vi")
        content = out.read_text(encoding="utf-8")
        assert "<!DOCTYPE html>" in content
        assert 'html lang="vi"' in content
        assert "<title>My Book</title>" in content
        assert "<p>Xin chào</p>" in content

    def test_export_bilingual(self, tmp_path: Path):
        from export.html_exporter import HtmlExporter
        out = tmp_path / "out.html"
        HtmlExporter().export(CHUNKS, out, mode="bilingual")
        content = out.read_text(encoding="utf-8")
        assert 'class="src"' in content


# ─── RtfExporter ───────────────────────────────────────────

class TestRtfExporter:
    def test_export(self, tmp_path: Path):
        from export.rtf_exporter import RtfExporter
        out = tmp_path / "out.rtf"
        RtfExporter().export(CHUNKS, out, mode="translation_only", title="Test")
        content = out.read_text(encoding="utf-8")
        assert "\\rtf1" in content

    def test_count(self, tmp_path: Path):
        from export.rtf_exporter import RtfExporter
        out = tmp_path / "out.rtf"
        RtfExporter().export(CHUNKS, out, mode="translation_only")
        par_count = out.read_text(encoding="utf-8").count("\\par")
        assert par_count >= 4


# ─── XlsxExporter ───────────────────────────────────────────

class TestXlsxExporter:
    def test_export_translation_only(self, tmp_path: Path):
        from export.xlsx_exporter import XlsxExporter
        out = tmp_path / "out.xlsx"
        XlsxExporter().export(CHUNKS, out, mode="translation_only")
        import openpyxl
        wb = openpyxl.load_workbook(out)
        ws = wb["Target"]
        rows = list(ws.iter_rows(values_only=True))
        assert rows[0] == ("key", "target")
        assert len(rows) == 5
        assert rows[1] == ("greeting", "Xin chào")

    def test_export_bilingual(self, tmp_path: Path):
        from export.xlsx_exporter import XlsxExporter
        out = tmp_path / "out.xlsx"
        XlsxExporter().export(CHUNKS, out, mode="bilingual")
        import openpyxl
        wb = openpyxl.load_workbook(out)
        assert "Source" in wb.sheetnames
        assert "Target" in wb.sheetnames


# ─── OdsExporter ───────────────────────────────────────────

class TestOdsExporter:
    def test_export_translation_only(self, tmp_path: Path):
        from export.ods_exporter import OdsExporter
        out = tmp_path / "out.ods"
        OdsExporter().export(CHUNKS, out, mode="translation_only")
        from odf.table import Table
        import odf.opendocument as od
        doc = od.load(out)
        tables = doc.spreadsheet.getElementsByType(Table)
        assert len(tables) >= 1

    def test_export_bilingual(self, tmp_path: Path):
        from export.ods_exporter import OdsExporter
        out = tmp_path / "out.ods"
        OdsExporter().export(CHUNKS, out, mode="bilingual")
        from odf.table import Table
        import odf.opendocument as od
        doc = od.load(out)
        tables = doc.spreadsheet.getElementsByType(Table)
        assert len(tables) >= 2


# ─── Router integration test ───────────────────────────────────

class TestRouterExporters:
    def test_exporters_dict_has_all_keys(self):
        from api.router import EXPORTERS
        expected_keys = {
            "epub", "docx", "txt", "md", "srt", "ass", "vtt", "pdf",
            "csv", "json", "po", "html", "rtf", "xlsx", "ods",
            "yaml", "yml", "xml", "ini", "properties", "rpy", "pptx",
        }
        assert set(EXPORTERS.keys()) == expected_keys
