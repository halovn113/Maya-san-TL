"""Source-backed text slots. Never rebuild document markup or package resources."""

import hashlib
import html
import io
import re
import zipfile
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree

# ponytail: PDF/RTF/data-file reconstruction is intentionally unsupported here;
# add a verified span reader before advertising source-preserving export.
SUPPORTED = {"docx", "epub", "html", "htm", "xlsx", "ods", "txt", "srt", "vtt", "ass", "ssa"}
PACKAGES = {"docx", "epub", "xlsx", "ods"}
MAX_UNPACKED = 256 * 1024 * 1024
_TOKEN = re.compile(r'<!--[\s\S]*?-->|<!\[CDATA\[[\s\S]*?\]\]>|<\?[\s\S]*?\?>|<[^>"\']*(?:"[^"]*"[^>"\']*|\'[^\']*\'[^>"\']*)*>|[^<]+')


def _archive(raw: bytes) -> zipfile.ZipFile:
    archive = zipfile.ZipFile(io.BytesIO(raw))
    infos = archive.infolist()
    names = [i.filename for i in infos]
    if (len(infos) > 10000 or sum(i.file_size for i in infos) > MAX_UNPACKED
            or len(set(names)) != len(names)
            or any(".." in PurePosixPath(n).parts or n.startswith(("/", "\\")) or "\\" in n for n in names)):
        archive.close()
        raise ValueError("Unsafe or oversized document archive")
    return archive


def _slot(slots, member, start, end, raw, kind="xml"):
    whitespace = r"(?:\s|&(?:nbsp|#160|#x[aA]0);)"
    leading = len(re.match(whitespace + "*", raw).group())
    trailing = len(re.search(whitespace + "*$", raw).group())
    start += leading
    end -= trailing
    raw = raw[leading:len(raw) - trailing if trailing else None]
    text = html.unescape(raw) if kind in {"xml", "html"} else raw
    if not text.strip() or text.strip().isnumeric():
        return
    slots.append({"member": member, "start": start, "end": end,
                  "raw": raw, "text": text, "kind": kind})


def _xml_slots(content: str, member: str, format: str, slots: list):
    if re.search(r"<!DOCTYPE|<!ENTITY", content, re.I):
        raise ValueError("DTD/entities are not supported in source-preserving documents")
    ElementTree.fromstring(content)
    stack = []
    protected = []
    for token in _TOKEN.finditer(content):
        value = token.group()
        if value.startswith(("<?", "<!")):
            if value.startswith("<![CDATA["):
                raise ValueError("CDATA text requires a dedicated source-preserving reader")
            continue
        if value.startswith("</"):
            if protected and protected[-1] == len(stack):
                protected.pop()
            stack.pop()
        elif value.startswith("<"):
            name = re.match(r"<([^\s/>]+)", value).group(1)
            if format == "ods" and name == "table:table-cell" and re.search(r'\btable:formula\s*=', value):
                if not value.endswith("/>"):
                    protected.append(len(stack) + 1)
            if not value.endswith("/>"):
                stack.append(name)
        elif stack:
            local = stack[-1].split(":")[-1]
            if format == "docx":
                active = local == "t" and any(n.split(":")[-1] == "r" for n in stack)
            elif format == "xlsx":
                active = local == "t" and not any(n.split(":")[-1] in {"f", "rPh"} for n in stack)
            else:
                active = not protected and any(n in {"text:p", "text:h"} for n in stack)
            if active:
                _slot(slots, member, token.start(), token.end(), value)


class _HtmlSlots(HTMLParser):
    def __init__(self, content, member, slots):
        super().__init__(convert_charrefs=False)
        self.content, self.member, self.slots = content, member, slots
        self.lines = [0]
        self.lines.extend(m.end() for m in re.finditer("\n", content))
        self.hidden = []
        self.pending = None

    def _flush(self):
        if self.pending is not None:
            start, end = self.pending
            _slot(self.slots, self.member, start, end, self.content[start:end], "html")
            self.pending = None

    def handle_starttag(self, tag, attrs):
        self._flush()
        if tag in {"script", "style", "svg", "math", "code", "pre"}:
            self.hidden.append(tag)

    def handle_startendtag(self, tag, attrs):
        self._flush()

    def handle_endtag(self, tag):
        self._flush()
        if self.hidden and tag == self.hidden[-1]:
            self.hidden.pop()

    def handle_data(self, data):
        if not self.hidden:
            line, col = self.getpos()
            start = self.lines[line - 1] + col
            if self.pending is None:
                self.pending = (start, start + len(data))
            else:
                self.pending = (self.pending[0], start + len(data))

    def handle_entityref(self, name):
        self.handle_data('&' + name + ';')

    def handle_charref(self, name):
        self.handle_data('&#' + name + ';')

    def handle_comment(self, data):
        self._flush()

    def close(self):
        super().close()
        self._flush()


def _subtitle_slots(content, format, slots):
    offset = 0
    in_cue = False
    blocked = False
    fields = []
    events = False
    cue = {}
    for line in content.splitlines(keepends=True):
        first_slot = len(slots)
        body = line.rstrip("\r\n")
        if format in {"ass", "ssa"}:
            if body.startswith("["):
                events = body.strip().lower() == "[events]"
            if events and body.lower().startswith("format:"):
                fields = [s.strip().lower() for s in body.split(":", 1)[1].split(",")]
            if events and body.lower().startswith("dialogue:"):
                if not fields or fields[-1] != "text":
                    raise ValueError("ASS Events must declare Text as their last field")
                start = body.index(":") + 1
                for _ in range(len(fields) - 1):
                    start = body.index(",", start) + 1
                text = body[start:]
                values = body.split(":", 1)[1].split(",", len(fields) - 1)
                metadata = dict(zip(fields, values))
                cue = {"start": metadata.get("start", "").strip(), "end": metadata.get("end", "").strip(),
                       "speaker": metadata.get("name", "").strip()}
                # Keep override tags, linebreaks and drawing payload untouched.
                drawing = False
                for part in re.finditer(r"\{[^}]*\}|\\[Nnh]|[^{}\\]+|\\.", text):
                    value = part.group()
                    if value.startswith("{"):
                        mode = re.search(r"\\p(\d+)", value)
                        if mode:
                            drawing = int(mode.group(1)) != 0
                    elif not drawing and not value.startswith("\\"):
                        _slot(slots, "", offset + start + part.start(), offset + start + part.end(), value, "subtitle")
        else:
            if not body.strip():
                in_cue = blocked = False
            elif format == "vtt" and (body.startswith(("NOTE", "STYLE", "REGION"))):
                blocked = True
            elif "-->" in body and not blocked:
                in_cue = True
                start, end = body.split("-->", 1)
                cue = {"start": start.strip(), "end": end.strip().split()[0]}
            elif in_cue and not blocked:
                # Timestamp/voice/style tags remain literal source spans.
                for part in re.finditer(r"<[^>]*>|[^<]+", body):
                    if not part.group().startswith("<"):
                        _slot(slots, "", offset + part.start(), offset + part.end(), part.group(), "subtitle")
        for slot in slots[first_slot:]:
            slot["cue"] = cue.copy()
        offset += len(line)


def _docx_segments(content: str, member: str, slots: list, segments: list):
    """Group w:t spans by paragraph without rewriting XML or redistributing runs."""
    if re.search(r"<!DOCTYPE|<!ENTITY", content, re.I):
        raise ValueError("DTD/entities are not supported")
    ElementTree.fromstring(content)
    stack, paragraph = [], None
    paragraph_index = 0
    for token in _TOKEN.finditer(content):
        value = token.group()
        if value.startswith(("<?", "<!")):
            continue
        if value.startswith("</"):
            local = stack[-1].split(":")[-1]
            if local == "p" and paragraph is not None:
                indices = paragraph.pop("slots")
                if indices:
                    parts = [slots[index]["text"] for index in indices]
                    text = parts[0] if len(parts) == 1 else "".join(f"⟪R{i}⟫{part}⟪/R{i}⟫" for i, part in enumerate(parts))
                    segments.append({**paragraph, "slot_indices": indices, "text": text, "display_text": "".join(parts)})
                paragraph = None
            stack.pop()
        elif value.startswith("<"):
            name = re.match(r"<([^\s/>]+)", value).group(1)
            local = name.split(":")[-1]
            if local == "p":
                paragraph = {"member": member, "paragraph_index": paragraph_index,
                             "node_kind": "table_cell" if any(n.split(":")[-1] == "tc" for n in stack) else "body",
                             "slots": [], "protected": False}
                paragraph_index += 1
            if paragraph is not None:
                if local in {"fldChar", "instrText", "drawing", "pict", "tab", "br", "cr", "sym"}:
                    paragraph["protected"] = True
                if local == "pStyle" and re.search(r'(?:Heading|Title)', value, re.I):
                    if paragraph["node_kind"] != "table_cell":
                        paragraph["node_kind"] = "heading"
            if not value.endswith("/>"):
                stack.append(name)
        elif paragraph is not None and stack and stack[-1].split(":")[-1] == "t":
            # Include punctuation/numbers and spaces: they are part of the paragraph.
            index = len(slots)
            slots.append({"member": member, "start": token.start(), "end": token.end(),
                          "raw": value, "text": html.unescape(value), "kind": "xml"})
            paragraph["slots"].append(index)


def read_document(path: Path, *, legacy: bool = False) -> tuple[dict, list[dict]]:
    raw = path.read_bytes()
    format = path.suffix.lower().lstrip(".")
    manifest = {"version": 1, "filename": path.name, "sha256": hashlib.sha256(raw).hexdigest(),
                "format": format, "preserves_source": format in SUPPORTED}
    slots, segments = [], []
    if format == "docx" and not legacy:
        manifest["version"] = 2
    if format not in SUPPORTED:
        return manifest, slots
    if format in PACKAGES:
        with _archive(raw) as archive:
            for name in archive.namelist():
                if format == "docx":
                    selected = bool(re.fullmatch(r"word/(document|header\d+|footer\d+|footnotes|endnotes)\.xml", name))
                elif format == "epub":
                    selected = name.lower().endswith((".xhtml", ".html", ".htm"))
                elif format == "xlsx":
                    selected = name == "xl/sharedStrings.xml" or bool(re.fullmatch(r"xl/worksheets/sheet\d+\.xml", name))
                else:
                    selected = name == "content.xml"
                if not selected:
                    continue
                content = archive.read(name).decode("utf-8")
                if format == "docx" and not legacy:
                    _docx_segments(content, name, slots, segments)
                elif format == "epub":
                    parser = _HtmlSlots(content, name, slots)
                    parser.feed(content)
                    parser.close()
                else:
                    _xml_slots(content, name, format, slots)
    else:
        content = raw.decode("utf-8")  # preserves BOM and newline spelling
        if format in {"html", "htm"}:
            parser = _HtmlSlots(content, "", slots)
            parser.feed(content)
            parser.close()
        elif format in {"srt", "vtt", "ass", "ssa"}:
            _subtitle_slots(content, format, slots)
        else:
            offset = 0
            for line in content.splitlines(keepends=True):
                text = line.rstrip("\r\n")
                start = 1 if offset == 0 and text.startswith("\ufeff") else 0
                _slot(slots, "", offset + start, offset + len(text), text[start:], "plain")
                offset += len(line)
    manifest["slots"] = slots
    if format == "docx" and not legacy:
        manifest["segments"] = segments
        return manifest, [{"i": i, "type": "paragraph", "text": segment["text"],
                           "display_text": segment["display_text"], "source_ref": str(i),
                           "node_kind": segment["node_kind"], "protected": segment["protected"]}
                          for i, segment in enumerate(segments)]
    return manifest, [{"i": i, "type": "subtitle" if "cue" in s else "paragraph", "text": s["text"],
                       "source_ref": str(i), **s.get("cue", {})} for i, s in enumerate(slots)]


def patch_document(source: Path, manifest: dict, chunks: list[dict]) -> bytes:
    if not isinstance(manifest, dict) or not isinstance(chunks, list):
        raise ValueError("Invalid document mapping or translated chunks")
    from translator.text_guards import translation_error, run_parts
    actual, _ = read_document(source, legacy=manifest.get("version") == 1)
    if actual != manifest or not actual.get("preserves_source"):
        raise ValueError("Original document changed or source mapping is unavailable; reimport before preserving export")
    replacements = {}
    seen = set()
    logical = manifest.get("segments", manifest["slots"])
    for chunk in chunks:
        for item in chunk.get("items", []):
            ref = item.get("source_ref")
            if ref is None:
                raise ValueError("Legacy translations have no source mapping; reimport to preserve formatting")
            if not isinstance(ref, str) or ref in seen:
                raise ValueError("Duplicate or invalid source mapping in translated document")
            seen.add(ref)
            try:
                index = int(ref)
                slot = logical[index]
            except (ValueError, IndexError, TypeError):
                raise ValueError("Invalid source mapping") from None
            if str(index) != ref or index < 0 or item.get("text") != slot["text"]:
                raise ValueError("Source text no longer matches the imported document")
            translation = item.get("translation")
            if not chunk.get("translated") or not translation or item.get("error"):
                translation = slot["text"]
            if not isinstance(translation, str):
                raise ValueError("Invalid translated text")
            error = translation_error(slot["text"], translation, slot.get("node_kind", ""))
            if error == 'Numeric data changed in a short document segment' and manifest['format'] == 'docx':
                from translation.docx_review import paragraph_numeric_data
                from translator.text_guards import visible_text
                original_data = paragraph_numeric_data(visible_text(slot['text']))
                translated_data = paragraph_numeric_data(visible_text(translation))
                if not original_data['unsupported'] and original_data == translated_data:
                    error = translation_error(slot['text'], translation, slot.get('node_kind', ''), numeric_equivalent=True)
            if error:
                raise ValueError(f"Unsafe translated segment {ref}: {error}")
            if "segments" in manifest:
                if slot.get("protected") and translation != slot["text"]:
                    raise ValueError(f"Complex paragraph {ref} must remain unchanged")
                indices = slot["slot_indices"]
                texts = run_parts(translation) if len(indices) > 1 else [translation]
                for slot_index, text in zip(indices, texts):
                    physical = manifest["slots"][slot_index]
                    if any(ord(c) < 32 and c not in "\t\n\r" for c in text):
                        raise ValueError("Invalid control character in translation")
                    replacements[str(slot_index)] = physical["raw"] if text == physical["text"] else html.escape(text, quote=False)
                continue
            if translation == slot["text"]:
                replacements[ref] = slot["raw"]
            elif slot["kind"] in {"xml", "html"}:
                if any(ord(c) < 32 and c not in "\t\n\r" for c in translation):
                    raise ValueError("Invalid control character in translation")
                replacements[ref] = html.escape(translation, quote=False)
            else:
                if slot["kind"] == "subtitle" and any(c in translation for c in "\r\n<>{}\\"):
                    raise ValueError("Translation introduced subtitle markup or line breaks")
                replacements[ref] = translation
    by_member = {}
    for i, slot in enumerate(manifest["slots"]):
        by_member.setdefault(slot["member"], []).append((slot, replacements.get(str(i), slot["raw"])))

    def patch(content, member):
        for slot, replacement in reversed(by_member.get(member, [])):
            content = content[:slot["start"]] + replacement + content[slot["end"]:]
        return content

    raw = source.read_bytes()
    if all(replacements.get(str(i), s["raw"]) == s["raw"] for i, s in enumerate(manifest["slots"])):
        return raw
    if manifest["format"] not in PACKAGES:
        return patch(raw.decode("utf-8"), "").encode("utf-8")
    output = io.BytesIO()
    with _archive(raw) as archive, zipfile.ZipFile(output, "w") as result:
        result.comment = archive.comment
        for info in archive.infolist():
            data = archive.read(info.filename)
            if info.filename in by_member:
                data = patch(data.decode("utf-8"), info.filename).encode("utf-8")
                if manifest["format"] != "epub":
                    ElementTree.fromstring(data)
            result.writestr(info, data)
    return output.getvalue()
