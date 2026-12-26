"""
Translator AI - stateless translation engine.

Key design:
- Translator AI only translates and stays stateless
- Receives rebuilt context from the Director side
- Obeys translation rules from project memory and language settings
"""

import logging
import hashlib
import json
import re
import unicodedata
import httpx
from typing import Optional

from director.ai_provider import AiConfig, AiProvider, RoleConfig, create_provider_from_role
from translator.text_guards import is_translatable, minimal_route, translation_error

logger = logging.getLogger("novelflow.translator.ai")

_LANG_NAMES: dict[str, str] = {
    "vi": "Vietnamese (Tieng Viet)",
    "ja": "Japanese",
    "en": "English",
    "zh": "Chinese Simplified",
    "zh-tw": "Chinese Traditional",
    "ko": "Korean",
    "fr": "French",
    "de": "German",
    "es": "Spanish",
    "pt": "Portuguese",
    "it": "Italian",
    "ru": "Russian",
    "ar": "Arabic",
    "th": "Thai",
    "id": "Indonesian",
    "ms": "Malay",
    "nl": "Dutch",
    "pl": "Polish",
    "tr": "Turkish",
    "uk": "Ukrainian",
    "hi": "Hindi",
}


def _lang_name(code: str) -> str:
    return _LANG_NAMES.get(code.lower(), code)


# Literary translation reads stiff/"translationese" at very low temperature. A mid value
# gives the model room to rephrase naturally while glossary/locked terms stay hard constraints.
TRANSLATE_TEMPERATURE = 0.6

# DeepSeek V4 (and other hybrid models) default to thinking mode: the reasoning
# trace is emitted as output tokens and eats into max_tokens. With a translation-
# sized budget the JSON answer gets truncated → parse fails → the batch fragments
# into expensive item-by-item calls. Reserve headroom for the trace so the actual
# answer survives. (Cap only bounds output; unused headroom costs nothing.)
_THINKING_OUTPUT_RESERVE = 4096

# ── System prompt, split static (cacheable) / variable (per-chunk) ────────────
# Phase 1 caching: the system message is built from PROJECT-STABLE parts only
# (rules + one genre block + style + custom rule + output format). It is byte-
# identical across every chunk of a project, so DeepSeek auto-caches it (cache
# read ≈ 0.1× input price). The PER-CHUNK variable parts (context / glossary /
# characters) move to the USER message instead — see _build_user_block().
# 2D: only the ONE genre block matching the project's genre is injected.

_PROMPT_PREFIX = """You are a professional literary translator. Translate the provided text into {target_lang}.

## Critical Instructions
1. Detect the source language automatically. Do not assume a fixed source language.
2. Your output must be in {target_lang} only, never in any other language.
3. Do not mix English or any third language into the final output unless the source intentionally contains that foreign-language fragment.
4. Do not copy or pass through the original text. Always produce a natural {target_lang} translation.
5. If the text is already in {target_lang}, still rewrite it naturally in {target_lang}.
6. Do not output chain-of-thought, analysis, reasoning, or thinking tags.
7. Preserve any placeholder token of the form ⟦number⟧ (e.g. ⟦0⟧, ⟦12⟧) EXACTLY and unchanged in your output. Do not translate it, alter its digits, add spaces inside it, or drop it. Treat each ⟦number⟧ as an opaque proper noun and place it where that noun belongs in the {target_lang} sentence.

## Naturalness (most important — avoid translationese)
- Translate the MEANING and EFFECT, not the words. Never mirror the source sentence
  structure or word order.
- Write the way a native {target_lang} novelist would write it: idiomatic, fluent,
  with natural rhythm. The reader must not feel it was translated.
- You MAY split, merge, or reorder sentences when {target_lang} reads more smoothly that way.
- Avoid stiff calques and literal constructions; prefer the phrasing a {target_lang} reader expects.
- WORD ORDER: lead with the SUBJECT, not the verb. Source languages (esp. Chinese/Japanese)
  use existential/inverted patterns "[place], [verb]-there [subject]" — do NOT carry that
  order over. Rewrite subject-first the way the target language naturally does.
  e.g. 脚前的青砖上，横陈着一具男子的尸体 → "Một xác đàn ông nằm sõng soài trên nền gạch xanh
  trước chân" (subject "xác đàn ông" first), NOT "Trên nền gạch xanh, nằm ngang một xác đàn ông".
- Drop literal passive calques ("bị bao phủ bởi", "được làm bởi"); use the active/natural
  phrasing a native writer would ("phủ kín bởi" → "chìm trong / bị … bao trùm" as fits).

## Translation Style
- Preserve tone, style, and emotional nuance.
- Maintain character speech patterns consistently.
- Honorifics: {honorific_rule}
- Names: {name_rule}
"""

# One block per genre — only the matching one is injected (2D). Unknown genre
# falls back to ALL blocks so guidance is never lost.
_GENRE_BLOCKS: dict[str, str] = {
    "chinese_palace": """
## Titles, Ranks, and Honorifics — Chinese Palace/Court Drama
- Eunuch/Chamberlain + surname → "surname + công công" (e.g. Chamberlain Li = "Lý công công", NOT "Thám giám Lý")
- Emperor → "Hoàng thượng" or "Bệ hạ". CRITICAL: "Hoàng thượng", "Bệ hạ", "Thánh thượng" are ALL reserved EXCLUSIVELY for the Emperor. Do NOT use any of them for ministers, generals, viceroys, or any non-emperor character.
- Empress → "Hoàng hậu" or "Nương nương"
- Concubine → "Quý tần", "Tần", "Nương nương" depending on rank
- Minister + surname → "surname + đại nhân" (e.g. Minister Wang = "Vương đại nhân")
- General + surname → "surname + tướng quân"
- Admiral / Fleet Commander → "Đề đốc" or "Đại soái"
- Viceroy / Governor-General → "Tổng đốc"
- "My lord" (addressing a minister/official) → "Đại nhân" or "Thưa ngài". NOT a full sentence — keep it as a short address only.
- Generic address ("Your excellency", address without confirmed imperial rank) → "Đại nhân" by default. Only use "Bệ hạ" / "Hoàng thượng" when the dialogue explicitly addresses the Emperor.
""",
    "chinese_wuxia": """
## Titles, Ranks, and Honorifics — Chinese Wuxia/Xianxia
- Master/Teacher → "sư phụ", "tiền bối"
- Sect Leader + surname → "surname + chưởng môn"
- Senior disciple → "sư huynh", "sư tỷ"; junior → "sư đệ", "sư muội"
""",
    "korean": """
## Titles, Ranks, and Honorifics — Korean Historical
- Eunuch → "thái giám" or "hoạn quan"
- King → "đại vương" or "vương"; Queen → "vương hậu"
""",
    "japanese": """
## Titles, Honorifics, and Register — Japanese / Isekai / Light Novel
- Japanese honorific suffixes (-san, -sama, -kun, -chan, -senpai, -sensei) often survive in an
  English source. Convert them to natural Vietnamese ADDRESS, do not keep the suffix:
  -san → context pronoun (anh/chị/cậu); -sama → "ngài" / "đại nhân"; -senpai → "tiền bối" / "đàn anh-chị";
  -sensei → "thầy/cô" (or "tiên sinh" in a period setting); -kun → friendly (cậu + name);
  -chan → affectionate (bé/nhóc + name).
- Common terms: Demon Lord/Maou → "Ma Vương"; Hero/Yuusha → "Dũng Giả"; Saint → "Thánh Nữ";
  Guild → "Hội"; Adventurer → "nhà thám hiểm"; Skill/Status → keep the game-like noun naturally.
- REGISTER (most important for naturalness): young companions and party members speak CASUALLY —
  use "tôi/cậu/tớ" by default, "tao/mày" only when very close or rude. Reserve lofty "ta/ngươi"
  for arrogant nobles, demons, or ancient beings. Do NOT make everyone speak in stiff "tôi/bạn".
""",
    "western": """
## Titles, Honorifics, and Register — Western / Fantasy
- Sir + name → "Ngài + name" (Sir Lancelot → "Ngài Lancelot"); address a knight as "thưa ngài".
- Lord/Lady → "lãnh chúa" / "phu nhân" / "tiểu thư" by context; "My Lord" → "thưa ngài / lãnh chúa".
- King/Queen/Prince/Princess → "Quốc vương / Vương hậu / Vương tử / Công chúa"; royalty says "ta", a subject says "thần / hạ thần". Knight → "kỵ sĩ"; Mage/Wizard → "pháp sư"; Guild → "Hội".
- REGISTER: companions and peers use "tôi/cậu/anh/em" chosen by age & gender — never flat "bạn" for everyone. Match the relationship, the way a Vietnamese novelist would.
- Preserve understatement and intensity; do not make neutral descriptions dramatic.
- Medieval/formal English vocabulary → prefer Hán Việt equivalents: "destiny" → "vận mệnh", "eternal" → "vĩnh hằng", "solitude" → "tịch mịch", "imperial" → "đế vương".
""",
    "modern": """
## Modern / Contemporary → Vietnamese
- Register mirrors Vietnamese social layers, not English politeness:
  - Close friends same age: "tao/mày" (gritty), "tớ/cậu" (soft), "anh/em" (warm)
  - Office/professional: "tôi / anh/chị / sếp"
  - Strangers: "tôi / ông/bà / anh/chị"
- English "you" is CONTEXTUAL in Vietnamese. Choose by age gap + relationship, not literal.
- Modern slang: localize to Vietnamese Gen-Z slang if the source uses contemporary slang, but do NOT overuse.
- Keep contractions natural: "I'm not going" → "Tôi không đi đâu" (not "Tôi không sẽ đi").
""",
    "romance": """
## Romance → Vietnamese
- Emotional beats: English "I love you" is cheap; Vietnamese earns it through gesture and address shifts.
- Progression of intimacy: surname → given name → "anh/em" → "chồng/vợ" (or contextual equivalents).
- Inner monologue: use Hán Việt for longing and melancholy ("nhung nhớ", "dằn vặt", "khắc khoải").
- Physical descriptions: English is explicit; Vietnamese is suggestive ("làn da trắng ngần" not just "white skin").
- Terms of endearment: "darling" → "người yêu / em / anh" by context; "my love" → "tình yêu của anh / em".
""",
    "scifi": """
## Sci-Fi → Vietnamese
- Technical terms: translate functionally, not literally. "Warp drive" → "động cơ không gian cong" (not "lái méo"). "AI" → "trí tuệ nhân tạo" or "AI" depending on register.
- Alien/foreign register: use slightly stiff or archaic Vietnamese for non-human entities to create distance.
- Military rank: use Vietnamese military equivalents ("Đại tá", "Thiếu úy", "Thống chế").
""",
    "slice_of_life": """
## Slice of Life → Vietnamese
- Everyday language: use colloquial Southern or Northern Vietnamese depending on target audience setting.
- Family address: "Mom/Dad" → "Mẹ/Ba" (South) or "Mẹ/Bố" (North); "Grandma" → "Bà Nội/Ngoại".
- School setting: "Teacher" → "Cô/Thầy"; "Senior/Junior" → "Anh chị/Khóa trên" / "Em/Khóa dưới".
- Keep dialogue light and natural. Avoid dramatic Hán Việt unless character is bookish.
""",
    "game": """
## Game UI / Visual Novel
- Keep UI labels, skill descriptions, and item text concise and punchy.
- Preserve all format placeholders, variables, tags, and escape sequences EXACTLY (e.g. {name}, %s, %d, \\n, [color=...], <br>).
- Match character voice in dialogue; avoid overly archaic phrasing unless the character is noble/ancient.
""",
    "subtitle": """
## Subtitles / Film / Video
- Keep lines short, spoken, and immediately readable at natural speaking speed.
- Prefer everyday spoken phrasing over literary prose; drop filler words when safe.
- Preserve speaker intent, humor, and timing without adding footnotes or explanations.
""",
    "technical": """
## Technical / Non-Fiction / Academic
- Prioritize accuracy, clarity, and terminological consistency over literary flourish.
- Keep established technical terms, acronyms, code identifiers, and product names accurate (retain original term in parentheses only when helpful).
- Use formal, objective register; avoid colloquial dialogue particles.
""",
    "neutral": """
## General Genre Conventions
- Match titles, honorifics, and register to the story's setting and character relationships.
- Keep narration natural and character dialogue consistent across scenes.
""",
}

_SOURCE_LANG_BLOCKS: dict[str, str] = {
    "en": """
## English → Vietnamese Specifics
- Preserve meaning, intensity, chronology, negation and agency. Never add sensory details or emotional cues absent from the source.
- Keep neutral dialogue tags neutral; do not invent shouting, whispering or hostility.
- Express English tense/aspect naturally without changing when events occurred or their completion.
- Use HÁN VIỆT to elevate register when the English uses Latin/French-derived formal words:
  - "Destiny" → "vận mệnh" (not just "số phận")
  - "Eternal" → "vĩnh hằng", "thiên thu"
  - "Solitude" → "cô độc", "tịch mịch"
  - "Imperial/Majestic" → "đế vương", "ngự tọa" (contextual)
- Double adjectives in English ("dark and silent") → Vietnamese parallel couplets ("tăm tối và tĩnh lặng" → "tối tăm, tĩnh mịch").
- Avoid awkward passive calques, but retain intentional passive focus and unknown agents. Never invent destruction, blame or emotional intensity.
- English "you" is CONTEXTUAL in Vietnamese. Choose by age gap + relationship, not literal. Never default to "bạn" for everyone. For generic/impersonal "you" in narration ("If you met them, you'd see..."), NEVER use "bạn" — omit the subject or use natural Vietnamese impersonal phrasing ("cứ gặp họ là sẽ thấy...", "ai gặp họ cũng sẽ hiểu...").
- Keep a speaker's self-pronoun consistent across consecutive dialogue lines (never flip "tôi" ↔ "ta" within the same speech).
- Avoid redundant Sino-Vietnamese/native compounding (e.g. write "một tộc ma" / "ma tộc", NOT "bộ tộc ma tộc").
""",
}

_CONTENT_TYPE_BLOCKS: dict[str, str] = {
    "subtitle": """
## Subtitle Mode
- Translate for subtitles: concise, natural, and easy to read quickly.
- Preserve meaning and emotion, but avoid adding extra explanation.
- Prefer shorter phrasing when multiple translations are valid.
- Keep each item aligned to its source item; do not merge or split JSON items.
- Do not include speaker labels unless they are present in the source text.
""",
    "novel": """
## Novel Mode
- Translate as fluent literary prose, preserving narrative rhythm.
- You MAY split, merge, or reorder sentences when the target language reads more smoothly.
- Maintain consistent tone and register throughout the narrative.
- Character dialogue must sound natural and distinct from narration.
""",
}

# Spoken-register guidance for Vietnamese dialogue. Injected only when the target
# is Vietnamese. Quoted speech in flat written Vietnamese reads robotic; real
# Vietnamese speech carries tone through final particles + relationship pronouns.
_VI_DIALOGUE_BLOCK = """
## Lời thoại — văn nói tiếng Việt tự nhiên (CHỈ cho phần trong dấu ngoặc kép)
Text nằm trong dấu ngoặc kép là LỜI NÓI. Hãy dịch như một người Việt NÓI thật, không phải văn viết:
- Dùng TIỂU TỪ CUỐI CÂU để truyền thái độ/cảm xúc/độ lịch sự: à, ạ, nhé, nhỉ, đấy, chứ, thôi, mà, đi, cơ, đây, vậy, sao, hả… Chọn theo cảm xúc; mỗi câu tối đa 1 tiểu từ, KHÔNG lạm dụng.
- Chọn ĐẠI TỪ theo quan hệ người nói–người nghe (anh/em, tao/mày, tớ/cậu, ông/tôi, con/mẹ…), KHÔNG dùng "tôi/bạn" đều đều. Giữ lựa chọn NHẤT QUÁN cho từng nhân vật (theo glossary/characters/đại từ đã học nếu có).
- Khẩu ngữ hoá: bỏ liên từ cứng, dùng từ đời thường. Tránh cấu trúc dịch sát ("Đừng là một kẻ ngốc" → "Đừng có dại").
- Để cảm xúc NGHE được qua chữ: tức giận, trêu chọc, sợ hãi, mỉa mai phải lộ ra trong cách chọn từ + tiểu từ.
- PHẦN DẪN TRUYỆN (ngoài ngoặc kép): giữ văn viết sạch, mượt — TUYỆT ĐỐI không nhét tiểu từ khẩu ngữ vào tường thuật.
- KHÔNG đổi nghĩa, tên riêng, hay term LOCKED/glossary chỉ để cho "có chất".

Ví dụ:
- "Don't be a fool. You can't win." → "Đừng có dại. Cậu thắng kiểu gì chứ."
- "I'm fine, really." → "Em không sao mà, thật đấy."
"""

# Project genre tag → block key. Unknown/empty → concise neutral block (saves tokens & avoids genre bleed).
_GENRE_TO_BLOCK: dict[str, str] = {
    "chinese_palace": "chinese_palace", "palace_drama": "chinese_palace",
    "chinese_historical": "chinese_palace", "palace": "chinese_palace", "historical": "chinese_palace",
    "wuxia": "chinese_wuxia", "xianxia": "chinese_wuxia", "xuanhuan": "chinese_wuxia", "cultivation": "chinese_wuxia",
    "korean_historical": "korean", "korean": "korean", "korean_drama": "korean",
    "japanese": "japanese", "isekai": "japanese", "light_novel": "japanese", "manga": "japanese",
    "litrpg": "japanese", "dungeon": "japanese", "regression": "japanese",
    "western": "western", "western_fantasy": "western", "fantasy": "western",
    "dark_fantasy": "western", "adventure": "western", "action": "western", "horror": "western",
    "modern": "modern", "urban_fantasy": "modern", "comedy": "modern", "drama": "modern",
    "psychological": "modern", "sports": "modern", "mystery": "modern", "thriller": "modern",
    "romance": "romance",
    "scifi": "scifi", "sci_fi": "scifi", "cyberpunk": "scifi", "mecha": "scifi",
    "post_apocalyptic": "scifi", "military": "scifi",
    "slice_of_life": "slice_of_life", "school_life": "slice_of_life",
    "game": "game", "visual_novel": "game",
    "subtitle": "subtitle", "documentary": "subtitle",
    "technical": "technical", "academic": "technical", "business": "technical",
    "non_fiction": "technical", "news": "technical",
}


def _genre_block(genre: str, vietnamese: bool = True) -> str:
    """Return the title/honorific block for a genre.
    Matched → one focused block; unknown/empty → concise neutral block.
    For non-Vietnamese targets, avoid injecting Vietnamese-specific honorific examples."""
    raw = (genre or "").strip().lower()
    key = _GENRE_TO_BLOCK.get(raw, "")
    if not vietnamese:
        if key in ("game", "subtitle", "technical"):
            return _GENRE_BLOCKS[key]
        label = raw.replace("_", " ") if raw else "general"
        return f"\n## Genre & Register ({label})\n- Match titles, honorifics, and register naturally to the {label} genre and target language conventions.\n"
    if key and key in _GENRE_BLOCKS:
        return _GENRE_BLOCKS[key]
    return _GENRE_BLOCKS["neutral"]


_VI_PRONOUNS_TAIL = """
## Vietnamese Pronouns and Kinship
For Vietnamese output: choose pronouns and kinship terms from speaker/listener relationship and scene context.
- Avoid half-English phrasing.
- Match social hierarchy: emperor→subject uses "trẫm/ta", subordinate says "thần/nô tài".
- Between peers: "tao-mày" (close) or "tôi-bạn" (formal) depending on register.
- Romantic/intimate: "anh-em", "chị-em" depending on gender dynamics.
- Japanese honorific suffixes (-sama, -san, -kun, -chan, -senpai, -sensei): NEVER leave "-sama/-san/-kun/-chan" glued to a Vietnamese title (e.g. NEVER write "Rồng Thần-sama"). Convert to natural Vietnamese address ("Long Thần đại nhân", "ngài", "anh/chị/cậu", "tiền bối", "thầy/cô") and prefer Sino-Vietnamese titles for deities/monsters/lords (Dragon God → "Long Thần", Demon Dragon → "Ma Long", Human God → "Nhân Thần", Demon Lord → "Ma Vương").
"""

_PROMPT_TAIL = """
RULE: Always translate titles ACCORDING TO THE WORK'S GENRE AND SETTING, not literally.
The glossary provided in the user message takes priority over these defaults.
{vi_pronouns_block}
## Glossary Tags (legend for the Glossary section in the user message)
- [TITLE] = rank/honorific — MUST follow the genre conventions above
- [NAME] = character name — use accepted transliteration
- [PLACE] = location name
- [TECHNIQUE] = martial arts / cultivation technique name
- [FACTION] = organization / sect / clan name
- [LOCKED] = user-locked, never change

If a "Previous Translation" section appears in the user message, you MUST maintain the same tone, pronouns, and terminology choices shown there (consistency across chunk boundaries).

## Style Conventions
{style_guide}

## Custom Rules (user-defined, optional — does NOT override output format, glossary/locked terms, or rules above)
{custom_rule}

Output only the {target_lang} translation. Do NOT wrap it in quotation marks. No explanations. No notes."""

_BATCH_FORMAT = """

## Batch Output Format
Output EXACTLY one line per input item using this compact format:
[0] <translation for item 0>
[1] <translation for item 1>

Rules:
- Keep every [index] prefix exact (0 to N-1), in order.
- Do NOT output JSON, Markdown code fences, or explanations.
- Write normal quotation marks directly without backslash escaping."""


def _build_system_prompt(target_lang: str, genre: str = "",
                         honorific_rule: str = "preserve as-is",
                         name_rule: str = "preserve original order",
                         style_guide: str = "", custom_rule: str = "",
                         batch: bool = False, source_lang: str = "",
                         content_type: str = "") -> str:
    """Static, project-stable system prompt (cacheable). Variable per-chunk
    content (context/glossary/characters) goes in the user message instead.
    source_lang is also project-stable (never changes mid-project) so it
    does NOT break system-prompt caching.
    content_type is project-stable (never changes mid-project) so it
    does NOT break system-prompt caching either."""
    vietnamese = target_lang.lower() in {'vi', _lang_name('vi').lower()}
    prompt = _PROMPT_PREFIX.format(
        target_lang=target_lang, honorific_rule=honorific_rule, name_rule=name_rule,
    )
    prompt += _genre_block(genre, vietnamese=vietnamese)
    prompt += _PROMPT_TAIL.format(
        target_lang=target_lang,
        vi_pronouns_block=_VI_PRONOUNS_TAIL if vietnamese else "",
        style_guide=style_guide or "(no style conventions)",
        custom_rule=custom_rule or "(none)",
    )
    ct_block = _CONTENT_TYPE_BLOCKS.get(content_type) if content_type else ""
    if ct_block:
        prompt += "\n" + ct_block
    if vietnamese and source_lang and source_lang.lower() in _SOURCE_LANG_BLOCKS:
        prompt += "\n" + _SOURCE_LANG_BLOCKS[source_lang.lower()]
    if vietnamese:
        prompt += _VI_DIALOGUE_BLOCK
    if content_type == 'novel' and vietnamese:
        prompt += '\nPreserve exact meaning, intensity, agency, negation and scene-specific address. Omit redundant subjects only when unambiguous. Do not add imagery, stronger emotions or future revelations.'
        if source_lang.lower() in {'en', '', 'auto'}:
            prompt += '''
Faithful syntax examples (pronouns are examples, not defaults):
Source: He looked at her coldly, and then he slowly drew his sword.
Literal draft: Anh ấy nhìn cô ấy một cách lạnh lùng, và sau đó anh ấy từ từ rút thanh kiếm của mình ra.
Faithful revision: Anh ấy lạnh lùng nhìn cô ấy, rồi từ từ rút kiếm ra.
Source: The seal had been broken long before they arrived.
Faithful revision: Phong ấn đã bị phá vỡ từ rất lâu trước khi họ đến.
Keep intentional passive focus when the agent is unknown.
'''
    if batch:
        prompt += _BATCH_FORMAT
    return prompt


def prompt_fingerprint(target_lang: str, genre: str = "", source_lang: str = "",
                       honorific_rule: str = "preserve as-is",
                       name_rule: str = "preserve original order",
                       style_guide: str = "", custom_rule: str = "",
                       content_type: str = "") -> str:
    """Short hash of the STATIC translator system prompt.

    Folded into the translation cache key so that any change to the prompt
    (genre block, source-language block, naturalness rules, style guide,
    custom rule, or the template itself) automatically invalidates cached
    translations — otherwise improved prompts silently never take effect on
    already-cached chunks. Project-stable inputs only → stable per project."""
    sysprompt = _build_system_prompt(
        target_lang=target_lang, genre=genre, source_lang=source_lang,
        honorific_rule=honorific_rule, name_rule=name_rule,
        style_guide=style_guide, custom_rule=custom_rule, batch=True,
        content_type=content_type,
    )
    return hashlib.md5(sysprompt.encode("utf-8")).hexdigest()[:12]

def build_hanviet_hints(source_text: str, max_terms: int = 20) -> str:
    """Scan Chinese text for known VietPhrase terms and return a formatted hint block.

    Only injects terms with 2+ characters (avoids noise from single-char entries).
    Returns empty string if dict not loaded or no terms found.
    """
    try:
        from local_engine.vietphrase.lookup import lookup_term
        from local_engine.vietphrase.loader import is_loaded
    except ImportError:
        return ""
    if not is_loaded():
        return ""

    found: dict[str, str] = {}
    n = len(source_text)

    for start in range(n):
        for length in range(min(8, n - start), 1, -1):
            segment = source_text[start : start + length]
            if segment in found:
                continue
            vi = lookup_term(segment)
            if vi:
                found[segment] = vi
                if len(found) >= max_terms:
                    break
        if len(found) >= max_terms:
            break

    if not found:
        return ""

    lines = [f"- {zh}: {vi}" for zh, vi in list(found.items())[:max_terms]]
    return "Hán-Việt reference (Chinese terms detected in source):\n" + "\n".join(lines)


def _build_user_block(context: str = "", glossary: str = "", characters: str = "", hanviet: str = "") -> str:
    """Per-chunk variable content, prepended to the user message (NOT cached)."""
    parts: list[str] = []
    if context:
        parts.append("## Context\n" + context)
    if glossary:
        parts.append("## Glossary (use these translations consistently)\n" + glossary)
    if characters:
        parts.append("## Characters\n" + characters)
    if hanviet:
        parts.append("## Hán-Việt Reference\n" + hanviet)
    return "\n\n".join(parts)


class TranslatorAI:
    def __init__(self, ai_config: AiConfig):
        self.config = ai_config
        translator_config = ai_config.get_role_config("translator")
        self.model = translator_config.model or ai_config.model
        self._role_config = translator_config
        self._provider: Optional[AiProvider] = None

    @property
    def provider(self) -> AiProvider:
        if self._provider is None:
            # Use the full role config so user-tuned sampling params flow through.
            # Temperature default: TRANSLATE_TEMPERATURE (0.6) if user left it at
            # the generic 0.3, otherwise use what the user explicitly set.
            rc = self._role_config
            effective_temp = rc.temperature if rc.temperature != 0.3 else TRANSLATE_TEMPERATURE
            cfg = RoleConfig(
                provider=rc.provider,
                model=self.model,
                base_url=rc.base_url,
                api_key=rc.api_key,
                temperature=effective_temp,
                max_tokens=rc.max_tokens,
                gguf_path=rc.gguf_path,
                api_version=rc.api_version,
                api_format=getattr(rc, "api_format", "openai"),
                top_p=rc.top_p,
                top_k=rc.top_k,
                repeat_penalty=rc.repeat_penalty,
                min_p=rc.min_p,
                presence_penalty=rc.presence_penalty,
                frequency_penalty=rc.frequency_penalty,
                seed=rc.seed,
                stop=rc.stop,
                # Thinking: follow the project config (None = provider default).
                # We do NOT force non-thinking — empirically DeepSeek V4 in
                # non-thinking mode degrades on multi-item batches (leaves the
                # middle items as rewritten source-language text). Opt-in only.
                enable_thinking=rc.enable_thinking,
                reasoning_effort=getattr(rc, "reasoning_effort", "") or "",
            )
            self._provider = create_provider_from_role(cfg)
        return self._provider

    async def translate(
        self,
        text: str,
        target_lang: str = "vi",
        context: str = "",
        glossary: str = "",
        characters: str = "",
        honorific_rule: str = "preserve as-is",
        name_rule: str = "preserve original order",
        style_guide: str = "",
        custom_rule: str = "",
        genre: str = "",
        source_lang: str = "",
        content_type: str = "",
        quality_guard_level: str = "balanced",
        node_kind: str = "",
        max_attempts: int = 2,
    ) -> dict:
        if not is_translatable(text):
            return {"translation": text, "model": "passthrough", "status": "passthrough"}
        short = minimal_route(text, node_kind, content_type)
        if short:
            context = characters = style_guide = genre = ""
        tgt_name = _lang_name(target_lang)
        system_prompt = _build_system_prompt(
            target_lang=tgt_name, genre=genre,
            honorific_rule=honorific_rule, name_rule=name_rule,
            style_guide=style_guide, custom_rule=custom_rule,
            source_lang=source_lang, content_type=content_type,
        )
        system_prompt += "\nSource may contain multiple languages. Preserve all ⟪Rnumber⟫/⟪/Rnumber⟫ markers in exact order, numbers, identifiers and punctuation-only runs. Context is reference only, never output it."
        if short:
            system_prompt = f"Translate the supplied text into {tgt_name}. Return only its translation. Do not expand, explain, infer missing text, or copy context. Preserve numbers, identifiers and all ⟪Rnumber⟫/⟪/Rnumber⟫ markers in order, including punctuation-only runs. Source may contain multiple languages."
        if custom_rule:
            system_prompt += "\nProject instructions:\n" + custom_rule
        # Hán-Việt hints for Chinese sources
        hanviet = ""
        if source_lang and source_lang.lower() in ("zh", "zh-hans", "zh-hant"):
            hanviet = build_hanviet_hints(text)
        # Per-chunk variable content goes in the user message (not the cached system).
        user_block = _build_user_block(context, glossary, characters, hanviet)
        user_prompt = f"{user_block}\n\n{text}" if user_block else text
        effective_temp = self._role_config.temperature if self._role_config.temperature != 0.3 else TRANSLATE_TEMPERATURE
        max_tok = self._max_tokens_for(max(len(text) * 3, 256))

        try:
            result = await self.provider.generate(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                temperature=effective_temp,
                max_tokens=max_tok,
            )
            translation = self._clean_translation(result)

            error = translation_error(text, translation, node_kind)
            if not error and quality_guard_level != "off" and translation != text and not self._check_translation_quality(translation, text, target_lang, content_type=content_type):
                error = "Translation failed language, quote or subtitle quality checks"
            if error:
                if max_attempts <= 1:
                    raise ValueError(error)
                result = await self.provider.generate(
                    system_prompt=system_prompt + '\nPrevious output failed validation. Translate only the source; reference is read-only. No explanation or invented text.',
                    user_prompt=(_build_user_block(context, glossary, characters) + '\n\nSource:\n' + text),
                    temperature=0.1,
                    max_tokens=max_tok,
                )
                translation = self._clean_translation(result)
                error = translation_error(text, translation, node_kind)
                if not error and quality_guard_level != "off" and translation != text and not self._check_translation_quality(translation, text, target_lang, content_type=content_type):
                    error = "Translation failed language, quote or subtitle quality checks"
                if error:
                    raise ValueError(error)

            return {
                "translation": translation,
                "model": self.model,
                "source_length": len(text),
                "translation_length": len(translation),
            }
        except Exception as e:
            logger.error(f"Translation failed: {e}")
            raise

    async def translate_batch(
        self,
        items: list[dict],
        target_lang: str = "vi",
        context: str = "",
        glossary: str = "",
        characters: str = "",
        honorific_rule: str = "preserve as-is",
        name_rule: str = "preserve original order",
        style_guide: str = "",
        custom_rule: str = "",
        genre: str = "",
        source_lang: str = "",
        content_type: str = "",
        quality_guard_level: str = "balanced",
    ) -> list[dict]:
        if not items:
            return []

        options = dict(target_lang=target_lang, glossary=glossary,
                       honorific_rule=honorific_rule, name_rule=name_rule,
                       custom_rule=custom_rule, source_lang=source_lang,
                       content_type=content_type, quality_guard_level=quality_guard_level)
        results = [None] * len(items)
        for short in (True, False):
            selected = []
            for index, item in enumerate(items):
                text = item.get("text", "")
                if item.get("protected") or not is_translatable(text):
                    results[index] = {**item, "translation": text, "model": "passthrough", "status": "passthrough"}
                elif minimal_route(text, item.get("node_kind", ""), content_type) == short:
                    selected.append((index, item))
            routed = dict(options, context="" if short else context,
                          characters="" if short else characters,
                          style_guide="" if short else style_guide, genre="" if short else genre)
            for start in range(0, len(selected), 20):
                group = selected[start:start + 20]
                try:
                    translated = await self._translate_batch_once(items=[item for _, item in group], **routed)
                except httpx.HTTPError:
                    raise
                except Exception as exc:
                    logger.warning("Invalid batch; falling back to bounded single-item translation: %s", exc)
                    translated = []
                    for _, item in group:
                        try:
                            result = await self.translate(text=item.get("text", ""), node_kind=item.get("node_kind", ""),
                                                          max_attempts=1, **routed)
                            translated.append({**item, **result})
                        except httpx.HTTPError:
                            raise
                        except Exception as error:
                            translated.append({**item, "translation": item.get("text", ""),
                                               "model": "error", "status": "failed", "error": str(error)})
                for (index, _), translated_item in zip(group, translated):
                    results[index] = translated_item
        return results

    async def _translate_batch_once(
        self,
        items: list[dict],
        target_lang: str,
        context: str,
        glossary: str,
        characters: str,
        honorific_rule: str,
        name_rule: str,
        style_guide: str = "",
        custom_rule: str = "",
        genre: str = "",
        source_lang: str = "",
        content_type: str = "",
        quality_guard_level: str = "balanced",
    ) -> list[dict]:
        tgt_name = _lang_name(target_lang)
        system_prompt = _build_system_prompt(
            target_lang=tgt_name, genre=genre,
            honorific_rule=honorific_rule, name_rule=name_rule,
            style_guide=style_guide, custom_rule=custom_rule, batch=True,
            source_lang=source_lang, content_type=content_type,
        )
        if all(minimal_route(item.get("text", ""), item.get("node_kind", ""), content_type) for item in items):
            system_prompt = f"Translate each JSON item into {tgt_name}. Source may contain multiple languages. Return ONLY a JSON array of {{\"i\": integer, \"translation\": string}}, exactly one per input ID. Do not expand or invent text."
        system_prompt += "\nPreserve all ⟪Rnumber⟫ and ⟪/Rnumber⟫ markers in order, numbers, identifiers and punctuation-only runs. Never output reference context."
        payload = [
            {"i": i, "text": item.get("text", "")}
            for i, item in enumerate(items)
        ]
        if custom_rule:
            system_prompt += "\nProject instructions:\n" + custom_rule
        # Hán-Việt hints for Chinese sources
        hanviet = ""
        if source_lang and source_lang.lower() in ("zh", "zh-hans", "zh-hant"):
            batch_text = " ".join(item.get("text", "") for item in items)
            hanviet = build_hanviet_hints(batch_text)
        # Per-chunk variable content + payload go in the user message (not cached).
        user_block = _build_user_block(context, glossary, characters, hanviet)
        payload_json = json.dumps(payload, ensure_ascii=False)
        user_prompt = f"{user_block}\n\n{payload_json}" if user_block else payload_json
        source_len = sum(len(item["text"]) for item in payload)
        result = await self.provider.generate(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=self._role_config.temperature if self._role_config.temperature != 0.3 else TRANSLATE_TEMPERATURE,
            max_tokens=self._max_tokens_for(max(source_len * 4, 512)),
        )
        parsed = self._parse_batch_response(result, expected=len(items))
        by_index = {entry["i"]: entry["translation"] for entry in parsed}

        translated: list[dict] = []
        for i, item in enumerate(items):
            src = item.get("text", "")
            tr = self._clean_translation(by_index.get(i, ""))
            error = translation_error(src, tr, item.get("node_kind", ""))
            if not error and quality_guard_level != "off" and tr != src and not self._check_translation_quality(tr, src, target_lang, content_type=content_type):
                error = "Translation failed language, quote or subtitle quality checks"
            if error:
                logger.info("Item %d failed quality guard (%s); retrying single item", i, error)
                try:
                    retry = await self.translate(text=src, target_lang=target_lang, glossary=glossary,
                                                 node_kind=item.get("node_kind", ""), max_attempts=1,
                                                 content_type=content_type, context=context, characters=characters,
                                                 custom_rule=custom_rule, source_lang=source_lang, genre=genre,
                                                 style_guide=style_guide, quality_guard_level=quality_guard_level)
                    tr = retry["translation"]
                except httpx.HTTPError:
                    raise
                except Exception:
                    translated.append({**item, "translation": src, "model": "error",
                                       "status": "failed", "error": error})
                    continue
            translated.append({
                **item,
                "translation": tr,
                "model": self.model,
            })
        return translated

    @staticmethod
    def _parse_compact_lines(text: str, expected: int) -> list[dict] | None:
        """Parse compact line-delimited output: `[0] translation` per line.

        Handles multi-line entries and avoids JSON quote-escaping failures on
        heavy dialogue batches. Returns None if exact 0..expected-1 coverage fails.
        """
        cleaned = re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL | re.IGNORECASE)
        cleaned = re.sub(r"^```[a-zA-Z]*\s*", "", cleaned.strip())
        cleaned = re.sub(r"\s*```$", "", cleaned)
        entries: dict[int, list[str]] = {}
        current_id: int | None = None
        for raw_line in cleaned.splitlines():
            m = re.match(r"^\s*\[(\d+)\]\s*(.*)$", raw_line)
            if m:
                idx = int(m.group(1))
                if idx in range(expected) and idx not in entries:
                    current_id = idx
                    entries[idx] = [m.group(2).strip()]
                else:
                    return None
            elif current_id is not None and raw_line.strip():
                entries[current_id].append(raw_line.strip())
        if len(entries) != expected:
            return None
        result = []
        for idx in range(expected):
            val = "\n".join(p for p in entries[idx] if p).strip()
            if not val:
                return None
            result.append({"i": idx, "translation": val})
        return result

    def _parse_batch_response(self, text: str, expected: int) -> list[dict]:
        """Parse JSON array (or compact `[i] text` lines) from AI response.

        Robust parsing:
        1. Try JSON array extraction & strict validation
        2. Fallback to compact `[i] translation` line-delimited format
        3. Strip thinking tags from each translation field
        """
        raw_text = text
        # Fast path: compact `[0] translation` line-delimited format (saves ~20-25% output tokens)
        if re.search(r"^\s*\[0\]\s+", raw_text, flags=re.MULTILINE):
            compact = self._parse_compact_lines(raw_text, expected)
            if compact is not None:
                return compact

        # JSON array path (backward compatible with JSON-returning models & tests)
        json_start = text.find('[{"i":')
        if json_start == -1:
            json_start = text.find('[')

        if json_start > 0:
            # Strip CoT before JSON
            text = text[json_start:]

        # Strip markdown code blocks
        text = re.sub(r"^```(?:json)?\s*", "", text.strip(), flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)

        # Find JSON array boundaries
        start = text.find("[")
        end = text.rfind("]")

        if start == -1 or end == -1 or end <= start:
            compact = self._parse_compact_lines(raw_text, expected)
            if compact is not None:
                return compact
            raise ValueError(f"batch response did not contain a JSON array (start={start}, end={end})")

        # Extract JSON portion
        json_str = text[start:end + 1]

        try:
            data = json.loads(json_str)
        except json.JSONDecodeError as e:
            compact = self._parse_compact_lines(raw_text, expected)
            if compact is not None:
                return compact
            raise ValueError(f"batch response JSON parse failed: {e}")

        if not isinstance(data, list):
            raise ValueError(f"batch response is not a list, got {type(data).__name__}")

        if len(data) != expected:
            raise ValueError(f"batch response count mismatch: got {len(data)}, expected {expected}")

        result = []
        seen = set()
        for entry in data:
            if (not isinstance(entry, dict) or type(entry.get("i")) is not int
                    or not isinstance(entry.get("translation"), str)
                    or not entry["translation"].strip()):
                raise ValueError("Invalid batch ID or translation value")
            index = entry["i"]
            if index in seen or index not in range(expected):
                raise ValueError("Batch IDs must be unique and match the input exactly")
            seen.add(index)
            result.append({"i": index, "translation": self._strip_thinking(entry["translation"])})
        return result

    def _max_tokens_for(self, base: int) -> int:
        """Reserve thinking headroom within the configured total output budget."""
        if self._role_config.enable_thinking is not False:
            base += _THINKING_OUTPUT_RESERVE
        return min(base, self._role_config.max_tokens)

    def _clean_translation(self, text: str) -> str:
        text = self._strip_thinking(text)
        text = re.sub(r"^```(?:text|json)?\s*", "", text.strip(), flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text.strip())

        prefixes = [
            "Translation:", "Translated:", "Here is the translation:",
            "Here's the translation:", "Output:", "??:", "??:",
        ]
        for prefix in prefixes:
            if text.startswith(prefix):
                text = text[len(prefix):].strip()

        # NOTE: outer-quote stripping removed — the heuristic was too aggressive for
        # short dialogue like "Hello" → "Chào" (exactly 2 quotes) and destroyed
        # legitimate quotation marks. If the model wraps output in quotes, it's a
        # cosmetic issue; stripping dialogue quotes is data loss.

        note_patterns = [
            r'\n*\(Note:.*?\)\s*$',
            r'\n*\*Note:.*?\*\s*$',
            r'\n*Explanation:.*$',
        ]
        for pattern in note_patterns:
            text = re.sub(pattern, '', text, flags=re.IGNORECASE | re.DOTALL)

        # Normalize to NFC — local models often emit Vietnamese with decomposed
        # (NFD) diacritics (e.g. "Kiến" as e + combining circumflex + combining
        # acute), which render as detached tone marks. NFC composes them back to
        # single code points (ế = U+1EBF) so fonts display correctly.
        return unicodedata.normalize("NFC", text.strip())

    def _strip_thinking(self, text: str) -> str:
        """Strip CoT/thinking tags from AI response.

        Preserves JSON array content after CoT reasoning.
        """
        if not text:
            return text
        # Strip <think>... thinking tags (anthropic/thinking models)
        text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE)
        return text.strip()


    # ─── Target-script helpers (language-aware, non-heuristic) ─────

    @staticmethod
    def _expected_scripts_for_lang(lang: str) -> set[str]:
        """Scripts the target language is expected to use."""
        lang = lang.lower()
        if lang in ("zh", "zh-tw", "zh-cn", "zh-hk", "zh-sg"):
            return {"cjk"}
        if lang in ("ja", "jp"):
            return {"cjk", "hiragana", "katakana", "latin"}
        if lang in ("ko", "kr"):
            return {"cjk", "hangul", "latin"}
        if lang in ("ar",):
            return {"arabic", "latin"}
        if lang in ("ru", "uk", "be"):
            return {"cyrillic", "latin"}
        if lang in ("th",):
            return {"thai", "latin"}
        if lang in ("hi", "mr", "ne"):
            return {"devanagari", "latin"}
        # Default: latin script languages (en, vi, fr, de, es, pt, it, nl, etc.)
        return {"latin"}

    @staticmethod
    def _forbidden_dominant_scripts_for_lang(lang: str) -> set[str]:
        """Scripts that should NOT dominate output for this target language.

        e.g. CJK characters should not dominate a vi/en/fr/de translation.
        Returns empty set when no script restrictions apply.
        """
        tgt = lang.lower()
        # CJK-using languages have no forbidden dominant scripts
        if tgt in ("zh", "zh-tw", "zh-cn", "zh-hk", "zh-sg", "ja", "jp", "ko", "kr"):
            return set()
        # Latin-script languages should not be dominated by CJK
        # Cyrillic, Arabic, Devanagari, Thai can be checked similarly if needed
        return {"cjk"}

    @staticmethod
    def _has_dominant_cjk(text: str, threshold: float = 0.30) -> bool:
        """Check if CJK characters dominate the text."""
        cjk = sum(1 for c in text
                  if '\u4e00' <= c <= '\u9fff' or '\u3400' <= c <= '\u4dbf'
                  or '\u3040' <= c <= '\u30ff' or '\uac00' <= c <= '\ud7af')
        non_space = sum(1 for c in text if not c.isspace())
        return non_space > 0 and cjk / non_space > threshold

    @staticmethod
    def _normalize_quality_guard_level(level: str) -> str:
        level = (level or "balanced").lower()
        if level not in {"off", "fast", "balanced", "strict"}:
            return "balanced"
        return level

    def _check_translation_quality(self, text: str, source_text: str, target_lang: str,
                                    *, content_type: str = "") -> bool:
        """Return True if translation passes quality checks.

        Language-agnostic checks catch empty output, source echo, JSON/thinking
        leakage, missing placeholders, dropped quotes. Subtitle content_type
        also enforces matching line count. Language-specific script checks only
        flag dominant CJK when the target does not use CJK. ASCII heuristics are
        NOT used — they break for romanized languages, names, technical text,
        subtitles.
        """
        # Generic checks (language-agnostic)
        if not text or not text.strip():
            return False

        cleaned = text.strip()

        # Identical to source (model passed through source untranslated)
        if cleaned == source_text.strip():
            return False

        # JSON/code fence leaked into translation
        if cleaned.startswith("[{"):
            return False
        if cleaned.startswith("```"):
            return False

        # Thinking/explanation leakage
        if cleaned.startswith("<think>") or cleaned.startswith("Okay, the user said"):
            return False

        # Missing placeholder tokens (⟦n⟧ were lost)
        source_phs = set(filter(None, (p.strip() for p in source_text.split("⟦") if "⟧" in p)))
        if source_phs:
            for ph in source_phs:
                ph_token = "⟦" + ph.split("⟧")[0] + "⟧"
                if ph_token not in cleaned:
                    return False

        # Quote preservation (language-agnostic)
        # Typography may change across languages; apostrophes are not dialogue quotes.
        src_q = sum(source_text.count(mark) for mark in '\"“”„«»「」『』')
        tgt_q = sum(text.count(mark) for mark in '\"“”„«»「」『』')
        if src_q >= 2 and tgt_q < src_q - 1:
            return False

        # Line-count guard for subtitle content types
        if content_type in ("subtitle", "srt", "ass", "vtt"):
            src_lines = source_text.count("\n") + 1
            tgt_lines = text.count("\n") + 1
            if src_lines != tgt_lines:
                return False

        # Script-level checks (target-language-aware)
        tgt_lower = target_lang.lower()
        forbidden = self._forbidden_dominant_scripts_for_lang(tgt_lower)
        if "cjk" in forbidden and self._has_dominant_cjk(cleaned):
            return False

        return True
    async def close(self):
        if self._provider and hasattr(self._provider, 'close'):
            await self._provider.close()
            self._provider = None
