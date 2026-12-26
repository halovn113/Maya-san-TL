"""
Learning Module — learns translation knowledge from already-translated works.

Supports: SRT, TXT, EPUB, DOCX, PDF, VTT, ASS subtitle files.

Two modes:
1. Bilingual: source + target files → align pairs → extract terminology, style, patterns
2. Monolingual: target-only file → analyze style, extract patterns, learn phrase conventions

Flow:
  Upload → Parse → (Align if bilingual) → AI Extract → User Review → Apply to Knowledge
"""

from .learner import LearningService
from .parser_adapters import parse_file, SUPPORTED_FORMATS

__all__ = ["LearningService", "parse_file", "SUPPORTED_FORMATS"]