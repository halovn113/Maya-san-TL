"""
VietPhrase dictionary downloader.

Downloads VietPhrase.txt + LuatNhan.txt from the GitHub repo on demand.
"""

import asyncio
from pathlib import Path

import httpx

from .loader import _DATA_DIR, _VP_FILE, _LN_FILE

# Raw file URLs from the GitHub repo
_VIETPHRASE_URL = "https://raw.githubusercontent.com/truyencuatui/VietPhrase/master/VietPhrase.txt"
_LUATNHAN_URL = "https://raw.githubusercontent.com/truyencuatui/VietPhrase/master/LuatNhan.txt"


async def download_dicts(progress_cb=None) -> bool:
    """Download VietPhrase.txt + LuatNhan.txt.

    progress_cb(pct: int) called during download with overall percentage.
    Returns True if both downloads succeeded.
    """
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    files = [(_VIETPHRASE_URL, _VP_FILE), (_LUATNHAN_URL, _LN_FILE)]

    async with httpx.AsyncClient(timeout=60) as client:
        for i, (url, path) in enumerate(files):
            try:
                async with client.stream("GET", url) as r:
                    total = int(r.headers.get("content-length", 0))
                    downloaded = 0
                    with open(path, "wb") as f:
                        async for chunk in r.aiter_bytes(8192):
                            f.write(chunk)
                            downloaded += len(chunk)
                            if progress_cb and total:
                                pct = int(
                                    ((i * total + downloaded) / (len(files) * total)) * 100
                                )
                                progress_cb(pct)
            except Exception:
                return False
    return True
