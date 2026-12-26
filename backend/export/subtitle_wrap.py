"""
Subtitle Smart Line-Wrap & CPS helper (2C — inspired by Subtitle Edit / VideoCaptioner).

Balances overly long single-line subtitle translations into 2 readable lines
without breaking words or ASS override tags (e.g. `{\\i1}`).
"""

import re

_ASS_TAG_RE = re.compile(r"\{[\\][^}]*\}")


def _visible_len(text: str) -> int:
    return len(_ASS_TAG_RE.sub("", text))


def wrap_subtitle_line(
    text: str,
    max_chars_per_line: int = 42,
    line_break: str = "\n",
) -> str:
    """Wrap a long single-line subtitle into 2 balanced lines.

    - Leaves text untouched if it already contains an explicit line break (`\\n` or `\\N`).
    - Leaves text untouched if its visible length is <= `max_chars_per_line`.
    - Splits cleanly at the word boundary closest to the midpoint (avoiding tiny orphans).
    """
    if not text:
        return text
    if "\n" in text or r"\N" in text:
        return text
    vis = _visible_len(text.strip())
    if vis <= max_chars_per_line:
        return text

    words = text.strip().split(" ")
    if len(words) < 2:
        return text

    target = vis / 2.0
    best_idx = -1
    best_diff = float("inf")
    running = 0
    for i in range(len(words) - 1):
        running += _visible_len(words[i]) + (1 if i > 0 else 0)
        diff = abs(running - target)
        if diff < best_diff:
            best_diff = diff
            best_idx = i + 1

    if best_idx <= 0 or best_idx >= len(words):
        return text

    left = " ".join(words[:best_idx]).strip()
    right = " ".join(words[best_idx:]).strip()
    if not left or not right:
        return text
    return f"{left}{line_break}{right}"
