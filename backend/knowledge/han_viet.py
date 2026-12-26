"""Offline Hán Việt lookup table for English→Vietnamese literary translation.

Maps English literary/formal words to suggested Hán Việt Vietnamese equivalents.
This is NOT a dictionary for all words — only for words where Hán Việt elevates register.
"""

_HAN_VIET_TABLE: dict[str, list[str]] = {
    # Abstract / philosophical
    "destiny": ["vận mệnh", "số mệnh", "định mệnh"],
    "fate": ["vận mệnh", "số phận"],
    "eternal": ["vĩnh hằng", "thiên thu", "vĩnh cửu"],
    "eternity": ["vĩnh hằng", "thiên thu"],
    "solitude": ["cô độc", "tịch mịch", "đơn côi"],
    "solitary": ["cô độc", "tịch mịch"],
    "imperial": ["đế vương", "hoàng đế"],
    "majesty": ["đế vương", "uy nghiêm"],
    "melancholy": ["u sầu", "bi thương", "sầu muộn"],
    "longing": ["nhung nhớ", "khắc khoải", "thổn thức"],
    "torment": ["dằn vặt", "tra tấn", "giày vò"],
    "anguish": ["đau đớn", "thống khổ", "khổ ải"],
    # Martial / fantasy
    "dominion": ["bản thổ", "lãnh thổ", "cương vực"],
    "realm": ["cõi", "thế giới", "cương vực"],
    "specter": ["bóng ma", "quỷ ảnh", "u linh"],
    "phantom": ["quỷ ảnh", "bóng ma", "hồn ma"],
    # Emotional
    "devotion": ["tận tâm", "trung thành", "chung tình"],
    "betrayal": ["phản bội", "bội ước", "bội nghĩa"],
    "revenge": ["báo thù", "trả món", "hận thù"],
    # Nature / atmospheric
    "twilight": ["hoàng hôn", "bóng tối", "mờ ảo"],
    "dusk": ["hoàng hôn", "chạng vạng"],
    "mist": ["sương mù", "mờ ảo"],
}


def suggest_han_viet(english_word: str) -> list[str] | None:
    """Return suggested Hán Việt equivalents for an English word, or None."""
    return _HAN_VIET_TABLE.get(english_word.lower())


def scan_for_han_viet(text: str) -> dict[str, list[str]]:
    """Scan text for English words that have Hán Việt equivalents.

    Returns mapping of found words to their suggestions.
    """
    found = {}
    text_lower = text.lower()
    for word, suggestions in _HAN_VIET_TABLE.items():
        # Simple word-boundary check
        if (f" {word} " in f" {text_lower} "
                or text_lower.startswith(word + " ")
                or text_lower.endswith(" " + word)):
            found[word] = suggestions
    return found
