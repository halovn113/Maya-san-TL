"""
Canonical genre taxonomy for Maya-san TL projects.
Used for project tags, genre→KB mapping, translator prompt blocks, and searchable UI picker.

Genre keys match i18n keys in frontend/src/locales/*.json (genre.*).
"""

# Rich categorized genre catalog fetched by the frontend scrollable tag picker.
GENRE_CATALOG: list[dict[str, str]] = [
    # ── Light Novel / Anime / Fantasy ──
    {"id": "light_novel", "group": "novel", "vi": "Light Novel", "en": "Light Novel"},
    {"id": "isekai", "group": "novel", "vi": "Isekai / Dị giới", "en": "Isekai"},
    {"id": "fantasy", "group": "novel", "vi": "Fantasy / Giả tưởng", "en": "Fantasy"},
    {"id": "dark_fantasy", "group": "novel", "vi": "Dark Fantasy", "en": "Dark Fantasy"},
    {"id": "urban_fantasy", "group": "novel", "vi": "Đô thị dị năng", "en": "Urban Fantasy"},
    {"id": "adventure", "group": "novel", "vi": "Phiêu lưu", "en": "Adventure"},
    {"id": "action", "group": "novel", "vi": "Hành động", "en": "Action"},
    {"id": "litrpg", "group": "novel", "vi": "Hệ thống / LitRPG", "en": "LitRPG / System"},
    {"id": "manga", "group": "novel", "vi": "Manga / Truyện tranh", "en": "Manga / Comics"},
    # ── CJK / Cổ trang / Tu tiên ──
    {"id": "wuxia", "group": "cjk", "vi": "Kiếm hiệp / Võ hiệp", "en": "Wuxia"},
    {"id": "xianxia", "group": "cjk", "vi": "Tiên hiệp / Tu tiên", "en": "Xianxia / Cultivation"},
    {"id": "xuanhuan", "group": "cjk", "vi": "Huyền huyễn", "en": "Xuanhuan"},
    {"id": "palace_drama", "group": "cjk", "vi": "Cung đấu / Trạch đấu", "en": "Palace Drama"},
    {"id": "historical", "group": "cjk", "vi": "Lịch sử / Cổ đại", "en": "Historical"},
    {"id": "korean_historical", "group": "cjk", "vi": "Cổ trang Hàn", "en": "Korean Historical"},
    {"id": "regression", "group": "cjk", "vi": "Trọng sinh / Hồi quy", "en": "Regression / Rebirth"},
    {"id": "dungeon", "group": "cjk", "vi": "Hầm ngục / Thợ săn", "en": "Dungeon / Hunter"},
    # ── Modern / Romance / Drama ──
    {"id": "modern", "group": "modern", "vi": "Hiện đại / Đô thị", "en": "Modern / Urban"},
    {"id": "romance", "group": "modern", "vi": "Ngôn tình / Lãng mạn", "en": "Romance"},
    {"id": "slice_of_life", "group": "modern", "vi": "Đời thường (Slice of Life)", "en": "Slice of Life"},
    {"id": "school_life", "group": "modern", "vi": "Học đường", "en": "School Life"},
    {"id": "comedy", "group": "modern", "vi": "Hài hước", "en": "Comedy"},
    {"id": "drama", "group": "modern", "vi": "Chính kịch / Tâm lý", "en": "Drama"},
    {"id": "psychological", "group": "modern", "vi": "Tâm lý nặng", "en": "Psychological"},
    {"id": "sports", "group": "modern", "vi": "Thể thao", "en": "Sports"},
    {"id": "mystery", "group": "modern", "vi": "Trinh thám / Bí ẩn", "en": "Mystery / Detective"},
    {"id": "thriller", "group": "modern", "vi": "Giật gân / Kinh dị tâm lý", "en": "Thriller"},
    {"id": "horror", "group": "modern", "vi": "Kinh dị / Linh dị", "en": "Horror"},
    # ── Sci-Fi / Mecha / Military ──
    {"id": "sci_fi", "group": "scifi", "vi": "Khoa học viễn tưởng (Sci-Fi)", "en": "Sci-Fi"},
    {"id": "cyberpunk", "group": "scifi", "vi": "Cyberpunk", "en": "Cyberpunk"},
    {"id": "mecha", "group": "scifi", "vi": "Mecha / Robot", "en": "Mecha"},
    {"id": "post_apocalyptic", "group": "scifi", "vi": "Mạt thế / Hậu tận thế", "en": "Post-Apocalyptic"},
    {"id": "military", "group": "scifi", "vi": "Quân sự / Chiến tranh", "en": "Military"},
    # ── Game / Visual Novel / Subtitle ──
    {"id": "game", "group": "media", "vi": "Game UI / RPG", "en": "Game UI / RPG"},
    {"id": "visual_novel", "group": "media", "vi": "Visual Novel / Galgame", "en": "Visual Novel"},
    {"id": "subtitle", "group": "media", "vi": "Phụ đề Phim / Anime", "en": "Subtitles / Anime"},
    {"id": "documentary", "group": "media", "vi": "Phim tài liệu / Podcast", "en": "Documentary / Podcast"},
    # ── Non-Fiction / Technical / Docs ──
    {"id": "technical", "group": "docs", "vi": "Kỹ thuật / IT / Phần mềm", "en": "Technical / IT"},
    {"id": "academic", "group": "docs", "vi": "Học thuật / Nghiên cứu", "en": "Academic / Research"},
    {"id": "business", "group": "docs", "vi": "Kinh doanh / Tài chính", "en": "Business / Finance"},
    {"id": "non_fiction", "group": "docs", "vi": "Sách kỹ năng / Phi hư cấu", "en": "Non-Fiction / Self-Help"},
    {"id": "news", "group": "docs", "vi": "Báo chí / Tin tức", "en": "News / Articles"},
]

GENRES: list[str] = [item["id"] for item in GENRE_CATALOG]

# Map user-facing genre tag → KB convention file genre_match key.
# When a project's first genre matches, Bootstrap auto-selects the right KB.
GENRE_TO_KB: dict[str, str] = {
    "historical": "chinese_palace",
    "palace_drama": "chinese_palace",
    "korean_historical": "chinese_palace",
    "xianxia": "xianxia",
    "xuanhuan": "xianxia",
    "wuxia": "wuxia",
    "isekai": "isekai",
    "light_novel": "isekai",
    "manga": "isekai",
    "litrpg": "isekai",
    "dungeon": "isekai",
    "regression": "isekai",
    "fantasy": "western_fantasy",
    "dark_fantasy": "western_fantasy",
    "adventure": "western_fantasy",
    "action": "western_fantasy",
    "sci_fi": "western_fantasy",
    "cyberpunk": "western_fantasy",
    "mecha": "western_fantasy",
    "post_apocalyptic": "western_fantasy",
    "military": "western_fantasy",
    "horror": "western_fantasy",
    "modern": "modern",
    "urban_fantasy": "modern",
    "slice_of_life": "modern",
    "school_life": "modern",
    "romance": "modern",
    "comedy": "modern",
    "drama": "modern",
    "psychological": "modern",
    "sports": "modern",
    "mystery": "modern",
    "thriller": "modern",
    "game": "isekai",
    "visual_novel": "isekai",
    "subtitle": "modern",
    "documentary": "modern",
    "technical": "modern",
    "academic": "modern",
    "business": "modern",
    "non_fiction": "modern",
    "news": "modern",
}

# Specific cultural/format genres take precedence over broad umbrella tags
# (e.g. ['fantasy', 'isekai'] → 'isekai', ['fantasy', 'xianxia'] → 'xianxia').
_SPECIFIC_GENRE_PRIORITY: dict[str, int] = {
    "palace_drama": 100,
    "xianxia": 95,
    "wuxia": 95,
    "xuanhuan": 92,
    "korean_historical": 92,
    "light_novel": 90,
    "isekai": 90,
    "manga": 88,
    "litrpg": 86,
    "dungeon": 85,
    "regression": 85,
    "visual_novel": 84,
    "game": 84,
    "subtitle": 84,
    "documentary": 82,
    "technical": 82,
    "academic": 82,
    "business": 80,
    "non_fiction": 78,
    "news": 78,
    "historical": 75,
    "sci_fi": 70,
    "cyberpunk": 70,
    "mecha": 70,
    "post_apocalyptic": 68,
    "military": 68,
    "romance": 65,
    "slice_of_life": 65,
    "school_life": 65,
    "mystery": 60,
    "thriller": 60,
    "horror": 60,
    "psychological": 58,
    "dark_fantasy": 55,
    "urban_fantasy": 55,
    "modern": 40,
    "fantasy": 30,
    "action": 20,
    "adventure": 20,
    "comedy": 20,
    "drama": 20,
    "sports": 20,
}


def pick_primary_genre(genres: list[str] | str | None) -> str:
    """Pick the most specific genre tag for KB/prompt selection."""
    if isinstance(genres, str):
        return genres.strip().lower()
    if not isinstance(genres, list):
        return ""
    cleaned = [g.strip().lower() for g in genres if isinstance(g, str) and g.strip()]
    if not cleaned:
        return ""
    return max(cleaned, key=lambda g: _SPECIFIC_GENRE_PRIORITY.get(g, 50))
