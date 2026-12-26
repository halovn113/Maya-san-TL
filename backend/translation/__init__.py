"""
Translation module - v0.2 translation pipeline.

Components:
- translation_cache.py  : Translation caching with version tagging
- translation_loop.py    : Main translation loop
- translator_ai.py       : Translator AI (existing, works fine)
"""

from .translation_cache import TranslationCache
from .translation_loop import TranslationLoop

__all__ = ["TranslationCache", "TranslationLoop"]