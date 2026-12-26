"""
Director AI — orchestrates context, summaries, glossary extraction,
character profiling, and session planning.

Architecture:
    DirectorOrchestrator
    ├── AiProvider (Ollama/OpenAI/Claude/Gemini)
    ├── GlossaryExtractor
    ├── CharacterExtractor
    ├── SummaryGenerator
    └── MemoryManager
"""

from .ai_provider import AiConfig, AiProvider, OllamaProvider, OpenAiProvider, create_provider
from .glossary import GlossaryExtractor
from .characters import CharacterExtractor
from .summaries import SummaryGenerator
from .memory_manager import MemoryManager
from .orchestrator import DirectorOrchestrator

__all__ = [
    "AiConfig",
    "AiProvider",
    "OllamaProvider",
    "OpenAiProvider",
    "create_provider",
    "GlossaryExtractor",
    "CharacterExtractor",
    "SummaryGenerator",
    "MemoryManager",
    "DirectorOrchestrator",
]
