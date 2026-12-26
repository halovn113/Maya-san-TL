"""
Update checker for llama-cpp-python (PyPI) and llama.cpp (GitHub upstream).
Uses a 24h cache file to avoid repeated network calls.
"""

from __future__ import annotations
import json
import time
from pathlib import Path

_CACHE_FILE = Path(__file__).resolve().parent.parent / "data" / "engine_update_cache.json"
_CACHE_TTL = 86400  # 24 hours

_PYPI_URL = "https://pypi.org/pypi/llama-cpp-python/json"
_GITHUB_URL = "https://api.github.com/repos/ggerganov/llama.cpp/releases/latest"


async def check_updates() -> dict:
    """
    Returns {
        "pypi_latest": "0.3.x" | None,
        "installed": "0.3.y" | None,
        "pypi_update_available": bool,
        "llama_cpp_latest_tag": "bXXXX" | None,
        "llama_cpp_latest_notes": str | None,
        "checked_at": int (unix ts)
    }
    Reads from cache if fresh (< 24h); fetches from network otherwise.
    """
    cache = _load_cache()
    if cache and time.time() - cache.get("checked_at", 0) < _CACHE_TTL:
        return cache

    import importlib.metadata
    import httpx

    installed = None
    try:
        installed = importlib.metadata.version("llama-cpp-python")
    except Exception:
        pass

    result: dict = {"installed": installed, "checked_at": int(time.time())}

    async with httpx.AsyncClient(timeout=10) as client:
        # PyPI check
        try:
            r = await client.get(_PYPI_URL)
            data = r.json()
            latest = data["info"]["version"]
            result["pypi_latest"] = latest
            result["pypi_update_available"] = (
                installed is not None and _version_gt(latest, installed)
            )
        except Exception:
            result["pypi_latest"] = None
            result["pypi_update_available"] = False

        # GitHub llama.cpp upstream check
        try:
            r = await client.get(_GITHUB_URL, headers={"Accept": "application/vnd.github+json"})
            rel = r.json()
            result["llama_cpp_latest_tag"] = rel.get("tag_name")
            body = rel.get("body", "")
            notes = "\n".join(line for line in body.splitlines()[:3] if line.strip())
            result["llama_cpp_latest_notes"] = notes
        except Exception:
            result["llama_cpp_latest_tag"] = None
            result["llama_cpp_latest_notes"] = None

    _save_cache(result)
    return result


def _version_gt(a: str, b: str) -> bool:
    """True if version a > b. Falls back to string inequality on parse failure."""
    try:
        from packaging.version import Version
        return Version(a) > Version(b)
    except Exception:
        return a != b


def _load_cache() -> dict | None:
    try:
        return json.loads(_CACHE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None


def _save_cache(data: dict):
    try:
        _CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        _CACHE_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except Exception:
        pass
