"""
VietPhrase longest-match segmentation + lookup.

Translates Chinese text by finding the longest known term at each position.
Falls back to character-by-character for unknown segments.
"""

from .loader import get_dict, is_loaded

MAX_WORD_LEN = 8  # max Chinese word length to try


def translate(text: str) -> str:
    """
    Segment Chinese text by longest-match and translate each segment.
    Falls back to character-by-character for unknown segments.
    Returns Vietnamese string.
    """
    if not is_loaded():
        return ""

    d = get_dict()
    result: list[str] = []
    i = 0
    n = len(text)

    while i < n:
        matched = False
        for length in range(min(MAX_WORD_LEN, n - i), 0, -1):
            segment = text[i : i + length]
            if segment in d:
                result.append(d[segment])
                i += length
                matched = True
                break
        if not matched:
            # Unknown character: keep as-is (proper nouns, punctuation)
            result.append(text[i])
            i += 1

    return " ".join(result)


def lookup_term(term: str) -> str | None:
    """Direct single-term lookup (for glossary injection)."""
    if not is_loaded():
        return None
    return get_dict().get(term)
