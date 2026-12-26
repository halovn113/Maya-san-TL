"""
Knowledge — app-wide, shared across all projects.

Contains:
- kb_manager: built-in genre/language knowledge bases (wuxia, palace, isekai...)
- works_db: known works database (douluo_dalu, qing_yu_nian, zhu_xian)
- global_learning_manager: knowledge learned from past translation projects
- knowledge_compiler: bridges project memory + global knowledge into AI prompt context

For project-scoped data (glossary, characters, summaries, style), see `memory`.

Backward-compatible re-exports from `memory` module are provided below
so existing code doesn't break during migration.
"""

# ─── Global knowledge (stays here) ────────────────────────
from .kb_manager import KnowledgeBaseManager, get_kb_manager
from .works_db_manager import WorksDBManager, get_works_db

# ─── Global learning (knowledge learned from past projects) ─
from .global_learning_manager import GlobalLearningManager, get_global_learning_manager

# ─── Knowledge compiler (bridges memory + global KB) ──────
from .knowledge_compiler import KnowledgeCompiler, CompilerInput, CompilerOutput

# ─── Backward-compatible re-exports from memory module ────
# New code should import from `memory` directly:
#   from memory import DictionaryManager, WikiManager, ...
from memory.dictionary import DictionaryManager
from memory.wiki import WikiManager
from memory.summary import SummaryManager
from memory.style import StyleManager
from memory.version_tracker import VersionTracker

__all__ = [
    # Global knowledge
    "KnowledgeBaseManager",
    "get_kb_manager",
    "WorksDBManager",
    "get_works_db",
    # Global learning
    "GlobalLearningManager",
    "get_global_learning_manager",
    # Compiler
    "KnowledgeCompiler",
    "CompilerInput",
    "CompilerOutput",
    # Memory re-exports (backward compat)
    "DictionaryManager",
    "WikiManager",
    "SummaryManager",
    "StyleManager",
    "VersionTracker",
]