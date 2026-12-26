"""Read-only DOCX paragraph views and source-aware, approval-only text patches."""
import copy
import hashlib
import html
import re
from pathlib import Path
from collections import Counter

from parser.source_document import _archive, _TOKEN, read_document
from translator.text_guards import run_parts, translation_error, is_translatable

ISSUES = {"boundary_punctuation", "word_order", "context_sense", "duplication", "terminology"}


def paragraph_views(source: Path, manifest: dict, chunks: list[dict]) -> list[dict]:
    filename = manifest.get("filename", "")
    if not isinstance(filename, str) or Path(filename).name != filename or any(char in filename for char in "\\/:"):
        raise ValueError("Invalid DOCX source filename")
    actual, _ = read_document(source, legacy=manifest.get("version") == 1)
    if actual != manifest:
        raise ValueError("Source mapping or document changed")
    drafts = {}
    for chunk in chunks:
        for item in chunk.get("items", []):
            ref = item.get("source_ref")
            if ref is None or ref in drafts:
                raise ValueError("Missing or duplicate source ref")
            drafts[ref] = item
    slots = manifest["slots"]
    by_member = {}
    for index, slot in enumerate(slots):
        by_member.setdefault(slot["member"], []).append((index, slot))
    logical = {}
    if manifest.get("version") == 2:
        for index, segment in enumerate(manifest["segments"]):
            ref = str(index)
            draft = drafts.get(ref)
            text = draft.get("translation", segment["text"]) if draft else segment["text"]
            parts = run_parts(text) if len(segment["slot_indices"]) > 1 else [text]
            for position, slot_index in enumerate(segment["slot_indices"]):
                logical[slot_index] = (ref, position, parts[position])
    else:
        logical = {index: (str(index), 0, drafts.get(str(index), {}).get("translation", slot["text"])) for index, slot in enumerate(slots)}
    result = []
    with _archive(source.read_bytes()) as archive:
        for member, mapped in by_member.items():
            content = archive.read(member).decode("utf-8")
            stack, paragraph, run_start, hyperlink = [], None, None, None
            paragraph_index = 0
            for token in _TOKEN.finditer(content):
                value = token.group()
                if value.startswith(("<?", "<!")):
                    continue
                if value.startswith("</"):
                    local = stack[-1].split(":")[-1]
                    if local == "p" and paragraph:
                        paragraph["source"] = render(paragraph, "source")
                        paragraph["draft"] = render(paragraph, "draft")
                        if paragraph["slots"]:
                            result.append(paragraph)
                        paragraph = None
                    if local == "r":
                        run_start = None
                    if local == "hyperlink":
                        hyperlink = None
                    stack.pop()
                    continue
                if value.startswith("<"):
                    name = re.match(r"<([^\s/>]+)", value).group(1)
                    local = name.split(":")[-1]
                    if local == "p":
                        paragraph = {"paragraph_id": f"{member}:p{paragraph_index}", "member": member,
                                     "node_kind": "table_cell" if any(n.split(":")[-1] == "tc" for n in stack) else "body",
                                     "slots": [], "parts": [], "protected": False}
                        paragraph_index += 1
                    if local == "r":
                        run_start = token.start()
                    if local == "hyperlink":
                        hyperlink = value
                    if paragraph:
                        if local in {"fldChar", "instrText", "drawing", "pict", "object", "del", "ins", "txbxContent", "sym"}:
                            paragraph["protected"] = True
                        if local in {"br", "cr", "tab"}:
                            if local == "tab":
                                control = "\t"
                            elif re.search(r'(?:\w+:)?type=[\"\x27](page|column)[\"\x27]', value):
                                control = "\n[PAGE/COLUMN BREAK]\n"
                            else:
                                control = "\n"
                            paragraph["parts"].append({"control": control})
                        if local == "pStyle" and re.search("Heading|Title", value, re.I):
                            paragraph["node_kind"] = "heading" if paragraph["node_kind"] != "table_cell" else "table_cell"
                    if not value.endswith("/>"):
                        stack.append(name)
                    continue
                if paragraph and stack and stack[-1].split(":")[-1] == "t":
                    candidates = [(index, slot) for index, slot in mapped if token.start() <= slot["start"] and slot["end"] <= token.end()]
                    if len(candidates) > 1:
                        raise ValueError("Ambiguous source text slot")
                    # Prefix/suffix trimmed in legacy v1 stay immutable.
                    start, end = token.start(), token.end()
                    if candidates:
                        index, slot = candidates[0]
                        if start < slot["start"]:
                            paragraph["parts"].append({"literal": html.unescape(content[start:slot["start"]])})
                        ref, position, draft = logical[index]
                        entry = {"run_ref": f"s{index}", "source_ref": ref, "position": position,
                                 "source": slot["text"], "draft": draft,
                                 "style_id": hashlib.sha256((content[run_start:start] if run_start is not None else "").encode()).hexdigest()[:12],
                                 "hyperlink": bool(hyperlink), "editable": is_translatable(slot["text"])}
                        paragraph["slots"].append(entry)
                        paragraph["parts"].append({"run_ref": entry["run_ref"]})
                        if slot["end"] < end:
                            paragraph["parts"].append({"literal": html.unescape(content[slot["end"]:end])})
                    else:
                        paragraph["parts"].append({"literal": html.unescape(value)})
    originals = manifest.get("segments", slots)
    known_refs = set(str(index) for index in range(len(originals)))
    if set(drafts) - known_refs:
        raise ValueError("Unknown translated source ref")
    for ref, item in drafts.items():
        if item.get("text") != originals[int(ref)]["text"]:
            raise ValueError("Translated source text no longer matches its physical mapping")
    if manifest.get("version") == 2:
        for paragraph in result:
            if any(originals[int(slot["source_ref"])].get("protected") for slot in paragraph["slots"]):
                paragraph["protected"] = True
    return result


def render(paragraph: dict, field: str, patches: dict | None = None) -> str:
    by_ref = {slot["run_ref"]: slot for slot in paragraph["slots"]}
    output = []
    for part in paragraph["parts"]:
        if "run_ref" in part:
            ref = part["run_ref"]
            value = patches.get(ref, by_ref[ref][field]) if patches is not None else by_ref[ref][field]
            output.append(value)
        else:
            output.append(part.get("control", part.get("literal", "")))
    return "".join(output)


def boundary_findings(paragraph: dict) -> list[dict]:
    if paragraph["protected"]:
        return []
    slots = {slot["run_ref"]: slot for slot in paragraph["slots"]}
    refs = [part["run_ref"] for part in paragraph["parts"] if "run_ref" in part]
    patches = {ref: slots[ref]["draft"] for ref in refs}
    reasons = []
    # Check each boundary only when the intervening source fragment is whitespace.
    parts = paragraph["parts"]
    for index, part in enumerate(parts):
        ref = part.get("run_ref")
        if not ref or not slots[ref]["editable"]:
            continue
        previous = None
        for earlier in reversed(parts[:index]):
            if "control" in earlier or earlier.get("literal", "").strip():
                break
            if "run_ref" in earlier:
                previous = slots[earlier["run_ref"]]
                break
        if previous is None:
            continue
        slot = slots[ref]
        source, draft = slot["source"], patches[ref]
        preceding = patches[previous["run_ref"]]
        if (not previous.get("hyperlink") and not slot.get("hyperlink")
                and re.match(r"^:\s+[^:]", source) and not previous["source"].rstrip().endswith(":")
                and not re.match(r"^\s*[:：]", draft) and not re.search(r"[:：.!?。！？]\s*$", preceding)
                and not re.search(r"::|https?://|\d:\d|[=<>`{}]", paragraph["source"])
                and not re.search(r'[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]', previous['source'] + source)):
            patches[ref] = ": " + draft.lstrip()
            draft = patches[ref]
            reasons.append("missing_boundary_colon")
        if re.match(r"^\.\s+\S", source) and not re.match(r"^\s*[.!?。！？]", draft) and not re.search(r"[.!?。！？]\s*$", preceding):
            patches[ref] = ". " + draft.lstrip()
            reasons.append("missing_sentence_separator")
        source_colons = (1 if previous["source"].rstrip().endswith(":") else 0) + (1 if source.lstrip().startswith(":") else 0)
        if source_colons == 1 and preceding.rstrip().endswith(":") and re.match(r"^\s*:\s+[^:]", draft) and "::" not in paragraph["source"]:
            patches[ref] = re.sub(r"^(\s*):\s*", r"\1", draft, count=1)
            reasons.append("duplicated_boundary_colon")
    if not reasons:
        return []
    return [{"paragraph_id": paragraph["paragraph_id"], "issue_type": "boundary_punctuation", "reason": ", ".join(reasons),
             "patches": [{"run_ref": ref, "text": patches[ref]} for ref in refs]}]


def normalize_review_finding(paragraph: dict, finding: dict) -> dict:
    """Expand explicit sparse patches using unchanged draft slots, never guessed refs.

    The internal validator and stored/apply contract remain complete and ordered.
    """
    if not isinstance(finding, dict) or finding.get("paragraph_id") != paragraph["paragraph_id"]:
        raise ValueError("Reviewer returned an invalid paragraph ID")
    patches = finding.get("patches")
    slots = paragraph["slots"]
    if not isinstance(patches, list) or not patches or len(patches) > len(slots):
        raise ValueError("Reviewer patches must contain one or more known text slots")
    expected = {slot["run_ref"] for slot in slots}
    changes = {}
    for patch in patches:
        if not isinstance(patch, dict) or not isinstance(patch.get("run_ref"), str):
            raise ValueError("Reviewer patch is missing a physical slot ref")
        ref = patch["run_ref"]
        if ref not in expected or ref in changes:
            raise ValueError("Reviewer slot refs must be known and unique")
        if not isinstance(patch.get("text"), str):
            raise ValueError("Reviewer patch text must be a string")
        changes[ref] = patch["text"]
    complete = [{"run_ref": slot["run_ref"], "text": changes.get(slot["run_ref"], slot["draft"])} for slot in slots]
    return validate_finding(paragraph, {**finding, "patches": complete})


def paragraph_numeric_data(text: str) -> dict:
    """Separate identifiers from simple EN/ID/VI count expressions.

    ponytail: compound number words are not inferred; report unsupported phrases
    instead of matching only their last digit word.
    """
    # A named ordinal count, not an arbitrary use of "first" or "đầu".
    text = re.sub(r'\bfirst[ ]+time\b|\blần[ ]+đầu[ ]+tiên\b', 'ORDINAL_FIRST_TIME', text, flags=re.I)
    ordinal_count = text.count('ORDINAL_FIRST_TIME')
    identifiers = Counter(re.findall(r"\b[A-Z]+\d+\b", text))
    text = re.sub(r"\b[A-Z]+\d+\b", " ", text)
    words = {
        'zero': '0', 'one': '1', 'two': '2', 'three': '3', 'four': '4', 'five': '5',
        'six': '6', 'seven': '7', 'eight': '8', 'nine': '9', 'ten': '10',
        'nol': '0', 'satu': '1', 'dua': '2', 'tiga': '3', 'empat': '4', 'lima': '5',
        'enam': '6', 'tujuh': '7', 'delapan': '8', 'sembilan': '9', 'sepuluh': '10',
        'không': '0', 'một': '1', 'hai': '2', 'ba': '3', 'bốn': '4', 'tư': '4',
        'năm': '5', 'sáu': '6', 'bảy': '7', 'tám': '8', 'chín': '9', 'mười': '10',
    }
    extra = {'twenty', 'thirty', 'forty', 'fifty', 'sixty', 'seventy', 'eighty', 'ninety',
             'hundred', 'thousand', 'million', 'negative', 'minus', 'point', 'belas', 'puluh', 'ratus',
             'ribu', 'juta', 'negatif', 'koma', 'mươi', 'trăm', 'nghìn', 'ngàn', 'triệu', 'tỷ', 'phẩy', 'lẻ', 'linh', 'âm',
             'eleven', 'twelve', 'thirteen', 'fourteen', 'fifteen', 'sixteen', 'seventeen', 'eighteen', 'nineteen',
             'first', 'second', 'third', 'fourth', 'half', 'separuh', 'nửa'}
    number_word = '|'.join(sorted(set(words) | extra, key=len, reverse=True))
    noun = r'players?|persons?|people|times?|rounds?|teams?|tables?|tiles?|points?|pemain|orang|kali|ronde|tim|meja|batu|poin|người|lần|vòng|đội|bàn|quân|điểm'
    pattern = re.compile(r'\b((?:' + number_word + r')(?:[\s-]+(?:' + number_word + r'))*)\s+(?=' + noun + r'\b)', re.I)
    unsupported = []
    replacements = []
    for match in pattern.finditer(text):
        phrase = match[1].lower()
        prefix = text[:match.start()]
        if (phrase not in words or re.search(r'(?:\d|\d[.,])\s*$', prefix)
                or re.search(r'(?:' + number_word + r')\s+(?:and|và)\s*$', prefix, re.I)):
            unsupported.append(match[1])
            continue
        replacements.append((match.start(), match.end(), words[phrase] + ' '))
    for start, end, replacement in reversed(replacements):
        text = text[:start] + replacement + text[end:]
    return {'quantities': Counter(re.findall(r'(?<![\w])[-−+]?\d+(?:[.,]\d+)*', text)),
            'identifiers': identifiers, 'unsupported': unsupported, 'first_time': ordinal_count}


def paragraph_numbers(text: str) -> Counter:
    return paragraph_numeric_data(text)['quantities']


def validate_finding(paragraph: dict, finding: dict) -> dict:
    if paragraph["protected"] or finding.get("paragraph_id") != paragraph["paragraph_id"] or finding.get("issue_type") not in ISSUES:
        raise ValueError("Invalid or protected review paragraph")
    if not isinstance(finding.get("reason"), str) or not 0 < len(finding["reason"]) <= 2000:
        raise ValueError("Invalid review reason")
    patches = finding.get("patches")
    slots = paragraph["slots"]
    if not isinstance(patches, list) or len(patches) != len(slots):
        raise ValueError("Review must preserve every physical text slot")
    expected = [slot["run_ref"] for slot in slots]
    if any(not isinstance(patch, dict) for patch in patches) or [patch.get("run_ref") for patch in patches] != expected:
        raise ValueError("Review slot refs must be unique, ordered and exact")
    for slot, patch in zip(slots, patches):
        text = patch.get("text")
        if not isinstance(text, str) or len(text) > max(2000, len(slot["source"]) * 5) or any(ord(c) < 32 and c not in "\n\t\r" for c in text):
            raise ValueError("Invalid review text")
        if not slot["editable"] and text != slot["source"]:
            raise ValueError("Protected numeric/symbol text changed")
        if slot["editable"] and not text.strip():
            raise ValueError("Review cannot empty a styled text slot")
        if slot["hyperlink"] and text != slot["draft"]:
            raise ValueError("Hyperlink wording needs manual editing; automatic review does not move linked meaning")
    changes = {patch["run_ref"]: patch["text"] for patch in patches}
    proposed = render(paragraph, "draft", changes)
    if len(proposed) > max(300, len(paragraph["source"]) * 3.5):
        raise ValueError("Review expanded the paragraph abnormally")
    # Paragraph checks, not per-run numeric positions, permit word-order corrections.
    source_data = paragraph_numeric_data(paragraph["source"])
    proposed_data = paragraph_numeric_data(proposed)
    if source_data['unsupported'] or proposed_data['unsupported']:
        if proposed != paragraph["draft"]:
            raise ValueError("Unsupported number-word expression; keep explicit source digits or review manually")
    source_numbers = source_data['quantities']
    proposed_numbers = proposed_data['quantities']
    if source_numbers != proposed_numbers:
        raise ValueError(f"Review changed paragraph numeric data (expected {dict(source_numbers)}, got {dict(proposed_numbers)}). Preserve source digits explicitly.")
    if source_data['first_time'] != proposed_data['first_time']:
        raise ValueError('Review changed ordinal occurrence data')
    if source_data['identifiers'] != proposed_data['identifiers']:
        raise ValueError("Review changed paragraph identifiers")
    error = translation_error(paragraph['source'], proposed, numeric_equivalent=True)
    if error:
        raise ValueError(error)
    return {**finding, "source": paragraph["source"], "draft": paragraph["draft"], "proposed": proposed,
            "style_warning": len({slot["style_id"] for slot in slots}) > 1}


def merge_findings(draft: list[dict], paragraphs: list[dict], findings: list[dict], manifest: dict) -> list[dict]:
    result = copy.deepcopy(draft)
    items = {item["source_ref"]: item for chunk in result for item in chunk.get("items", [])}
    views = {paragraph["paragraph_id"]: paragraph for paragraph in paragraphs}
    touched = set()
    for finding in findings:
        pid = finding["paragraph_id"]
        if pid in touched or pid not in views:
            raise ValueError("Duplicate or unknown paragraph finding")
        touched.add(pid)
        paragraph = views[pid]
        validate_finding(paragraph, finding)
        for slot, patch in zip(paragraph["slots"], finding["patches"]):
            ref = slot["source_ref"]
            if ref not in items:
                raise ValueError("Missing draft slot; complete translation before paragraph review")
            item = items[ref]
            if manifest.get("version") == 1:
                item["translation"] = patch["text"]
            else:
                segment = manifest["segments"][int(ref)]
                parts = run_parts(item.get("translation", segment["text"])) if len(segment["slot_indices"]) > 1 else [item.get("translation", segment["text"])]
                parts[slot["position"]] = patch["text"]
                item["translation"] = "".join(f"⟪R{i}⟫{text}⟪/R{i}⟫" for i, text in enumerate(parts)) if len(parts) > 1 else parts[0]
            item.pop("error", None)
    return result
