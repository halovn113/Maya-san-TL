# Plan: English-to-Vietnamese Quality Improvement

> **Goal:** Fix robotic/literal English-to-Vietnamese translations for subtitles and light novels by enriching prompts, genre blocks, and adding Hán-Việt/literary register support.
> **Approach:** Copy-paste each task into your AI coding assistant (DeepSeek Code). Each task is self-contained.
> **Estimated effort:** 6 tasks, ~2-3 hours if done sequentially.

---

## Task 1: Add English-Specific Translation Block to Translator Prompt

**File:** `backend/translator/translator_ai.py`

**Current state:** `_PROMPT_PREFIX` (line 68) is generic. It has one word-order example for Chinese→Vietnamese (line 89) but nothing for English source. `_build_system_prompt()` (line 207) only takes `target_lang`, `genre`, `style`, `custom_rule` — no `source_lang`.

**What to change:**
1. Add `_SOURCE_LANG_BLOCKS` dict after `_GENRE_BLOCKS` (around line 146).
2. Modify `_build_system_prompt()` signature to accept `source_lang: str = ""`.
3. Inject the English block when `source_lang == "en"`.

**Exact code to add after line 146:**

```python
_SOURCE_LANG_BLOCKS: dict[str, str] = {
    "en": """
## English → Vietnamese Specifics
- English is CONCISE and ANALYTICAL; Vietnamese is EVOCATIVE and RHYTHMIC. Compensate by adding imagery, scent, sound, and texture that the English implies but leaves unstated.
- Convert English flat dialogue tags ("he said", "she asked") into Vietnamese expressive tags ("hắn cất giọng", "nàng buột miệng", "gã gằn từng chữ") — vary them by emotion.
- English past tense narrative → Vietnamese can shift to historical present ("đã thấy" → "thấy") for immediacy, especially in action or inner monologue.
- Use HÁN VIỆT to elevate register when the English uses Latin/French-derived formal words:
  - "Destiny" → "vận mệnh" (not just "số phận")
  - "Eternal" → "vĩnh hằng", "thiên thu"
  - "Solitude" → "cô độc", "tịch mịch"
  - "Imperial/Majestic" → "đế vương", "ngự tọa" (contextual)
- Double adjectives in English ("dark and silent") → Vietnamese parallel couplets ("tăm tối và tĩnh lặng" → "tối tăm, tĩnh mịch").
- Avoid "bị/được" passive calques from English passive voice. English "was destroyed by" → Vietnamese "tan thành tro bụi dưới tay" (active, dramatic).
- English "you" is CONTEXTUAL in Vietnamese. Choose by age gap + relationship, not literal. Never default to "bạn" for everyone.
""",
}
```

**Modify `_build_system_prompt` (line 207):**

Change signature from:
```python
def _build_system_prompt(target_lang: str, genre: str = "",
                         style: str = "", custom_rule: str = "",
                         batch: bool = False) -> str:
```

To:
```python
def _build_system_prompt(target_lang: str, genre: str = "",
                         style: str = "", custom_rule: str = "",
                         batch: bool = False, source_lang: str = "") -> str:
```

After line 225 (`return prompt`), insert before `return prompt`:
```python
    if source_lang and source_lang.lower() in _SOURCE_LANG_BLOCKS:
        prompt += "\n" + _SOURCE_LANG_BLOCKS[source_lang.lower()]
```

**Find callers of `_build_system_prompt`:**
Search in `translator_ai.py` for `_build_system_prompt(` and add `source_lang=source_lang` parameter. There should be 2-3 call sites inside `TranslatorAI` class methods.

**Acceptance:**
- [ ] `_build_system_prompt` accepts `source_lang` parameter
- [ ] When `source_lang="en"`, the English-specific block appears in the system prompt
- [ ] No regression for other source languages (they get no extra block)

---

## Task 2: Expand Genre Blocks for Western/Modern/Romance

**File:** `backend/translator/translator_ai.py`

**Current state:** Lines 103-146. `western` block has only 7 lines. Missing `modern`, `scifi`, `romance`, `slice_of_life`.

**What to change:**
Replace the `western` block and add new genre blocks. Also update `_GENRE_TO_BLOCK` mapping.

**Replace `western` block (line 137-145):**

```python
    "western": """
## Titles, Honorifics, and Register — Western / Fantasy
- Sir + name → "Ngài + name" (Sir Lancelot → "Ngài Lancelot"); address a knight as "thưa ngài".
- Lord/Lady → "lãnh chúa" / "phu nhân" / "tiểu thư" by context; "My Lord" → "thưa ngài / lãnh chúa".
- King/Queen/Prince/Princess → "Quốc vương / Vương hậu / Vương tử / Công chúa"; royalty says "ta", a subject says "thần / hạ thần". Knight → "kỵ sĩ"; Mage/Wizard → "pháp sư"; Guild → "Hội".
- REGISTER: companions and peers use "tôi/cậu/anh/em" chosen by age & gender — never flat "bạn" for everyone. Match the relationship, the way a Vietnamese novelist would.
- English understatement ("rather cold") → Vietnamese intensify: "lạnh buốt xương", "lạnh đến thấu tim".
- Medieval/formal English vocabulary → prefer Hán Việt equivalents: "destiny" → "vận mệnh", "eternal" → "vĩnh hằng", "solitude" → "tịch mịch", "imperial" → "đế vương".
""",
```

**Add after `western` block (before closing `}` of `_GENRE_BLOCKS`):**

```python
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
- Terms of endearment: "darling" → "ngườі yêu / em / anh" by context; "my love" → "tình yêu của anh / em".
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
```

**Update `_GENRE_TO_BLOCK` (around line 149):**

Add mappings:
```python
    "modern": "modern",
    "romance": "romance",
    "scifi": "scifi",
    "sci_fi": "scifi",
    "slice_of_life": "slice_of_life",
```

**Acceptance:**
- [ ] `western` block expanded with register and Hán Việt notes
- [ ] New blocks: `modern`, `romance`, `scifi`, `slice_of_life`
- [ ] `_GENRE_TO_BLOCK` includes all new genres
- [ ] Unknown genre still falls back to all blocks

---

## Task 3: Enrich English Language Config + Inject into Context

**Files:** `backend/languages/en.json`, `backend/translator/context_builder.py`

**Current state:** `en.json` only has 5 fields. `context_builder.py` `_assemble_context()` only injects `honorifics` and `names` rules.

**Step 3A: Modify `backend/languages/en.json`:**

Replace entire content with:
```json
{
  "code": "en",
  "name": "English",
  "native_name": "English",
  "direction": "ltr",
  "honorific_rule": "remove",
  "name_rule": "given_first",
  "register_notes": "English lacks honorifics but has strong register via vocabulary (Latinate vs Germanic). Map Latinate formality to Hán Việt; Germanic directness to native Vietnamese.",
  "translation_strategy": "compensate_explicitness_with_imagery",
  "typical_challenges": [
    "Flat dialogue tags",
    "Understated emotion",
    "Concise description",
    "Generic 'you'",
    "Passive voice calques"
  ],
  "preferred_devices": [
    "parallel_couplets",
    "active_voice",
    "sensorial_expansion",
    "historical_present"
  ]
}
```

**Step 3B: Modify `backend/translator/context_builder.py`:**

In `_assemble_context()` (around line 192), after the existing rules section (line 211), add:

```python
        # Source language characteristics (for en→vi quality)
        from orchestration.language_manager import get_language
        source_lang = kwargs.get("source_lang", "")
        if source_lang == "en":
            lang_config = get_language("en")
            if lang_config:
                notes = lang_config.get("register_notes", "")
                challenges = lang_config.get("typical_challenges", [])
                devices = lang_config.get("preferred_devices", [])
                if notes or challenges or devices:
                    parts.append("## Source Language Characteristics")
                    if notes:
                        parts.append(f"Register: {notes}")
                    if challenges:
                        parts.append("Watch for: " + ", ".join(challenges))
                    if devices:
                        parts.append("Use: " + ", ".join(devices))
```

**Note:** You may need to adjust `build()` method signature to pass `source_lang` through to `_assemble_context()`. Search for `def build(` and add `source_lang: str = ""` parameter, then pass it via `kwargs` or directly.

**Acceptance:**
- [ ] `en.json` has new fields: `register_notes`, `translation_strategy`, `typical_challenges`, `preferred_devices`
- [ ] `ContextBuilder.build()` accepts `source_lang`
- [ ] When translating from English, context includes "Source Language Characteristics" section
- [ ] No error if `get_language` returns None

---

## Task 4: Vietnamese-Specific Humanizer Rules

**File:** `backend/humanizer/humanizer.py`

**Current state:** Humanizer prompt (around line 60) is generic. No Vietnamese-specific polish rules.

**What to change:**
In `__init__()`, the `self._system_prompt` is built. Modify it to append Vietnamese rules when `target_lang == "vi"`.

**Find this line (around line 60):**
```python
        self._system_prompt = (
            "You are a professional literary editor. ..."
        )
```

**Change to:**
```python
        vi_rules = ""
        if target_lang.lower() == "vi":
            vi_rules = """
## Vietnamese Polish Rules
- If the translation uses "bạn" more than once per 200 words, replace with context-appropriate pronouns (anh/chị/cậu/ông/bà/em).
- Replace "được/bị" passive with active Vietnamese constructions where the emotion calls for it ("bị phá hủy" → "tan thành tro bụi").
- Merge short choppy sentences into flowing Vietnamese prose using commas and conjunctions.
- Elevate formal English vocabulary to Hán Việt equivalents where the register is literary ("eternal" → "vĩnh hằng", "solitude" → "tịch mịch").
- Ensure rhythm: avoid consecutive sentences starting with the same word.
- Flat dialogue tags ("anh ta nói") → expressive tags ("hắn cất giọng", "nàng buột miệng", "gã gằn từng chữ").
"""
        self._system_prompt = (
            "You are a professional literary editor..."
            + vi_rules
        )
```

**Acceptance:**
- [ ] When `target_lang="vi"`, humanizer system prompt includes Vietnamese Polish Rules
- [ ] When `target_lang != "vi"`, no extra rules added
- [ ] Humanizer still respects locked terms and 1:1 line mapping

---

## Task 5: Extend StyleManager with Hán Việt + Literary Register

**Files:** `backend/memory/style.py`, `backend/knowledge/knowledge_compiler.py`

**Current state:** Style schema (lines 9-28) supports `pronoun_rules`, `forbidden_terms`, `naming_rules`. No `han_viet_usage`, `literary_register`, `dialogue_richness`.

**Step 5A: Update StyleManager schema in `backend/memory/style.py`:**

Modify the docstring at top (lines 9-28) to show new fields:
```python
{
  "genre": "isekai",
  "subgenre": "fantasy_adventure",
  "tone": "adventure",
  "narrative_voice": "third_person_limited",
  "target_language": "vi",
  "source_language": "en",
  "honorific_system": "korean_fantasy",
  "literary_register": "elevated",
  "han_viet_usage": "moderate",
  "dialogue_richness": "high",
  "pronoun_rules": { ... },
  "forbidden_terms": ["bạn", "tôi"],
  "naming_rules": { ... },
  "version": 1
}
```

**Find `get_for_prompt()` or similar method** that formats style for prompt injection. Add the new fields.

Search for methods that return style as string for prompt. Look for methods like `_get_for_prompt`, `to_prompt`, `format_for_prompt`. Add lines:
```python
        if style.get("literary_register"):
            lines.append(f"Literary register: {style['literary_register']}")
        if style.get("han_viet_usage"):
            lines.append(f"Hán Việt usage: {style['han_viet_usage']}")
        if style.get("dialogue_richness"):
            lines.append(f"Dialogue richness: {style['dialogue_richness']}")
```

**Step 5B: Update `backend/knowledge/knowledge_compiler.py`:**

Find where style is compiled into context. Ensure the new fields from StyleManager are included in the final prompt context. Look for `style` or `StyleManager` usage and pass through the new fields.

**Acceptance:**
- [ ] Style JSON schema supports `literary_register`, `han_viet_usage`, `dialogue_richness`, `source_language`
- [ ] Style prompt output includes these fields when set
- [ ] KnowledgeCompiler includes style fields in context

---

## Task 6: Offline Hán Việt Lookup Table + Integration

**Files:** New `backend/knowledge/han_viet.py`, modify `backend/translator/context_builder.py`

**Step 6A: Create `backend/knowledge/han_viet.py`:**

```python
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
    "dominion": ["bản thổ", "lãnh thổ", "ương vực"],
    "realm": ["cõi", "thế giới", "ương vực"],
    "specter": ["bóng ma", "quỷ ảnh", "u linh"],
    "phantom": ["quỷ ảnh", "bóng ma", "hồn ma"],
    # Emotional
    "devotion": ["tận tâm", "trung thành", "chung tình"],
    "betrayal": ["phản bội", "bội ước", "bội nghĩa"],
    "revenge": ["báo thù", "trả mốn", "hận thù"],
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
        if f" {word} " in f" {text_lower} " or text_lower.startswith(word + " ") or text_lower.endswith(" " + word):
            found[word] = suggestions
    return found
```

**Step 6B: Modify `backend/translator/context_builder.py`:**

In `build()` method, after assembling glossary/characters, add:

```python
        # Hán Việt suggestions for English source
        han_viet_context = ""
        if source_lang == "en" and style.get("han_viet_usage", "none") != "none":
            from knowledge.han_viet import scan_for_han_viet
            hv_found = scan_for_han_viet(chunk_text)
            if hv_found:
                lines = ["## Hán Việt Suggestions (elevate register where fitting)"]
                for word, suggestions in hv_found.items():
                    lines.append(f'- "{word}" → {"/".join(suggestions)}')
                han_viet_context = "\n".join(lines)
```

Then include `han_viet_context` in the final assembled context.

**Acceptance:**
- [ ] `backend/knowledge/han_viet.py` created with lookup table
- [ ] `scan_for_han_viet()` finds English words in chunk text
- [ ] When `source_lang="en"` and `han_viet_usage != "none"`, context includes Hán Việt suggestions
- [ ] No performance issue (table is small, scan is simple)

---

## Integration: Wire source_lang through the pipeline

**Files:** `backend/translation/translation_loop.py`, `backend/api/translation.py`

**Problem:** `source_lang` needs to flow from project config → translation loop → TranslatorAI → ContextBuilder.

**What to trace:**
1. `ProjectManager` loads project → `config.json` has `source_language` and `target_language`
2. `TranslationLoop.translate_chunks()` creates `TranslatorAI` and `ContextBuilder`
3. Pass `source_lang` from project config into both

**Search in `translation_loop.py` for:**
- Where `TranslatorAI` is instantiated
- Where `ContextBuilder` is used
- Where project config is read

**Add parameter passing:**
```python
source_lang = project_config.get("source_language", "")
target_lang = project_config.get("target_language", "vi")
# Pass to TranslatorAI methods that build prompts
# Pass to ContextBuilder.build(source_lang=source_lang, ...)
```

**Acceptance:**
- [ ] `source_lang` flows from project config through to prompt building
- [ ] If `source_lang` missing, defaults to empty string (no regression)

---

## Testing Checklist (Manual)

1. Create a test project with `source_language: "en"`, `target_language: "vi"`, `genre: "western"`.
2. Import a short English text sample (light novel chapter or subtitle file).
3. Run translation.
4. Check `backend/logs/` or add temporary `print()` in `_build_system_prompt()` to verify the English block appears.
5. Verify genre block: only `western` block should appear, not all genres.
6. Verify context: check that "Source Language Characteristics" section appears in context.
7. After translation, run Humanizer (if enabled) and check that Vietnamese polish rules are applied.
8. For Hán Việt: add `"han_viet_usage": "moderate"` to project style, use text with "destiny" / "eternal" / "solitude" and verify suggestions appear in prompt context.

---

## Rollback Strategy

If any task breaks translation:
- Task 1: Remove `_SOURCE_LANG_BLOCKS` and `source_lang` parameter → reverts to old behavior
- Task 2: Restore old `_GENRE_BLOCKS` from git
- Task 3: Restore old `en.json` (5 fields)
- Task 4: Remove `vi_rules` append in Humanizer
- Task 5: New fields are optional — old code ignores unknown JSON fields
- Task 6: Remove Hán Việt import in `context_builder.py`

---

## Notes for DeepSeek Code Usage

- **Context window:** Each task above is self-contained. Feed only the relevant file + the task description.
- **For Task 1 & 2:** Feed `backend/translator/translator_ai.py` lines 60-230.
- **For Task 3:** Feed both `backend/languages/en.json` and `backend/translator/context_builder.py` lines 38-110.
- **For Task 4:** Feed `backend/humanizer/humanizer.py` lines 24-65.
- **For Task 5:** Feed `backend/memory/style.py` lines 1-50 and search for prompt-formatting methods.
- **For Task 6:** Feed `backend/translator/context_builder.py` lines 45-110.
- **Verification:** After each task, run `python -c "import backend.translator.translator_ai"` to check for syntax errors.

---

*Plan version: 1.0*
*Created: 2026-06-18*
*Target: Improve English→Vietnamese translation quality*
