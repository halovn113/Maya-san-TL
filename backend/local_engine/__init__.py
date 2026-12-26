"""
Local Engine — built-in LLM execution without external dependencies like Ollama.
Provides standalone provider wrappers, hardware detection, GPU installer, and
update checker.
"""

from .llama_provider import LlamaProvider, is_available

__all__ = ["LlamaProvider", "is_available"]
