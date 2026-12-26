# [3A-TODO] Hán-Việt tất định — chữ Hán → âm Hán-Việt (cheap-AI)

> **Thuộc [11-PLAN] Phase 3A** (user từng HOÃN). Khi dịch **Trung/Nhật (chữ Hán) → Việt**, tên người/địa danh phải ra **âm Hán-Việt nhất quán** (永乐 → "Vĩnh Lạc", KHÔNG để LLM đoán "Yongle"/"Vĩnh Nhạc" lung tung). Xây một **module tra cứu tất định** (per-char, không gọi AI) để chốt tên → glossary (locked) trước khi dịch.
>
> **Owner:** cheap-AI viết **MODULE** (Part A — self-contained, an toàn). **Claude** lo **DATA** (Part C) + **review & tự làm INTEGRATION** (Part B — đụng bootstrap đang chạy, RỦI RO, KHÔNG giao cheap-AI).
> **Giá trị:** consistency tên ~tuyệt đối cho CJK→VI; giảm delta sửa tên; bổ trợ glossary-locking sẵn có.

---

## ⚠️ PHẠM VI CHO CHEAP-AI: CHỈ PART A
**Chỉ tạo 1 file mới `backend/memory/hanviet.py`.** KHÔNG đụng `bootstrap.py`, `knowledge_compiler.py`, `translator_ai.py`, hay bất kỳ file nào khác. Part B (tích hợp) và Part C (data) do Claude làm sau khi review module.

---

## Part A — Module `backend/memory/hanviet.py` (cheap-AI làm)

### Yêu cầu
Module tra **per-char** (mỗi chữ Hán → 1 âm Hán-Việt), ghép lại thành tên. KHÔNG cần phân từ (jieba). Thứ tự ưu tiên khi tra 1 chữ:
1. **Override họ đa âm** (bảng inline, chính xác — xem dưới).
2. **Bảng char-map chính** nạp từ file data (nếu có).
3. Không tra được → giữ nguyên chữ gốc (KHÔNG bịa).

### Code khung (viết đúng theo đây)

```python
"""
Hán-Việt deterministic lookup — chữ Hán → âm Hán-Việt (per-char, no AI).

Dùng để chốt tên người/địa danh CJK→VI nhất quán trước khi gọi LLM.
Per-char: mỗi chữ → 1 âm; ghép lại có dấu cách rồi Title-case từng tiếng.

Nguồn char-map chính (Thiều Chửu/phienam) nạp từ file data nếu có; thiếu file
thì module vẫn chạy (chỉ còn override họ + bất kỳ chữ nào có trong file). KHÔNG
crash, KHÔNG bịa âm.
"""

import json
import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger("novelflow.memory.hanviet")

# Đường dẫn data char-map (Claude sẽ thả file vào đây ở Part C). Định dạng:
# JSON object { "永": "Vĩnh", "乐": "Lạc", ... } — key 1 chữ Hán, value âm HV thường.
_CHARMAP_PATH = Path(__file__).resolve().parent.parent / "data" / "dictionaries" / "hanviet_charmap.json"

# Override họ/chữ đa âm (đọc khác khi là họ người). Inline, chính xác — KHÔNG sửa.
_OVERRIDE: dict[str, str] = {
    "曾": "Tăng",   # họ (không phải "Tằng")
    "蒋": "Tưởng",
    "蔣": "Tưởng",
    "沈": "Thẩm",   # họ (không phải "Trầm")
    "钱": "Tiền",
    "錢": "Tiền",
    "仇": "Cừu",    # họ (không phải "Thù")
    "区": "Âu",     # họ (không phải "Khu")
    "查": "Tra",    # họ (không phải "Tcra"/"Tầm")
}

_charmap: Optional[dict[str, str]] = None  # lazy-loaded


def _load_charmap() -> dict[str, str]:
    """Nạp char-map chính 1 lần (cache). Thiếu file → {} (module vẫn chạy)."""
    global _charmap
    if _charmap is None:
        try:
            if _CHARMAP_PATH.exists():
                _charmap = json.loads(_CHARMAP_PATH.read_text(encoding="utf-8"))
                logger.info("Loaded Hán-Việt charmap: %d chars", len(_charmap))
            else:
                _charmap = {}
                logger.warning("Hán-Việt charmap not found at %s — names won't auto-fill", _CHARMAP_PATH)
        except Exception as e:
            logger.warning("Failed to load Hán-Việt charmap: %s", e)
            _charmap = {}
    return _charmap


def char_to_hanviet(ch: str) -> str:
    """1 chữ Hán → âm Hán-Việt thường (vd '永' → 'vĩnh'). Không tra được → ''."""
    if ch in _OVERRIDE:
        return _OVERRIDE[ch].lower()
    return _load_charmap().get(ch, "")


def to_hanviet(zh_text: str, title_case: bool = True) -> str:
    """
    Chuyển chuỗi Hán → âm Hán-Việt, ghép bằng dấu cách.

    - Chỉ chuyển chữ Hán (CJK Unified Ideographs). Ký tự khác (số, latin,
      dấu câu) giữ nguyên, tách thành 'tiếng' riêng nếu xen kẽ.
    - title_case=True → viết hoa chữ cái đầu mỗi tiếng (hợp tên riêng).
    - Nếu có chữ Hán KHÔNG tra được → trả "" (an toàn: caller giữ tên gốc,
      không chốt sai).

    Ví dụ: to_hanviet("永乐") -> "Vĩnh Lạc"; to_hanviet("朱棣") -> "Chu Đệ".
    """
    if not zh_text:
        return ""
    syllables: list[str] = []
    for ch in zh_text:
        if "一" <= ch <= "鿿":  # CJK ideograph
            hv = char_to_hanviet(ch)
            if not hv:
                return ""  # gặp chữ lạ → bỏ, để LLM/giữ gốc xử lý
            syllables.append(hv.capitalize() if title_case else hv)
        # ký tự không phải Hán: bỏ qua (tên riêng thường thuần Hán)
    return " ".join(syllables)
```

> ⚠️ Bảng `_OVERRIDE` copy **đúng** như trên (âm họ đã verify trong 11-PLAN). KHÔNG thêm chữ tự đoán vào override.

### ✅ Verify Part A (cheap-AI làm đủ)
1. `cd backend && python -c "import ast; ast.parse(open('memory/hanviet.py',encoding='utf-8').read()); print('parse OK')"`
2. Self-test (chạy được KHÔNG cần file data — dựa vào override + rỗng):
   ```python
   from memory.hanviet import to_hanviet, char_to_hanviet
   # Không có charmap → chữ thường trả "" → cả tên trả "" (an toàn)
   assert char_to_hanviet("曾") == "tăng"          # override luôn có
   assert to_hanviet("") == ""
   assert to_hanviet("曾") == "Tăng"               # 1 chữ, từ override
   # chữ không có trong override + chưa có data → "" (không bịa)
   assert to_hanviet("永乐") in ("", "Vĩnh Lạc")    # "" khi chưa có data; "Vĩnh Lạc" khi đã có
   print("hanviet module OK (charmap optional)")
   ```
3. KHÔNG import được vòng (chạy `python -c "import memory.hanviet"`).

> Sau khi sửa: `git diff` chỉ thấy **1 file mới** `backend/memory/hanviet.py`. KHÔNG đụng file khác.

---

## Part B — Tích hợp (Claude tự làm, KHÔNG giao cheap-AI)
> Ghi ở đây để rõ kế hoạch; cheap-AI BỎ QUA phần này.

- Trong `bootstrap._extract_wiki_entities` / xử lý term: nếu **source là CJK** (zh/ja/ko-hán) và 1 tên người/địa danh có target rỗng hoặc chỉ là romaji/pinyin → gọi `to_hanviet(source)`; nếu trả khác "" → set target đó, category name/place, **locked=True**.
- Guard: chỉ áp khi `to_hanviet` trả non-empty (đủ mọi chữ tra được). Không ghi đè term user đã chốt.
- Glossary→prompt injection sẵn có sẽ tự đưa tên locked vào (không cần đụng translator prompt).

## Part C — Data (Claude lo nguồn)
- Cần file `backend/data/dictionaries/hanviet_charmap.json` = `{ "<chữ Hán>": "<âm HV thường>" }`, nguồn **Thiều Chửu/phienam per-char** (~11k chữ, đã đo 94%; + pinyin→HV fallback → ~99%).
- License: Thiều Chửu (tác giả mất 1954 — nhiều khả năng PD; âm HV là dữ kiện). Kèm `NOTICE` provenance khi bundle.
- Module Part A đã graceful no-op khi thiếu file → có thể merge Part A trước, thả data sau.

---

## Lưu ý
- Đây là **per-char Hán-Việt**, KHÔNG phải dịch nghĩa. "永乐" → "Vĩnh Lạc" (âm), không phải "Vĩnh cửu vui vẻ".
- Hữu ích cho **zh→vi** và **tên chữ Hán trong ja→vi** (kanji). Không áp cho tên thuần kana/latin.
