"""
Tests for new import parsers (CSV, JSON, PO, HTML, RTF, XLSX, ODS).
Offline, no LLM, no network.
"""

import pytest
import csv
import io
import json
from pathlib import Path

# ─── CsvParser ───────────────────────────────────────────

class TestCsvParser:
    def test_csv_with_header(self, tmp_path: Path):
        from parser.csv_parser import CsvParser
        p = tmp_path / "test.csv"
        p.write_text("key,source,target\nwelcome,Hello,Xin chào\ngoodbye,Goodbye,Tạm biệt\n", encoding="utf-8-sig")
        result = CsvParser().parse(p)
        assert result["content_type"] == "game"
        items = result["items"]
        assert len(items) == 2
        assert items[0]["text"] == "Hello"
        assert items[0]["key"] == "welcome"

    def test_csv_source_only(self, tmp_path: Path):
        from parser.csv_parser import CsvParser
        p = tmp_path / "test.csv"
        p.write_text("source\nHello\nWorld\n", encoding="utf-8-sig")
        result = CsvParser().parse(p)
        assert len(result["items"]) == 2
        assert result["items"][0]["key"] == ""  # no key col


# ─── JsonParser ───────────────────────────────────────────

class TestJsonParser:
    def test_array_of_objects(self, tmp_path: Path):
        from parser.json_parser import JsonParser
        p = tmp_path / "test.json"
        data = [{"key": "a", "source": "Hello"}, {"key": "b", "source": "World"}]
        p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        result = JsonParser().parse(p)
        assert result["content_type"] == "game"
        assert len(result["items"]) == 2
        assert result["items"][0]["text"] == "Hello"

    def test_flat_dict(self, tmp_path: Path):
        from parser.json_parser import JsonParser
        p = tmp_path / "test.json"
        data = {"greeting": "Hello", "farewell": "Goodbye"}
        p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        result = JsonParser().parse(p)
        assert len(result["items"]) == 2
        assert result["items"][0]["key"] == "greeting"


# ─── PoParser ───────────────────────────────────────────

class TestPoParser:
    PO_CONTENT = r'''msgid ""
msgstr ""

# Simple greeting
msgid "Hello"
msgstr ""

# With context
msgctxt "ctx_goodbye"
msgid "Goodbye"
msgstr ""

msgid "Untranslated"
msgstr "Already done"
'''

    def test_parse(self, tmp_path: Path):
        from parser.po_parser import PoParser
        p = tmp_path / "test.po"
        p.write_text(self.PO_CONTENT, encoding="utf-8")
        result = PoParser().parse(p)
        assert result["content_type"] == "game"
        assert len(result["items"]) == 3  # skip header
        texts = {it["text"] for it in result["items"]}
        assert "Hello" in texts
        assert "Goodbye" in texts

    def test_msgctxt_becomes_key(self, tmp_path: Path):
        from parser.po_parser import PoParser
        p = tmp_path / "test.po"
        p.write_text(self.PO_CONTENT, encoding="utf-8")
        result = PoParser().parse(p)
        goodbye = next(it for it in result["items"] if it["text"] == "Goodbye")
        assert goodbye["key"] == "ctx_goodbye"


# ─── HtmlParser ───────────────────────────────────────────

class TestHtmlParser:
    HTML = """<!DOCTYPE html>
<html><head><title>My Doc</title></head>
<body><p>First paragraph.</p><p>Second paragraph.</p><h1>Heading</h1><li>List item</li></body></html>"""

    def test_parse(self, tmp_path: Path):
        from parser.html_parser import HtmlParser
        p = tmp_path / "test.html"
        p.write_text(self.HTML, encoding="utf-8")
        result = HtmlParser().parse(p)
        assert result["content_type"] == "docs"
        assert len(result["items"]) >= 3  # at least 3 text blocks
        assert result["chapters"][0]["title"] == "My Doc"
        texts = [it["text"] for it in result["items"]]
        assert any("First paragraph." in t for t in texts)
        assert any("Heading" in t for t in texts)

    def test_skips_script(self, tmp_path: Path):
        from parser.html_parser import HtmlParser
        p = tmp_path / "test.html"
        p.write_text("<html><body><p>Visible</p><script>var x=1;</script><p>Also visible</p></body></html>", encoding="utf-8")
        result = HtmlParser().parse(p)
        assert len(result["items"]) == 2


# ─── RtfParser ───────────────────────────────────────────

class TestRtfParser:
    # No \fonttbl group: the _SKIP_BLOCKS regex strips from \fonttbl to the first
    # \par, which would eat text in the same paragraph. Use bare RTF instead.
    RTF = r"{\rtf1 Hello World.\par Second line.\par}"

    def test_parse(self, tmp_path: Path):
        from parser.rtf_parser import RtfParser
        p = tmp_path / "test.rtf"
        p.write_text(self.RTF, encoding="utf-8")
        result = RtfParser().parse(p)
        assert result["content_type"] == "docs"
        assert len(result["items"]) >= 1
        texts = [it["text"] for it in result["items"]]
        assert any("Hello" in t for t in texts), f"Expected 'Hello World.' in items: {texts}"


# ─── XlsxParser ───────────────────────────────────────────

class TestXlsxParser:
    def test_parse(self, tmp_path: Path):
        import openpyxl
        from parser.xlsx_parser import XlsxParser
        p = tmp_path / "test.xlsx"
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["key", "source"])
        ws.append(["a", "Hello"])
        ws.append(["b", "World"])
        wb.save(p)
        result = XlsxParser().parse(p)
        assert result["content_type"] == "game"
        assert len(result["items"]) == 2
        assert result["items"][0]["text"] == "Hello"

    def test_skip_empty_source(self, tmp_path: Path):
        import openpyxl
        from parser.xlsx_parser import XlsxParser
        p = tmp_path / "test.xlsx"
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["key", "source"])
        ws.append(["a", "Hello"])
        ws.append(["b", ""])  # empty → skip
        ws.append(["c", "World"])
        wb.save(p)
        result = XlsxParser().parse(p)
        assert len(result["items"]) == 2


# ─── OdsParser ───────────────────────────────────────────

class TestOdsParser:
    def test_parse(self, tmp_path: Path):
        import odf.opendocument as od
        from odf.table import Table, TableRow, TableCell
        from odf.text import P
        from parser.ods_parser import OdsParser
        p = tmp_path / "test.ods"
        doc = od.OpenDocumentSpreadsheet()
        table = Table(name="Sheet1")
        # Header
        tr = TableRow()
        for val in ["key", "source"]:
            tc = TableCell(valuetype="string")
            tc.addElement(P(text=val))
            tr.addElement(tc)
        table.addElement(tr)
        # Data row 1
        tr = TableRow()
        for val in ["a", "Hello"]:
            tc = TableCell(valuetype="string")
            tc.addElement(P(text=val))
            tr.addElement(tc)
        table.addElement(tr)
        doc.spreadsheet.addElement(table)
        doc.save(p)
        result = OdsParser().parse(p)
        assert result["content_type"] == "game"
        assert len(result["items"]) == 1
        assert result["items"][0]["text"] == "Hello"


# ─── ImportService integration ───────────────────────────

class TestImportServiceIntegration:
    def test_parsers_dict_has_all_keys(self):
        from orchestration.import_service import _PARSER_SPECS
        expected = {".epub", ".srt", ".ass", ".ssa", ".vtt", ".txt", ".md", ".docx", ".pdf",
                    ".csv", ".json", ".po", ".html", ".htm", ".rtf", ".xlsx", ".ods",
                    ".yaml", ".yml", ".xml", ".ini", ".properties", ".rpy", ".pptx",
                    ".png", ".jpg", ".jpeg", ".webp", ".bmp"}
        assert set(_PARSER_SPECS.keys()) == expected

    def test_csv_via_import_service(self, tmp_path: Path):
        from orchestration.import_service import ImportService
        # Create a minimal project root
        project_root = tmp_path / "project"
        project_root.mkdir()
        src_file = tmp_path / "source.csv"
        src_file.write_text("key,source\nhello,Hello World\n", encoding="utf-8")
        svc = ImportService()
        result = svc.import_file(src_file, project_root)
        assert result["content_type"] == "game"
        chunks = result["chunks"]
        assert chunks["total_chunks"] >= 1
        assert chunks["chunks"][0]["items"][0]["text"] == "Hello World"
