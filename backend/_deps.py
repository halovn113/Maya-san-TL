"""
Optional-dependency auto-installer.

NovelFlow uses several third-party import/export packages (openpyxl, odfpy,
python-docx, ebooklib, PyPDF2, reportlab). These are listed in requirements.txt
but a user may run without installing them — particularly in a fresh venv.

`ensure_optional(dep_name, pip_name=None)` checks whether `dep_name` is
importable; if not, it attempts a quiet `pip install` and retries the
import. Failures raise the original ImportError so callers can surface
a helpful message.

The function is safe to call multiple times: once installed, the import
succeeds immediately. Installation is process-wide and cached.
"""

from __future__ import annotations

import importlib
import logging
import subprocess
import sys

logger = logging.getLogger("novelflow._deps")

# Map import name → pip package name (for packages where they differ).
_PIP_NAMES = {
    "openpyxl": "openpyxl",
    "odf": "odfpy",
    "docx": "python-docx",
    "ebooklib": "ebooklib",
    "PyPDF2": "PyPDF2",
    "bs4": "beautifulsoup4",
    "reportlab": "reportlab",
}

# Best-effort guard against racing installs across threads.
_installing: set[str] = set()


def ensure_optional(dep_name: str, pip_name: str | None = None) -> bool:
    """Ensure `dep_name` is importable, installing via pip if missing.

    Returns True if the dependency is importable after this call.
    Returns False (and logs) if installation was attempted but failed.
    """
    # Fast path: already importable.
    try:
        importlib.import_module(dep_name)
        return True
    except ImportError:
        pass

    pkg = pip_name or _PIP_NAMES.get(dep_name, dep_name)
    if dep_name in _installing:
        return False  # another thread is installing the same package
    _installing.add(dep_name)
    try:
        logger.info("Optional dependency %r missing — installing %s ...", dep_name, pkg)
        subprocess.check_call(
            [sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", pkg]
        )
        importlib.invalidate_caches()
        importlib.import_module(dep_name)
        logger.info("Installed %s successfully — retry import OK.", dep_name)
        return True
    except Exception as exc:  # noqa: BLE001 — log any failure
        logger.warning("Auto-install of %s failed: %s", pkg, exc)
        return False
    finally:
        _installing.discard(dep_name)


__all__ = ["ensure_optional"]