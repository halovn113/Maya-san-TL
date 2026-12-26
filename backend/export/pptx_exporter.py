"""
PowerPoint (.pptx) exporter — patches slide XML in-place when original source .pptx is available
(preserving 100% of themes, layouts, and images), using stdlib zipfile + ElementTree.
"""

import logging
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

logger = logging.getLogger("novelflow.export.pptx")

_A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


class PptxExporter:
    """Exports translated presentation slides to .pptx (layout-preserving when source_path exists)."""

    def export(
        self,
        chunks: list[dict],
        output_path: str | Path,
        *,
        mode: str = "translation_only",
        source_path: str | Path | None = None,
        **_ignored,
    ) -> Path:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # Build lookup: (slide_entry, paragraph_idx) -> final text
        replacements: dict[tuple[str, int], str] = {}
        fallback_lines: list[str] = []
        for chunk in chunks:
            translated = chunk.get("translated", False)
            for item in chunk.get("items", []):
                src = item.get("text", "")
                tgt = item.get("translation", "") if translated and item.get("translation") else src
                final = f"{src}\n{tgt}" if (mode == "bilingual" and tgt != src) else tgt
                fallback_lines.append(final)
                se = item.get("slide_entry")
                pi = item.get("paragraph_idx")
                if se is not None and pi is not None:
                    replacements[(str(se), int(pi))] = final

        if source_path and Path(source_path).is_file() and zipfile.is_zipfile(str(source_path)):
            src_zip = Path(source_path)
            with zipfile.ZipFile(str(src_zip), "r") as zin, zipfile.ZipFile(str(output_path), "w", zipfile.ZIP_DEFLATED) as zout:
                for info in zin.infolist():
                    raw = zin.read(info.filename)
                    if any(k[0] == info.filename for k in replacements):
                        raw = self._patch_slide_xml(raw, info.filename, replacements)
                    zout.writestr(info, raw)
            logger.info(f"PPTX exported (layout-preserved): {output_path} ({len(replacements)} paragraphs)")
            return output_path

        # Fallback: generate a minimal valid .pptx with one slide containing translated text
        # ponytail: install python-pptx if generating rich presentations from scratch without a source .pptx.
        self._write_minimal_pptx(output_path, fallback_lines)
        logger.info(f"PPTX exported (minimal): {output_path} ({len(fallback_lines)} paragraphs)")
        return output_path

    @staticmethod
    def _patch_slide_xml(raw: bytes, entry_name: str, replacements: dict[tuple[str, int], str]) -> bytes:
        root = ET.fromstring(raw)
        p_idx = 0
        for p_elem in root.iter(f"{_A_NS}p"):
            key = (entry_name, p_idx)
            if key in replacements:
                t_elems = list(p_elem.iter(f"{_A_NS}t"))
                if t_elems:
                    t_elems[0].text = replacements[key]
                    for extra in t_elems[1:]:
                        extra.text = ""
            p_idx += 1
        return ET.tostring(root, encoding="utf-8", xml_declaration=True)

    @staticmethod
    def _write_minimal_pptx(output_path: Path, lines: list[str]) -> None:
        from xml.sax.saxutils import escape
        paras = "".join(f"<a:p><a:r><a:t>{escape(ln)}</a:t></a:r></a:p>" for ln in lines[:200])
        content_types = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
            '<Override PartName="/ppt/slides/slide1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
            '</Types>'
        )
        rels = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>'
            '</Relationships>'
        )
        pres = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<p:sldIdLst><p:sldId id="256" r:id="rId1"/></p:sldIdLst></p:presentation>'
        )
        pres_rels = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide1.xml"/>'
            '</Relationships>'
        )
        slide = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            '<p:cSld><p:spTree><p:sp><p:txBody><a:bodyPr/>'
            f'{paras}</p:txBody></p:sp></p:spTree></p:cSld></p:sld>'
        )
        with zipfile.ZipFile(str(output_path), "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", content_types)
            zf.writestr("_rels/.rels", rels)
            zf.writestr("ppt/presentation.xml", pres)
            zf.writestr("ppt/_rels/presentation.xml.rels", pres_rels)
            zf.writestr("ppt/slides/slide1.xml", slide)
