"""
Humanizer — post-translation editing pass to make translations read naturally.
Does NOT change translation logic; runs AFTER translation is complete.
"""

from .humanizer import Humanizer

__all__ = ["Humanizer"]
