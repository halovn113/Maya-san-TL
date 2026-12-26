"""
FakeAiProvider — returns canned responses for offline tests.

Subclasses AiProvider from director/ai_provider.py. No network, no API key.
Used by the regression harness to verify pipeline logic without calling a real LLM.
"""

from typing import Optional
from director.ai_provider import AiProvider


class FakeAiProvider(AiProvider):
    """Returns pre-configured canned responses, records calls for assertions.

    responses semantics:
      - list[str]: returned in order, one per generate() call.
        Raises IndexError if exhausted (detects over-calling).
      - dict[str, str]: keyed by substring of user_prompt (first match wins).
        Enables a single provider to serve both batch and per-item paths.
    """

    def __init__(self, responses: list[str] | dict[str, str], model: str = "fake-model"):
        self._responses = responses
        self.model_name = model
        self.calls: list[dict] = []  # recorded (system_prompt, user_prompt, kwargs)

    @property
    def model(self) -> str:
        return self.model_name

    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        **kwargs,
    ) -> str:
        self.calls.append({
            "system_prompt": system_prompt,
            "user_prompt": user_prompt,
            "kwargs": kwargs,
        })
        if isinstance(self._responses, list):
            if not self._responses:
                raise IndexError("FakeAiProvider exhausted: no more canned responses")
            return self._responses.pop(0)
        # dict[str, str] — find first key that is a substring of user_prompt
        for key, val in self._responses.items():
            if key in user_prompt:
                return val
        raise KeyError(
            f"FakeAiProvider dict lookup: no key matched user_prompt "
            f"(keys: {list(self._responses.keys())})"
        )

    async def generate_with_tools(
        self, system_prompt: str, user_prompt: str, **kwargs
    ):
        raise NotImplementedError("FakeAiProvider does not support tools")

    async def check_connection(self) -> bool:
        return True

    async def list_models(self) -> list[str]:
        return [self.model_name]

    async def close(self):
        pass
