"""
Standalone LlamaCpp provider — wraps llama-cpp-python for async inference.
Does NOT depend on the AiProvider ABC. Use directly from Fast Translate or
other contexts that need a simple local LLM call without RoleConfig overhead.
"""

from __future__ import annotations
import asyncio
from functools import partial

_llama_module = None  # lazy import — only load when first used


def _import_llama():
    global _llama_module
    if _llama_module is None:
        try:
            import llama_cpp
            _llama_module = llama_cpp
        except ImportError:
            _llama_module = None
    return _llama_module


def is_available() -> bool:
    """True if llama-cpp-python is installed (imports successfully)."""
    return _import_llama() is not None


class LlamaProvider:
    """
    Wraps llama-cpp-python for synchronous GGUF inference called from async context.
    All blocking calls run in a thread executor — never on the event loop.
    """

    def __init__(self, model_path: str, n_ctx: int = 8192, n_gpu_layers: int = 0):
        lc = _import_llama()
        if lc is None:
            raise RuntimeError("llama-cpp-python not installed")
        self._lc = lc
        self._model_path = model_path
        self._n_ctx = n_ctx
        self._n_gpu_layers = n_gpu_layers
        self._llm = None  # loaded lazily on first generate() call to avoid blocking the event loop

    async def _ensure_loaded(self):
        if self._llm is not None:
            return
        loop = asyncio.get_running_loop()
        self._llm = await loop.run_in_executor(
            None,
            lambda: self._lc.Llama(
                model_path=self._model_path,
                n_ctx=self._n_ctx,
                n_gpu_layers=self._n_gpu_layers,
                verbose=False,
            ),
        )

    async def generate(self, prompt: str, max_tokens: int = 2048, json_mode: bool = False) -> str:
        """Simple generate — single user prompt, returns text."""
        await self._ensure_loaded()
        loop = asyncio.get_running_loop()
        kwargs: dict = {
            "max_tokens": max_tokens,
            "temperature": 0.3,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        messages = [{"role": "user", "content": prompt}]
        fn = partial(self._llm.create_chat_completion, messages=messages, **kwargs)
        result = await loop.run_in_executor(None, fn)
        return (result["choices"][0]["message"]["content"] or "").strip()

    async def generate_structured(self, prompt: str, max_tokens: int = 1024) -> str:
        """Shorthand for JSON-mode generation."""
        return await self.generate(prompt, max_tokens=max_tokens, json_mode=True)
