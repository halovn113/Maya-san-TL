"""
VietPhrase dictionary loader.

Parses VietPhrase.txt, Names.txt, and LuatNhan.txt into an in-memory dict.
Supports both tab-separated (`zh\tvi`) and equals-separated (`zh=vi/alt`) formats.
"""

from pathlib import Path

_DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "vietphrase"
_VP_FILE = _DATA_DIR / "VietPhrase.txt"
_NAMES_FILE = _DATA_DIR / "Names.txt"
_LN_FILE = _DATA_DIR / "LuatNhan.txt"
_ALLOWED_FILES = {"VietPhrase.txt", "Names.txt", "LuatNhan.txt"}

_dict: dict[str, str] = {}
_loaded = False


def _parse_line(line: str) -> tuple[str, str] | None:
    s = line.strip()
    if not s or s.startswith("#"):
        return None
    if "\t" in s:
        k, v = s.split("\t", 1)
    elif "=" in s:
        k, v = s.split("=", 1)
    else:
        return None
    k = k.strip()
    # Keep first preferred meaning when VietPhrase lists slash-separated alternatives
    v = v.strip().split("/", 1)[0].strip()
    if not k or not v:
        return None
    return k, v


def load(force: bool = False) -> bool:
    """Load dictionary files into memory. Returns True if successful."""
    global _dict, _loaded
    if _loaded and not force:
        return True
    if not any(p.exists() for p in (_VP_FILE, _NAMES_FILE, _LN_FILE)):
        return False

    d: dict[str, str] = {}
    # Load order: VietPhrase -> LuatNhan -> Names (Names overrides generic phrases)
    for path in (_VP_FILE, _LN_FILE, _NAMES_FILE):
        if not path.exists():
            continue
        with open(path, encoding="utf-8", errors="ignore") as f:
            for line in f:
                parsed = _parse_line(line)
                if parsed:
                    d[parsed[0]] = parsed[1]

    _dict = d
    _loaded = True
    return True


def import_dictionary(content: str, filename: str = "VietPhrase.txt") -> dict:
    """Save an uploaded VietPhrase/Names/LuatNhan dictionary and reload in-memory."""
    safe_name = Path(filename).name
    if safe_name not in _ALLOWED_FILES:
        safe_name = "VietPhrase.txt"
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    target = _DATA_DIR / safe_name
    target.write_text(content, encoding="utf-8")
    load(force=True)
    return {"ok": True, "filename": safe_name, "entries": len(_dict)}


def is_loaded() -> bool:
    return _loaded


def get_dict() -> dict[str, str]:
    return _dict


def entry_count() -> int:
    return len(_dict)
