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
    # i/y orthography: phienam dùng "i" (lí/mĩ/kỉ) nhưng tên riêng VN quen "y".
    # An toàn override toàn cục vì dạng "y" cũng phổ biến chung (mỹ thuật, thế kỷ).
    "李": "Lý",     # họ Lý (charmap: "lí")
    "美": "Mỹ",     # (charmap: "mĩ")
    "纪": "Kỷ",     # (charmap: "kỉ")
    # NOTE: KHÔNG override các chữ đa âm phụ-thuộc-ngữ-cảnh ở đây (vd 乐 nhạc/lạc,
    # 棣 lệ/đệ) — override toàn cục sẽ làm hỏng từ thường (音乐 = "Âm Nhạc").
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
