"""Deterministic document safeguards, shared by translation, cache and export."""
import re
import unicodedata
from collections import Counter

POLICY_VERSION = "document-guards-v3-narrative-context"
RUN_MARKER = re.compile(r"⟪/?R\d+⟫")
RUN_PART = re.compile(r"⟪R(\d+)⟫(.*?)⟪/R\1⟫", re.S)
_INTERNAL_ID = re.compile(r"#\d+\.\d+\s*:")
_CODE = re.compile(r"[A-Z]+\d+(?:\s*\(\d+\))?")
_META = re.compile(r"no source text (?:was |has been )?provided|please (?:send|provide) (?:the |some )?text|as an ai language model", re.I)


def visible_text(text: str) -> str:
    return RUN_MARKER.sub("", text)


def is_translatable(text: str) -> bool:
    text = visible_text(text).strip()
    if not text or _CODE.fullmatch(text):
        return False
    return any(unicodedata.category(char).startswith("L") for char in text)


def minimal_context(text: str, node_kind: str = "") -> bool:
    return node_kind in {"table_cell", "heading"} or len(visible_text(text).strip()) <= 80


def minimal_route(text: str, node_kind: str = '', content_type: str = '') -> bool:
    """Routing is separate from short-segment safety checks."""
    if node_kind in {'table_cell', 'heading', 'metadata'}:
        return True
    if content_type == 'novel' and node_kind in {'', 'body', 'paragraph'}:
        return False
    return minimal_context(text, node_kind)


def run_parts(text: str) -> list[str]:
    matches = list(RUN_PART.finditer(text))
    if not matches or "".join(match.group() for match in matches) != text:
        raise ValueError("Invalid document run markers or unmarked text")
    if [int(match[1]) for match in matches] != list(range(len(matches))):
        raise ValueError("Document run markers must be unique and ordered")
    return [match[2] for match in matches]


def translation_error(source: str, target: str, node_kind: str = "", *, numeric_equivalent: bool = False) -> str | None:
    if not isinstance(target, str):
        return "Translation must be text"
    if not is_translatable(source):
        return None if source == target else "Non-translatable text changed"
    if not target.strip():
        return "Empty translation"
    if Counter(_INTERNAL_ID.findall(target)) - Counter(_INTERNAL_ID.findall(source)):
        return "Previous-translation index leaked into output"
    if _META.search(target) and not _META.search(source):
        return "Model returned a missing-input or meta response"
    if target.lstrip().startswith(("```", "[{", "<think>")):
        return "Model output contains a protocol or thinking wrapper"
    if Counter(re.findall(r"⟦\d+⟧", source)) != Counter(re.findall(r"⟦\d+⟧", target)):
        return "Locked terminology markers changed"
    markers = RUN_MARKER.findall(source)
    if RUN_MARKER.findall(target) != markers:
        return "Document run markers changed"
    if markers:
        try:
            sources, targets = run_parts(source), run_parts(target)
        except ValueError as exc:
            return str(exc)
        for original, translated in zip(sources, targets):
            if not is_translatable(original) and original != translated:
                return "Protected run text changed"
    plain_source, plain_target = visible_text(source), visible_text(target)
    if minimal_context(source, node_kind):
        if len(plain_target) > max(100, len(plain_source) * 3.5):
            return "Short document segment expanded abnormally"
        if node_kind and not numeric_equivalent and Counter(re.findall(r"\d+(?:[.,]\d+)*", plain_source)) != Counter(re.findall(r"\d+(?:[.,]\d+)*", plain_target)):
            return "Numeric data changed in a short document segment"
        if node_kind and Counter(re.findall(r"\b[A-Z]+\d+\b", plain_source)) != Counter(re.findall(r"\b[A-Z]+\d+\b", plain_target)):
            return "Document identifier changed"
    lines = [line.strip() for line in plain_target.splitlines() if len(line.strip()) > 40]
    if any(count >= 3 for count in Counter(lines).values()):
        return "Repeated translation text"
    return None
