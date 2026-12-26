# Dictionary data provenance

## hanviet_charmap.json — Chinese char → Hán-Việt reading (per-char)

- **Source:** `inputs/phienam.txt` from https://github.com/ryanphung/chinese-hanviet-cognates
  (format `字=âm`, 11,411 single-character entries), itself derived from the
  **Thiều Chửu** Hán-Việt dictionary.
- **Conversion:** each line `字=âm` → JSON `{ "字": "âm" }`, reading lower-cased.
- **License:** Thiều Chửu (Nguyễn Hữu Kha, d. 1954) — readings are very likely
  public domain; Hán-Việt readings are linguistic facts, not creative work.
  Retained here for attribution.

### Known limitations (~94% on common names)
- **Polyphones**: a character with multiple readings gets ONE default, which is
  sometimes not the name-reading. e.g. 乐 → "nhạc" (default) but 永乐 is
  conventionally "Vĩnh Lạc"; 棣 → "lệ" but 朱棣 is "Chu Đệ".
- **i/y orthography**: phienam uses "i" (lí, mĩ, kì) where Vietnamese name
  convention often uses "y" (Lý, Mỹ, Kỳ).
- Polyphone surnames are corrected by the inline `_OVERRIDE` table in
  `backend/memory/hanviet.py` (曾 Tăng, 沈 Thẩm, …).

Treat output as a **consistency anchor / suggestion**, not ground truth. The
user can override any reading per-project via World-Building.
