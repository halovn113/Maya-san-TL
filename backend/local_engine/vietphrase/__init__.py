"""
VietPhrase Dictionary — zero-latency ZH→VI lookup engine.

Provides deterministic Chinese→Vietnamese word-level translation
via the VietPhrase open-source dictionary (878K entries).
Used by Instant Translate and the main pipeline's Hán-Việt layer.
"""

from .loader import load, is_loaded, get_dict, entry_count
from .lookup import translate, lookup_term
from .downloader import download_dicts

__all__ = [
    "load",
    "is_loaded",
    "get_dict",
    "entry_count",
    "translate",
    "lookup_term",
    "download_dicts",
]
