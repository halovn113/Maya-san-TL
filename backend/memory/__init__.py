"""
Memory — project-scoped knowledge that grows with usage.

Each project has its own memory directory ({project_root}/memory/) containing:
- dictionary: term translations (glossary)
- wiki: character/entity profiles
- summary: chapter/scene summaries
- style: translation style guide + learned lessons
- version_tracker: knowledge version tracking for cache invalidation

Memory is per-project. "Knowledge" (genre conventions, language rules) is app-wide.
"""

from .dictionary import DictionaryManager
from .wiki import WikiManager
from .summary import SummaryManager
from .style import StyleManager
from .version_tracker import VersionTracker
from .timeline import TimelineManager
from .research import ResearchManager
from .worldbuilding import WorldManager

__all__ = [
    "DictionaryManager",
    "WikiManager",
    "SummaryManager",
    "StyleManager",
    "VersionTracker",
    "TimelineManager",
    "ResearchManager",
    "WorldManager",
]