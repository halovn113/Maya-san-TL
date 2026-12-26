"""Unit tests for extended formats (YAML, XML, INI, Ren'Py, PPTX) and Game/Sub placeholder masking."""

import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
import yaml

from translation.translation_loop import TranslationLoop
from parser.yaml_parser import YamlParser
from export.yaml_exporter import YamlExporter
from parser.xml_parser import XmlParser
from export.xml_exporter import XmlExporter
from parser.ini_parser import IniParser
from export.ini_exporter import IniExporter
from parser.rpy_parser import RpyParser
from export.rpy_exporter import RpyExporter
from parser.pptx_parser import PptxParser
from export.pptx_exporter import PptxExporter


def test_game_and_subtitle_code_placeholder_masking_roundtrip():
    src = r"Welcome, {player_name}! \N[1] dealt %d damage with <color=#ff0000>Fireball</color>.\n{\i1}Run!{\i0}"
    src_to_ph: dict[str, str] = {}
    ph_map: dict[str, str] = {}

    masked = TranslationLoop._mask_code_placeholders(src, src_to_ph, ph_map)
    for token in ("{player_name}", r"\N[1]", "%d", "<color=#ff0000>", "</color>", r"\n", r"{\i1}", r"{\i0}"):
        assert token not in masked
        assert token in ph_map.values()

    # Simulate LLM translating surrounding prose while preserving ⟦n⟧ tokens
    restored = TranslationLoop._unmask_locked_terms(masked, ph_map)
    assert restored == src


def test_yaml_parse_and_export_roundtrip(tmp_path: Path):
    src_file = tmp_path / "ui.yaml"
    src_file.write_text("menu:\n  start: Start Game\n  quit: Exit\n", encoding="utf-8")
    parsed = YamlParser().parse(src_file)
    assert parsed["content_type"] == "game"
    assert [it["key"] for it in parsed["items"]] == ["menu.start", "menu.quit"]

    chunks = [{"translated": True, "items": [
        {**parsed["items"][0], "translation": "Bắt đầu"},
        {**parsed["items"][1], "translation": "Thoát"},
    ]}]
    out = YamlExporter().export(chunks, tmp_path / "out.yaml")
    loaded = yaml.safe_load(out.read_text(encoding="utf-8"))
    assert loaded == {"menu": {"start": "Bắt đầu", "quit": "Thoát"}}


def test_xml_parse_and_export_roundtrip(tmp_path: Path):
    src_file = tmp_path / "strings.xml"
    src_file.write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<resources>\n'
        '  <string name="app_name" translatable="false">MyGame</string>\n'
        '  <string name="hero_greet">Hello, {0}!</string>\n'
        '</resources>\n',
        encoding="utf-8",
    )
    parsed = XmlParser().parse(src_file)
    assert len(parsed["items"]) == 1
    assert parsed["items"][0]["name_attr"] == "hero_greet"

    chunks = [{"translated": True, "items": [{**parsed["items"][0], "translation": "Xin chào, {0}!"}]}]
    out = XmlExporter().export(chunks, tmp_path / "out.xml", mode="bilingual")
    root = ET.parse(str(out)).getroot()
    assert root.find("string").attrib["name"] == "hero_greet"
    assert root.find("string").text == "Xin chào, {0}!"


def test_ini_parse_and_export_roundtrip(tmp_path: Path):
    src_file = tmp_path / "lang.ini"
    src_file.write_text("[UI]\nplay=Play\n[Dialog]\nbye=Goodbye!\n", encoding="utf-8")
    parsed = IniParser().parse(src_file)
    assert [it["key"] for it in parsed["items"]] == ["UI.play", "Dialog.bye"]

    chunks = [{"translated": True, "items": [
        {**parsed["items"][0], "translation": "Chơi"},
        {**parsed["items"][1], "translation": "Tạm biệt!"},
    ]}]
    out = IniExporter().export(chunks, tmp_path / "out.ini")
    txt = out.read_text(encoding="utf-8")
    assert "[UI]\nplay=Chơi" in txt
    assert "[Dialog]\nbye=Tạm biệt!" in txt


def test_rpy_parse_and_export_roundtrip(tmp_path: Path):
    src_file = tmp_path / "script.rpy"
    src_file.write_text(
        'label start:\n'
        '    scene bg room\n'
        '    e "Welcome to the guild!"\n'
        '    "The wind howled outside."\n',
        encoding="utf-8",
    )
    parsed = RpyParser().parse(src_file)
    assert len(parsed["items"]) == 2
    assert parsed["items"][0]["speaker"] == "e"
    assert parsed["items"][1]["text"] == "The wind howled outside."

    chunks = [{"translated": True, "items": [
        {**parsed["items"][0], "translation": "Chào mừng đến công hội!"},
        {**parsed["items"][1], "translation": "Gió rít ngoài trời."},
    ]}]
    out = RpyExporter().export(chunks, tmp_path / "out.rpy")
    txt = out.read_text(encoding="utf-8")
    assert 'old "Welcome to the guild!"' in txt
    assert 'new "Chào mừng đến công hội!"' in txt


def test_pptx_parse_and_layout_preserving_export(tmp_path: Path):
    # Create a minimal valid .pptx with 1 slide
    src_pptx = tmp_path / "deck.pptx"
    PptxExporter._write_minimal_pptx(src_pptx, ["Quarterly Report", "Revenue grew 25%."])

    parsed = PptxParser().parse(src_pptx)
    assert parsed["content_type"] == "docs"
    assert [it["text"] for it in parsed["items"]] == ["Quarterly Report", "Revenue grew 25%."]

    chunks = [{"translated": True, "items": [
        {**parsed["items"][0], "translation": "Báo cáo Quý"},
        {**parsed["items"][1], "translation": "Doanh thu tăng 25%."},
    ]}]
    out_pptx = PptxExporter().export(chunks, tmp_path / "out.pptx", source_path=src_pptx)
    assert zipfile.is_zipfile(out_pptx)

    reparsed = PptxParser().parse(out_pptx)
    assert [it["text"] for it in reparsed["items"]] == ["Báo cáo Quý", "Doanh thu tăng 25%."]


def test_image_and_scanned_pdf_ocr(tmp_path: Path):
    from PIL import Image, ImageDraw, ImageFont
    from parser.ocr_engine import available_engine
    from parser.image_parser import ImageParser
    from parser.pdf_parser import PdfParser
    import pymupdf

    if available_engine() == "none":
        return

    # Render a clean high-contrast test image with English prose
    img_path = tmp_path / "sample.png"
    img = Image.new("RGB", (900, 220), color="white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 44)
    except OSError:
        font = ImageFont.load_default()
    draw.text((40, 70), "Chapter 1: The Silver Sword", fill="black", font=font)
    img.save(img_path)

    res = ImageParser().parse(img_path)
    joined = " ".join(res["paragraphs"]).lower()
    assert "silver" in joined or "sword" in joined or "chapter" in joined

    # Embed the same image as an image-only (scanned) PDF and verify PdfParser OCR fallback
    pdf_path = tmp_path / "scanned.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=200)
    page.insert_image(pymupdf.Rect(20, 20, 580, 180), filename=str(img_path))
    doc.save(str(pdf_path))
    doc.close()

    pdf_res = PdfParser().parse(pdf_path)
    pdf_joined = " ".join(pdf_res["paragraphs"]).lower()
    assert "silver" in pdf_joined or "sword" in pdf_joined or "chapter" in pdf_joined
