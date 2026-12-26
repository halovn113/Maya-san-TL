"""
AI Provider abstraction layer — supports shared or per-role config.

Config structure (config.json → ai):
{
  "mode": "shared" | "separate",
  
  // Shared config (used when mode=shared, or as default for separate)
  "provider": "ollama",
  "model": "qwen2.5:3b",
  "base_url": "http://localhost:11434/v1",
  "api_key": "",
  "temperature": 0.3,
  "max_tokens": 2048,
  "gguf_path": "",
  
  // Per-role overrides (used when mode=separate)
  "director": { ... same fields ... },
  "translator": { ... same fields ... },
  
  // Load strategy for local models
  "load_strategy": "auto"  // auto | sequential | parallel
}
"""

import json
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional

from usage.meter import UsageMeter
from usage.pricing import estimate_tokens

# ─── Usage recording helper ─────────────────────────────────
_USAGE_ROLE = ""  # set by callers via UsageMeter.set_context(role=...)


def _record_usage(model: str, resp_json: dict | None, system_prompt: str, user_prompt: str,
                  output_text: str, config=None) -> None:
    """Record provider counters and actual provider identity; never fail generation."""
    try:
        usage = (resp_json or {}).get("usage") or {}
        provider = getattr(config, "provider", "")
        preset_type = PROVIDER_PRESETS.get(provider, {}).get("type")
        local = True if preset_type in {"local", "builtin"} else False if preset_type == "cloud" else None
        cache = int(usage.get("prompt_cache_hit_tokens") or usage.get("cache_read_input_tokens")
                    or (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
        creation = int(usage.get("cache_creation_input_tokens") or 0)
        measured = any(key in usage for key in ("prompt_tokens", "input_tokens", "completion_tokens", "output_tokens"))
        if measured:
            incoming = int(usage.get("prompt_tokens", usage.get("input_tokens", 0)) or 0)
            outgoing = int(usage.get("completion_tokens", usage.get("output_tokens", 0)) or 0)
            # Anthropic reports uncached input separately from cache reads/writes.
            if "input_tokens" in usage and "prompt_tokens" not in usage:
                incoming += cache + creation
        else:
            incoming = estimate_tokens(system_prompt + "\n" + user_prompt)
            outgoing = estimate_tokens(output_text)
            cache = creation = 0
        UsageMeter.record(model=model, input_tokens=incoming, output_tokens=outgoing,
                          cache_tokens=cache, cache_creation_tokens=creation,
                          provider=provider, is_local=local, estimated=not measured)
    except Exception:
        logger.debug("Usage recording skipped", exc_info=True)

import httpx

logger = logging.getLogger("novelflow.director.ai_provider")

# ─── Provider Presets ────────────────────────────────────────

PROVIDER_PRESETS: dict[str, dict] = {
    # ── Local ─────────────────────────────────────────────────
    "ollama":     {"label": "Ollama (Local)",              "base_url": "http://localhost:11434/v1",                       "default_model": "qwen2.5:3b",                             "requires_key": False, "type": "local"},
    "llama.cpp":  {"label": "llama.cpp Server (Local)",     "base_url": "http://localhost:8080/v1",                        "default_model": "qwen2.5-3b",                              "requires_key": False, "type": "local"},
    "lmstudio":   {"label": "LM Studio (Local)",            "base_url": "http://localhost:1234/v1",                        "default_model": "auto",                                    "requires_key": False, "type": "local"},
    "vllm":       {"label": "vLLM (Local)",                 "base_url": "http://localhost:8000/v1",                        "default_model": "qwen2.5-3b",                              "requires_key": False, "type": "local"},
    "text-gen-webui": {"label": "text-gen-webui (Local)",   "base_url": "http://localhost:5000/v1",                        "default_model": "auto",                                    "requires_key": False, "type": "local"},

    # ── Cloud (Western) ───────────────────────────────────────
    "openai":     {"label": "OpenAI",                       "base_url": "https://api.openai.com/v1",                       "default_model": "gpt-4o-mini",                             "requires_key": True,  "type": "cloud"},
    "anthropic":  {"label": "Anthropic (Claude)",           "base_url": "https://api.anthropic.com/v1",                    "default_model": "claude-3-5-sonnet-20241022",              "requires_key": True,  "type": "cloud"},
    "gemini":     {"label": "Google Gemini",                "base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "default_model": "gemini-2.0-flash",              "requires_key": True,  "type": "cloud"},
    "groq":       {"label": "Groq",                         "base_url": "https://api.groq.com/openai/v1",                  "default_model": "llama-3.3-70b-versatile",                 "requires_key": True,  "type": "cloud"},
    "together":   {"label": "Together AI",                  "base_url": "https://api.together.xyz/v1",                     "default_model": "meta-llama/Llama-3.3-70B-Instruct-Turbo", "requires_key": True,  "type": "cloud"},
    "deepseek":   {"label": "DeepSeek",                     "base_url": "https://api.deepseek.com/v1",                     "default_model": "deepseek-chat",                           "requires_key": True,  "type": "cloud"},
    "mistral":    {"label": "Mistral AI",                   "base_url": "https://api.mistral.ai/v1",                       "default_model": "mistral-large-latest",                    "requires_key": True,  "type": "cloud"},
    "openrouter": {"label": "OpenRouter",                   "base_url": "https://openrouter.ai/api/v1",                    "default_model": "openai/gpt-4o-mini",                      "requires_key": True,  "type": "cloud"},
    "azure":      {"label": "Azure OpenAI",                 "base_url": "https://{resource}.openai.azure.com/openai/v1",  "default_model": "gpt-4o-mini",                             "requires_key": True,  "type": "cloud"},

    # ── Cloud (Chinese) ─────────────────────────────────────────
    "glm":        {"label": "GLM (Zhipu AI)",                "base_url": "https://open.bigagi.cn/v1",                       "default_model": "glm-4-flash",                             "requires_key": True,  "type": "cloud"},
    "minimax":    {"label": "MiniMax",                      "base_url": "https://api.minimax.io/v1",                 "default_model": "MiniMax-Text-01",                       "requires_key": True,  "type": "cloud"},
    "qianwen":    {"label": "Qianwen (Alibaba)",            "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "default_model": "qwen-turbo",                        "requires_key": True,  "type": "cloud"},
    "doubao":     {"label": "Doubao (ByteDance)",           "base_url": "https://ark.cn-beijing.volces.com/api/v3",       "default_model": "doubao-pro-32k",                          "requires_key": True,  "type": "cloud"},
    "baichuan":   {"label": "Baichuan AI",                  "base_url": "https://api.baichuan-ai.com/v1",                  "default_model": "Baichuan4-Turbo",                        "requires_key": True,  "type": "cloud"},
    "yi":         {"label": "01.AI (Yi)",                   "base_url": "https://api.01.ai/v1",                            "default_model": "yi-large",                                "requires_key": True,  "type": "cloud"},
    "hunyuan":    {"label": "Hunyuan (Tencent)",            "base_url": "https://hunyuan.cloud.tencent.com/v1",            "default_model": "hunyuan-pro",                            "requires_key": True,  "type": "cloud"},
    "siliconflow":{"label": "SiliconFlow",                  "base_url": "https://api.siliconflow.cn/v1",                   "default_model": "Qwen/Qwen2.5-7B-Instruct",               "requires_key": True,  "type": "cloud"},
    "moonshot":   {"label": "Moonshot (Kimi)",              "base_url": "https://api.moonshot.cn/v1",                     "default_model": "moonshot-v1-8k",                          "requires_key": True,  "type": "cloud"},

    # ── Cloud (Other) ──────────────────────────────────────────
    "xai":        {"label": "X.AI (Grok)",                  "base_url": "https://api.x.ai/v1",                            "default_model": "grok-3-mini",                             "requires_key": True,  "type": "cloud"},
    "perplexity": {"label": "Perplexity AI",                "base_url": "https://api.perplexity.ai",                      "default_model": "sonar",                                   "requires_key": True,  "type": "cloud"},
    "fireworks":  {"label": "Fireworks AI",                 "base_url": "https://api.fireworks.ai/inference/v1",           "default_model": "accounts/fireworks/models/llama-v3p1-8b-instruct", "requires_key": True, "type": "cloud"},
    "cerebras":   {"label": "Cerebras",                     "base_url": "https://api.cerebras.ai/v1",                     "default_model": "llama-3.3-70b",                           "requires_key": True,  "type": "cloud"},
    "novita":     {"label": "Novita AI",                    "base_url": "https://api.novita.ai/v3/openai",                 "default_model": "qwen/qwen2.5-7b-instruct",                "requires_key": True,  "type": "cloud"},

    # ── Other ──────────────────────────────────────────────────
    "custom":     {"label": "Custom (OpenAI-compatible)",   "base_url": "http://localhost:8000/v1",                        "default_model": "auto",                                    "requires_key": False, "type": "custom"},
    "custom-anthropic": {"label": "Custom (Anthropic-compatible)", "base_url": "http://localhost:8000",                   "default_model": "auto",                                    "requires_key": False, "type": "custom", "anthropic_format": True},
    "llamacpp":   {"label": "llama.cpp Built-in (GGUF)",    "base_url": "",                                               "default_model": "auto",                                    "requires_key": False, "type": "builtin"},
}

# Providers whose OpenAI-compatible endpoint accepts Anthropic-style
# `cache_control` on the system message for prompt caching. Strict allow-list:
# sending cache_control to a server that doesn't understand it can 400.
_PROVIDERS_WITH_CACHE_CONTROL: frozenset[str] = frozenset({
    "deepseek",      # auto-caches system prompt; explicit tag is accepted
    "openrouter",    # forwards cache_control to upstream providers that support it
})


def get_provider_presets() -> dict: return PROVIDER_PRESETS
def get_preset(provider_id: str) -> dict | None: return PROVIDER_PRESETS.get(provider_id)


# ─── RoleConfig ──────────────────────────────────────────────

@dataclass
class RoleConfig:
    """Config for a single AI role (director or translator)."""
    provider: str = "ollama"
    model: str = "qwen2.5:3b"
    base_url: str = "http://localhost:11434/v1"
    api_key: str = ""
    temperature: float = 0.3
    max_tokens: int = 2048
    gguf_path: str = ""
    api_version: str = ""
    # API format: "openai" (POST /chat/completions) or "anthropic" (POST /messages)
    api_format: str = "openai"
    # DeepSeek V4 thinking toggle. None = provider default (thinking ON for V4);
    # True = force thinking; False = disable. Only sent to DeepSeek (ignored else).
    enable_thinking: Optional[bool] = None
    # Reasoning depth. "" = provider default; "low"|"medium"|"high"|"max".
    # Only sent to DeepSeek (other providers use different params; ignored else).
    reasoning_effort: str = ""

    # Sampling params (LM Studio-style tuning)
    top_p: float = 1.0
    top_k: int = 0               # 0 = disabled
    repeat_penalty: float = 1.1
    min_p: float = 0.0
    presence_penalty: float = 0.0
    frequency_penalty: float = 0.0
    seed: int = -1               # -1 = random
    stop: list[str] = field(default_factory=list)

    # Local engine params (llama.cpp built-in only)
    n_ctx: int = 4096
    n_gpu_layers: int = 0        # -1 = offload all to GPU
    n_threads: int = 0           # 0 = auto

    def __post_init__(self):
        import math
        for name in ('temperature', 'top_p', 'repeat_penalty', 'min_p', 'presence_penalty', 'frequency_penalty',
                     'max_tokens', 'top_k', 'seed', 'n_ctx', 'n_gpu_layers', 'n_threads'):
            value = getattr(self, name)
            integer = name in {'max_tokens', 'top_k', 'seed', 'n_ctx', 'n_gpu_layers', 'n_threads'}
            try:
                number = float(value)
                if isinstance(value, bool) or not math.isfinite(number) or (integer and not number.is_integer()):
                    raise ValueError()
                if name in {'max_tokens', 'n_ctx'} and number <= 0:
                    raise ValueError()
                if name == 'temperature' and not 0 <= number <= 2:
                    raise ValueError()
                setattr(self, name, int(number) if integer else number)
            except (TypeError, ValueError, OverflowError):
                raise ValueError(f'Invalid numeric AI setting: {name}') from None

    def to_dict(self) -> dict:
        return {
            "provider": self.provider, "model": self.model,
            "base_url": self.base_url, "api_key": self.api_key,
            "temperature": self.temperature, "max_tokens": self.max_tokens,
            "gguf_path": self.gguf_path, "api_version": self.api_version,
            "api_format": self.api_format,
            "enable_thinking": self.enable_thinking,
            "reasoning_effort": self.reasoning_effort,
            "top_p": self.top_p, "top_k": self.top_k,
            "repeat_penalty": self.repeat_penalty, "min_p": self.min_p,
            "presence_penalty": self.presence_penalty, "frequency_penalty": self.frequency_penalty,
            "seed": self.seed, "stop": self.stop,
            "n_ctx": self.n_ctx, "n_gpu_layers": self.n_gpu_layers,
            "n_threads": self.n_threads,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "RoleConfig":
        if not isinstance(data, dict):
            data = {}
        return cls(
            provider=data.get("provider", "ollama"),
            model=data.get("model", "qwen2.5:3b"),
            base_url=data.get("base_url", "http://localhost:11434/v1"),
            api_key=data.get("api_key", ""),
            temperature=data.get("temperature", 0.3),
            max_tokens=data.get("max_tokens", 2048),
            gguf_path=data.get("gguf_path", ""),
            api_version=data.get("api_version", ""),
            api_format=data.get("api_format", "openai"),
            enable_thinking=data.get("enable_thinking", None),
            reasoning_effort=data.get("reasoning_effort", "") or "",
            top_p=data.get("top_p", 1.0),
            top_k=data.get("top_k", 0),
            repeat_penalty=data.get("repeat_penalty", 1.1),
            min_p=data.get("min_p", 0.0),
            presence_penalty=data.get("presence_penalty", 0.0),
            frequency_penalty=data.get("frequency_penalty", 0.0),
            seed=data.get("seed", -1),
            stop=data.get("stop") or [],
            n_ctx=data.get("n_ctx", 4096),
            n_gpu_layers=data.get("n_gpu_layers", 0),
            n_threads=data.get("n_threads", 0),
        )

    @classmethod
    def from_preset(cls, provider_id: str) -> "RoleConfig":
        preset = PROVIDER_PRESETS.get(provider_id, PROVIDER_PRESETS["ollama"])
        return cls(
            provider=provider_id,
            model=preset["default_model"],
            base_url=preset["base_url"],
            api_format="anthropic" if preset.get("anthropic_format") else "openai",
        )

    @property
    def is_local(self) -> bool:
        """Check if this is a local provider (not cloud API)."""
        preset = PROVIDER_PRESETS.get(self.provider, {})
        return preset.get("type") in ("local", "builtin") or self.provider == "custom"


# ─── AiConfig (top-level) ────────────────────────────────────

@dataclass
class AiConfig:
    """Top-level AI configuration with shared or per-role mode."""
    mode: str = "shared"  # "shared" | "separate"
    provider: str = "ollama"
    model: str = "qwen2.5:3b"
    base_url: str = "http://localhost:11434/v1"
    api_key: str = ""
    temperature: float = 0.3
    max_tokens: int = 2048
    gguf_path: str = ""
    api_version: str = ""
    load_strategy: str = "auto"  # "auto" | "sequential" | "parallel"
    api_format: str = "openai"   # "openai" | "anthropic"
    enable_thinking: Optional[bool] = None
    reasoning_effort: str = ""

    # Per-role configs (populated in separate mode)
    director: RoleConfig = field(default_factory=RoleConfig)
    translator: RoleConfig = field(default_factory=RoleConfig)
    # Front-desk control chatbot. Small/fast (local default) or API; falls back to director.
    assistant: RoleConfig = field(default_factory=RoleConfig)

    def get_role_config(self, role: str) -> RoleConfig:
        """Get the effective config for a role."""
        if self.mode == "separate":
            if role == "director":
                return self.director
            elif role == "translator":
                return self.translator
            elif role == "assistant":
                # Assistant is optional; if left at defaults, ride on the director config.
                return self.assistant if self.assistant != RoleConfig() else self.director
        # Fallback: build from shared config
        return RoleConfig(
            provider=self.provider, model=self.model,
            base_url=self.base_url, api_key=self.api_key,
            temperature=self.temperature, max_tokens=self.max_tokens,
            gguf_path=self.gguf_path, api_version=self.api_version,
            api_format=self.api_format,
            enable_thinking=self.enable_thinking,
            reasoning_effort=self.reasoning_effort,
        )

    def is_dual_local(self) -> bool:
        """Check if BOTH roles use local providers (may need memory warning)."""
        d = self.get_role_config("director")
        t = self.get_role_config("translator")
        return d.is_local and t.is_local

    def are_providers_different(self) -> bool:
        """Check if director and translator use different providers."""
        if self.mode != "separate":
            return False
        return (
            self.director.provider != self.translator.provider or
            self.director.model != self.translator.model
        )

    def to_dict(self) -> dict:
        return {
            "mode": self.mode,
            "provider": self.provider, "model": self.model,
            "base_url": self.base_url, "api_key": self.api_key,
            "temperature": self.temperature, "max_tokens": self.max_tokens,
            "gguf_path": self.gguf_path, "api_version": self.api_version,
            "api_format": self.api_format,
            "enable_thinking": self.enable_thinking,
            "reasoning_effort": self.reasoning_effort,
            "load_strategy": self.load_strategy,
            "director": self.director.to_dict(),
            "translator": self.translator.to_dict(),
            "assistant": self.assistant.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AiConfig":
        shared = RoleConfig.from_dict(data)
        data = {**data, 'temperature': shared.temperature, 'max_tokens': shared.max_tokens}
        return cls(
            mode=data.get("mode", "shared"),
            provider=data.get("provider", "ollama"),
            model=data.get("model", "qwen2.5:3b"),
            base_url=data.get("base_url", "http://localhost:11434/v1"),
            api_key=data.get("api_key", ""),
            temperature=data.get("temperature", 0.3),
            max_tokens=data.get("max_tokens", 2048),
            gguf_path=data.get("gguf_path", ""),
            api_version=data.get("api_version", ""),
            api_format=data.get("api_format", "openai"),
            enable_thinking=data.get("enable_thinking", None),
            reasoning_effort=data.get("reasoning_effort", "") or "",
            load_strategy=data.get("load_strategy", "auto"),
            director=RoleConfig.from_dict(data.get("director", {})),
            translator=RoleConfig.from_dict(data.get("translator", {})),
            assistant=RoleConfig.from_dict(data.get("assistant", {})),
        )


# ─── Sampling Param Builder ──────────────────────────────────

# Cloud providers that only accept standard OpenAI params
# top_k / repeat_penalty / min_p are NOT standard OpenAI — sending them
# to strict cloud APIs causes 400 errors.
STRICT_CLOUD_PROVIDERS = {
    "openai", "anthropic", "deepseek", "gemini", "mistral", "groq",
    "openrouter", "azure", "together", "xai", "perplexity", "fireworks",
    "cerebras", "novita", "glm", "minimax", "qianwen", "doubao",
    "baichuan", "yi", "hunyuan", "siliconflow", "moonshot",
}


def _build_sampling_payload(config: RoleConfig) -> dict:
    """Build sampling parameters dict from RoleConfig.

    Returns only fields that differ from defaults to avoid breaking providers.
    For strict cloud providers: only standard OpenAI fields.
    For local providers: also include top_k, repeat_penalty, min_p.
    """
    payload: dict = {}
    is_cloud = config.provider in STRICT_CLOUD_PROVIDERS

    # Standard OpenAI fields (safe for all providers)
    if config.temperature != 1.0:
        payload["temperature"] = config.temperature
    if config.top_p != 1.0:
        payload["top_p"] = config.top_p
    if config.max_tokens:
        payload["max_tokens"] = config.max_tokens
    if config.presence_penalty != 0.0:
        payload["presence_penalty"] = config.presence_penalty
    if config.frequency_penalty != 0.0:
        payload["frequency_penalty"] = config.frequency_penalty
    if config.seed >= 0:
        payload["seed"] = config.seed
    if config.stop:
        payload["stop"] = config.stop

    # Non-standard fields — only for local/custom providers
    if not is_cloud:
        if config.top_k > 0:
            payload["top_k"] = config.top_k
        if config.repeat_penalty != 1.1:
            payload["repeat_penalty"] = config.repeat_penalty
        if config.min_p > 0.0:
            payload["min_p"] = config.min_p

    return payload


# ─── Tool Calling Types ──────────────────────────────────────

ToolDefinition = dict  # OpenAI-style: {"type": "function", "function": {"name": ..., "parameters": ...}}
ToolCall = dict        # {"id": str, "type": "function", "function": {"name": str, "arguments": str}}


# ─── Abstract Provider ───────────────────────────────────────

class AiProvider(ABC):
    @abstractmethod
    async def generate(self, system_prompt: str, user_prompt: str, **kwargs) -> str: ...

    async def generate_with_tools(
        self, system_prompt: str, user_prompt: str,
        tools: list[ToolDefinition] | None = None,
        **kwargs,
    ) -> tuple[str, list[ToolCall]]:
        """
        Generate with optional tool calling support.
        Returns (content_text, tool_calls_list).
        Default fallback: calls generate() and returns (result, []).
        Override in subclasses that support native tool calling.
        """
        text = await self.generate(system_prompt, user_prompt, **kwargs)
        return text, []

    @abstractmethod
    async def check_connection(self) -> bool: ...
    @abstractmethod
    async def list_models(self) -> list[str]: ...

    # ─── Batch API (optional) ───────────────────────────────────
    def supports_batch(self) -> bool:
        return False
    async def submit_batch(self, requests: list[dict]) -> str:
        raise NotImplementedError("Batch API not supported by this provider")
    async def poll_batch(self, batch_id: str) -> dict:
        raise NotImplementedError("Batch API not supported by this provider")

# ─── OpenAI-compatible Provider ──────────────────────────────

def _thinking_param(config) -> dict:
    """DeepSeek V4 thinking toggle as a request-body fragment.

    Returns {} unless the provider is DeepSeek AND enable_thinking is explicitly
    set (None = leave provider default). Gated to DeepSeek because other
    OpenAI-compatible providers reject an unknown `thinking` key.
    Doc: deepseek-v4 defaults to thinking=enabled; {"thinking":{"type":"disabled"}}
    turns it off (same shape on both the OpenAI and Anthropic endpoints).
    """
    et = getattr(config, "enable_thinking", None)
    if et is None:
        return {}
    haystack = f"{getattr(config, 'base_url', '') or ''} {getattr(config, 'provider', '') or ''}".lower()
    if "deepseek" not in haystack:
        return {}
    return {"thinking": {"type": "enabled" if et else "disabled"}}


def _reasoning_effort_param(config) -> dict:
    """DeepSeek V4 reasoning-depth as a request-body fragment.

    Returns {} unless reasoning_effort is set AND the provider is DeepSeek.
    Gated to DeepSeek because the param name/values differ per provider (OpenAI
    reasoning models also use `reasoning_effort` but only on o-series; Anthropic
    uses output_config.effort; Gemini uses thinkingConfig) — emitting it blindly
    would 400 on a non-reasoning model.
    """
    eff = (getattr(config, "reasoning_effort", "") or "").strip().lower()
    if not eff:
        return {}
    haystack = f"{getattr(config, 'base_url', '') or ''} {getattr(config, 'provider', '') or ''}".lower()
    if "deepseek" not in haystack:
        return {}
    return {"reasoning_effort": eff}


def parse_api_keys(raw: str | None) -> list[str]:
    """Split a single or multi-key string (comma, semicolon, or newline separated)
    into a deduplicated list of non-empty API keys while preserving order."""
    if not raw:
        return []
    import re
    seen: set[str] = set()
    keys: list[str] = []
    for part in re.split(r"[\r\n,;]+", str(raw)):
        k = part.strip()
        if k and k not in seen:
            seen.add(k)
            keys.append(k)
    return keys


class OpenAICompatibleProvider(AiProvider):
    def __init__(self, config: RoleConfig):
        self.config = config
        self._client: Optional[httpx.AsyncClient] = None
        self._api_keys: list[str] = parse_api_keys(config.api_key)
        self._key_cursor: int = 0

    @property
    def model(self) -> str:
        return self.config.model

    def _next_key(self) -> str:
        """Round-robin key selection from the Multi-Key Pool."""
        if not self._api_keys:
            return self.config.api_key or ""
        key = self._api_keys[self._key_cursor % len(self._api_keys)]
        self._key_cursor = (self._key_cursor + 1) % len(self._api_keys)
        return key

    def _auth_headers_for_key(self, key: str) -> dict[str, str]:
        if not key:
            return {}
        if getattr(self.config, 'api_format', 'openai') == 'anthropic':
            return {"x-api-key": key, "anthropic-version": "2023-06-01"}
        return {"Authorization": f"Bearer {key}"}

    async def _post_with_key_rotation(self, url: str, payload: dict) -> httpx.Response:
        """POST JSON with Multi-Key Pool round-robin and immediate key failover on HTTP 429."""
        n_keys = max(1, len(self._api_keys))
        last_resp: Optional[httpx.Response] = None
        for attempt in range(n_keys):
            key = self._next_key()
            extra_headers = self._auth_headers_for_key(key) if len(self._api_keys) > 1 else None
            if extra_headers:
                resp = await self.client.post(url, json=payload, headers=extra_headers)
            else:
                resp = await self.client.post(url, json=payload)
            if resp.status_code == 429 and attempt + 1 < n_keys:
                logger.warning(
                    f"Rate limited (429) on {self.config.provider} key #{attempt + 1}/{n_keys}; rotating to next key"
                )
                last_resp = resp
                continue
            resp.raise_for_status()
            return resp
        assert last_resp is not None
        last_resp.raise_for_status()
        return last_resp

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            headers = {"Content-Type": "application/json"}
            first_key = self._api_keys[0] if self._api_keys else (self.config.api_key or "")
            if first_key:
                headers.update(self._auth_headers_for_key(first_key))
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(120.0, connect=15.0),
                limits=httpx.Limits(max_connections=20, max_keepalive_connections=10, keepalive_expiry=60.0),
                headers=headers,
            )
        return self._client

    async def generate(self, system_prompt: str, user_prompt: str,
                       temperature: float | None = None, max_tokens: int | None = None,
                       **kwargs) -> str:
        temp = temperature if temperature is not None else self.config.temperature
        max_tok = max_tokens if max_tokens is not None else self.config.max_tokens

        # Anthropic-style API (MiniMax etc.)
        if getattr(self.config, 'api_format', 'openai') == 'anthropic':
            payload = {
                "model": self.model,
                "system": [{"type": "text", "text": system_prompt,
                            "cache_control": {"type": "ephemeral"}}],
                "messages": [{"role": "user", "content": user_prompt}],
                "temperature": temp, "max_tokens": max_tok,
            }
            # Anthropic supports top_p and stop_sequences
            if self.config.top_p != 1.0:
                payload["top_p"] = self.config.top_p
            if self.config.stop:
                payload["stop_sequences"] = self.config.stop
            payload.update(_thinking_param(self.config))
            payload.update(_reasoning_effort_param(self.config))
            try:
                resp = await self._post_with_key_rotation(
                    f"{self.config.base_url.rstrip('/')}/messages",
                    payload,
                )
                data = resp.json()
                blocks = data.get("content", [])
                text = "\n".join(b["text"] for b in blocks if b.get("type") == "text")
                _record_usage(self.model, data, system_prompt, user_prompt, text, self.config)
                return text
            except Exception as e:
                logger.error(f"API error ({self.config.provider}): {e}")
                raise

        # OpenAI-compatible API
        url = f"{self.config.base_url.rstrip('/')}/chat/completions"
        if self.config.provider == "azure" and self.config.api_version:
            url += f"?api-version={self.config.api_version}"

        system_msg: dict = {"role": "system", "content": system_prompt}
        if self.config.provider in _PROVIDERS_WITH_CACHE_CONTROL:
            system_msg["cache_control"] = {"type": "ephemeral"}
        payload = {"model": self.model, "messages": [
            system_msg,
            {"role": "user", "content": user_prompt},
        ], "temperature": temp, "max_tokens": max_tok, "stream": False}

        # Merge sampling params (respects cloud vs local whitelist)
        sampling = _build_sampling_payload(self.config)
        # Override with explicit kwargs
        if temperature is not None:
            sampling["temperature"] = temperature
        if max_tokens is not None:
            sampling["max_tokens"] = max_tokens
        payload.update(sampling)
        payload.update(_thinking_param(self.config))
        payload.update(_reasoning_effort_param(self.config))

        try:
            resp = await self._post_with_key_rotation(url, payload)
            data = resp.json()
            text = data["choices"][0]["message"]["content"]
            _record_usage(self.model, data, system_prompt, user_prompt, text, self.config)
            return text
        except Exception as e:
            logger.error(f"API error ({self.config.provider}): {e}")
            raise

    async def generate_with_tools(
        self, system_prompt: str, user_prompt: str,
        tools: list[ToolDefinition] | None = None,
        temperature: float | None = None, max_tokens: int | None = None,
        **kwargs,
    ) -> tuple[str, list[ToolCall]]:
        """OpenAI-compatible tool calling (covers OpenAI, Ollama, and all OpenAI-format APIs)."""
        temp = temperature if temperature is not None else self.config.temperature
        max_tok = max_tokens if max_tokens is not None else self.config.max_tokens
        if not tools:
            text = await self.generate(system_prompt, user_prompt, temperature=temp, max_tokens=max_tok)
            return text, []

        # Anthropic-style API with tools
        if getattr(self.config, 'api_format', 'openai') == 'anthropic':
            payload = {
                "model": self.model,
                "system": [{"type": "text", "text": system_prompt,
                            "cache_control": {"type": "ephemeral"}}],
                "messages": [{"role": "user", "content": user_prompt}],
                "temperature": temp, "max_tokens": max_tok,
                "tools": [t["function"] for t in tools if t.get("type") == "function"],
            }
            try:
                resp = await self._post_with_key_rotation(
                    f"{self.config.base_url.rstrip('/')}/messages",
                    payload,
                )
                data = resp.json()
                content = ""
                tool_calls: list[ToolCall] = []
                for block in data.get("content", []):
                    if block.get("type") == "text":
                        content += block.get("text", "")
                    elif block.get("type") == "tool_use":
                        tool_calls.append({
                            "id": block.get("id", ""),
                            "type": "function",
                            "function": {"name": block.get("name", ""), "arguments": json.dumps(block.get("input", {}))},
                        })
                _record_usage(self.model, data, system_prompt, user_prompt, content or "", self.config)
                return content or "(tool call)", tool_calls
            except Exception as e:
                logger.error(f"API error ({self.config.provider}): {e}")
                raise

        # OpenAI-compatible tool calling
        url = f"{self.config.base_url.rstrip('/')}/chat/completions"
        if self.config.provider == "azure" and self.config.api_version:
            url += f"?api-version={self.config.api_version}"

        sampling = _build_sampling_payload(self.config)
        if temperature is not None:
            sampling["temperature"] = temperature
        if max_tokens is not None:
            sampling["max_tokens"] = max_tokens

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
            "tools": tools,
            **sampling,
        }
        try:
            resp = await self._post_with_key_rotation(url, payload)
            data = resp.json()
            msg = data["choices"][0]["message"]
            content = msg.get("content", "") or ""
            raw_calls = msg.get("tool_calls") or []
            tool_calls = [
                {"id": tc["id"], "type": "function",
                 "function": {"name": tc["function"]["name"], "arguments": tc["function"]["arguments"]}}
                for tc in raw_calls
            ]
            _record_usage(self.model, data, system_prompt, user_prompt, content or "", self.config)
            return content or "(tool call)", tool_calls
        except Exception as e:
            logger.error(f"API error ({self.config.provider}): {e}")
            raise

    async def check_connection(self) -> bool:
        try:
            base = self.config.base_url.rstrip("/")
            if getattr(self.config, 'api_format', 'openai') == 'anthropic':
                # Anthropic-style: try /messages endpoint
                try:
                    resp = await self.client.post(f"{base}/messages", json={
                        "model": self.model, "messages": [{"role": "user", "content": "test"}], "max_tokens": 1
                    })
                    return resp.status_code in (200, 401, 403)  # 401 = key invalid but endpoint works
                except Exception: pass
                return False
            try:
                resp = await self.client.get(f"{base}/models")
                if resp.status_code == 200: return True
            except Exception: pass
            try:
                resp = await self.client.get(f"{base.replace('/v1', '')}/api/tags")
                if resp.status_code == 200: return True
            except Exception: pass
            return False
        except Exception: return False

    async def list_models(self) -> list[str]:
        try:
            resp = await self.client.get(f"{self.config.base_url.rstrip('/')}/models")
            if resp.status_code == 200:
                return [m.get("id", "") for m in resp.json().get("data", [])]
            resp = await self.client.get(f"{self.config.base_url.rstrip('/').replace('/v1', '')}/api/tags")
            if resp.status_code == 200:
                return [m["name"] for m in resp.json().get("models", [])]
        except Exception: pass
        return []

    # ─── Batch API (OpenAI / Azure Batches) ───────────────────
    def supports_batch(self) -> bool:
        # Only native OpenAI and Azure support batch API for now
        return self.config.provider in ("openai", "azure")
    async def _upload_batch_file(self, requests: list[dict]) -> str:
        """Upload a JSONL file for batch processing. Returns file_id."""
        lines = []
        for req in requests:
            lines.append(json.dumps({
                "custom_id": req["custom_id"],
                "method": "POST",
                "url": "/v1/chat/completions",
                "body": req["params"],
            }, ensure_ascii=False))
        jsonl_body = "\n".join(lines)
        files = {"file": ("batch.jsonl", jsonl_body, "application/json")}
        data = {"purpose": "batch"}
        try:
            resp = await self.client.post(
                f"{self.config.base_url.rstrip('/')}/files",
                data=data,
                files=files,
            )
            resp.raise_for_status()
            return resp.json()["id"]
        except Exception as e:
            logger.error(f"OpenAI batch file upload failed: {e}")
            raise
    async def submit_batch(self, requests: list[dict]) -> str:
        """Submit batch via OpenAI Batch API."""
        file_id = await self._upload_batch_file(requests)
        payload = {
            "input_file_id": file_id,
            "endpoint": "/v1/chat/completions",
            "completion_window": "24h",
        }
        try:
            resp = await self.client.post(
                f"{self.config.base_url.rstrip('/')}/batches",
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
            batch_id = data.get("id", "")
            logger.info(f"OpenAI batch submitted: {batch_id} (file {file_id})")
            return batch_id
        except Exception as e:
            logger.error(f"OpenAI batch submit failed: {e}")
            raise
    async def poll_batch(self, batch_id: str) -> dict:
        """Poll OpenAI batch status.
        Returns dict with keys: status, results, raw.
        """
        try:
            resp = await self.client.get(
                f"{self.config.base_url.rstrip('/')}/batches/{batch_id}",
            )
            resp.raise_for_status()
            data = resp.json()
            status = data.get("status", "unknown")
            result = {"status": status, "results": None, "raw": data}
            if status == "completed":
                output_file_id = data.get("output_file_id")
                if output_file_id:
                    file_resp = await self.client.get(
                        f"{self.config.base_url.rstrip('/')}/files/{output_file_id}/content",
                    )
                    file_resp.raise_for_status()
                    lines = file_resp.text.strip().split("\n")
                    results = []
                    for line in lines:
                        if not line.strip():
                            continue
                        entry = json.loads(line)
                        custom_id = entry.get("custom_id", "")
                        response = entry.get("response", {})
                        body = response.get("body", {})
                        choices = body.get("choices", [])
                        if choices:
                            text = choices[0].get("message", {}).get("content", "")
                        else:
                            text = ""
                        err = body.get("error")
                        results.append({
                            "custom_id": custom_id,
                            "output": text,
                            "error": err.get("message", "") if err else None,
                        })
                    result["results"] = results
                elif data.get("error_file_id"):
                    # All requests failed — fetch error file for diagnostics
                    err_resp = await self.client.get(
                        f"{self.config.base_url.rstrip('/')}/files/{data['error_file_id']}/content",
                    )
                    err_resp.raise_for_status()
                    lines = err_resp.text.strip().split("\n")
                    results = []
                    for line in lines:
                        if not line.strip():
                            continue
                        entry = json.loads(line)
                        custom_id = entry.get("custom_id", "")
                        err = entry.get("error", {})
                        results.append({
                            "custom_id": custom_id,
                            "output": None,
                            "error": err.get("message", "batch error"),
                        })
                    result["results"] = results
            return result
        except Exception as e:
            logger.error(f"OpenAI batch poll failed: {e}")
            raise
    async def close(self):
        if self._client: await self._client.aclose(); self._client = None


# ─── Anthropic Provider ──────────────────────────────────────

class AnthropicProvider(AiProvider):
    def __init__(self, config: RoleConfig):
        self.config = config
        self._client: Optional[httpx.AsyncClient] = None

    @property
    def model(self) -> str: return self.config.model

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=15.0), headers={
                "x-api-key": self.config.api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            })
        return self._client

    async def generate(self, system_prompt: str, user_prompt: str,
                       temperature: float | None = None, max_tokens: int | None = None,
                       **kwargs) -> str:
        temp = temperature if temperature is not None else self.config.temperature
        max_tok = max_tokens if max_tokens is not None else self.config.max_tokens
        payload = {"model": self.model,
                   "system": [{"type": "text", "text": system_prompt,
                               "cache_control": {"type": "ephemeral"}}],
                   "messages": [{"role": "user", "content": user_prompt}],
                   "temperature": temp, "max_tokens": max_tok}
        if self.config.top_p != 1.0:
            payload["top_p"] = self.config.top_p
        if self.config.stop:
            payload["stop_sequences"] = self.config.stop
        try:
            resp = await self.client.post(f"{self.config.base_url.rstrip('/')}/messages", json=payload)
            resp.raise_for_status()
            data = resp.json()
            blocks = data.get("content", [])
            text = "\n".join(b["text"] for b in blocks if b.get("type") == "text")
            _record_usage(self.model, data, system_prompt, user_prompt, text, self.config)
            return text
        except Exception as e:
            logger.error(f"Anthropic error: {e}"); raise

    async def generate_with_tools(
        self, system_prompt: str, user_prompt: str,
        tools: list[ToolDefinition] | None = None,
        temperature: float | None = None, max_tokens: int | None = None,
    ) -> tuple[str, list[ToolCall]]:
        """Anthropic-native tool use support."""
        temp = temperature if temperature is not None else self.config.temperature
        max_tok = max_tokens if max_tokens is not None else self.config.max_tokens
        if not tools:
            text = await self.generate(system_prompt, user_prompt, temperature=temp, max_tokens=max_tok)
            return text, []

        payload = {
            "model": self.model,
            "system": [{"type": "text", "text": system_prompt,
                        "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": user_prompt}],
            "temperature": temp, "max_tokens": max_tok,
            "tools": [t["function"] for t in tools if t.get("type") == "function"],
        }
        if self.config.top_p != 1.0:
            payload["top_p"] = self.config.top_p
        if self.config.stop:
            payload["stop_sequences"] = self.config.stop
        try:
            resp = await self.client.post(f"{self.config.base_url.rstrip('/')}/messages", json=payload)
            resp.raise_for_status()
            data = resp.json()
            content = ""
            tool_calls: list[ToolCall] = []
            for block in data.get("content", []):
                if block.get("type") == "text":
                    content += block.get("text", "")
                elif block.get("type") == "tool_use":
                    tool_calls.append({
                        "id": block.get("id", ""),
                        "type": "function",
                        "function": {"name": block.get("name", ""), "arguments": json.dumps(block.get("input", {}))},
                    })
            _record_usage(self.model, data, system_prompt, user_prompt, content or "", self.config)
            return content or "(tool call)", tool_calls
        except Exception as e:
            logger.error(f"Anthropic error: {e}")
            raise

    async def check_connection(self) -> bool:
        try:
            resp = await self.client.post(
                f"{self.config.base_url.rstrip('/')}/messages",
                json={"model": self.model, "messages": [{"role": "user", "content": "test"}], "max_tokens": 1},
            )
            return resp.status_code in (200, 400, 401, 403)
        except Exception: return False

    async def list_models(self) -> list[str]:
        return ["claude-3-5-sonnet-20241022", "claude-3-5-haiku-20241022",
                "claude-3-opus-20240229", "claude-3-sonnet-20240229", "claude-3-haiku-20240307"]

    # ─── Batch API (Anthropic Message Batches) ────────────────
    def supports_batch(self) -> bool:
        return True
    async def submit_batch(self, requests: list[dict]) -> str:
        """Submit a batch of requests to Anthropic Message Batches API.
        requests: list of {"custom_id": str, "params": {model, messages, system, max_tokens, temperature}}
        Returns batch_id.
        """
        payload = {"requests": requests}
        try:
            resp = await self.client.post(
                f"{self.config.base_url.rstrip('/')}/messages/batches",
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
            batch_id = data.get("id", "")
            logger.info(f"Anthropic batch submitted: {batch_id}")
            return batch_id
        except Exception as e:
            logger.error(f"Anthropic batch submit failed: {e}")
            raise
    async def poll_batch(self, batch_id: str) -> dict:
        """Poll Anthropic batch status.
        Returns dict with keys: status, results (list of {custom_id, output, error}), raw.
        """
        try:
            resp = await self.client.get(
                f"{self.config.base_url.rstrip('/')}/messages/batches/{batch_id}",
            )
            resp.raise_for_status()
            data = resp.json()
            status = data.get("processing_status", "unknown")
            result = {
                "status": status,
                "results": None,
                "raw": data,
            }
            if status == "ended":
                # Fetch results
                results_resp = await self.client.get(
                    f"{self.config.base_url.rstrip('/')}/messages/batches/{batch_id}/results",
                )
                results_resp.raise_for_status()
                # Results are JSON lines (ndjson)
                lines = results_resp.text.strip().split("\n")
                results = []
                for line in lines:
                    if not line.strip():
                        continue
                    entry = json.loads(line)
                    custom_id = entry.get("custom_id", "")
                    res = entry.get("result", {})
                    msg_type = res.get("type", "")
                    if msg_type == "succeeded":
                        msg = res.get("message", {})
                        blocks = msg.get("content", [])
                        text = "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text")
                        results.append({"custom_id": custom_id, "output": text, "error": None})
                    elif msg_type == "errored":
                        error_info = res.get("error", {})
                        err_msg = error_info.get("message", "unknown error")
                        results.append({"custom_id": custom_id, "output": None, "error": err_msg})
                    else:
                        results.append({"custom_id": custom_id, "output": None, "error": f"type={msg_type}"})
                result["results"] = results
            return result
        except Exception as e:
            logger.error(f"Anthropic batch poll failed: {e}")
            raise
    async def close(self):
        if self._client: await self._client.aclose(); self._client = None


# ─── llama.cpp Built-in ──────────────────────────────────────

class LlamaCppProvider(AiProvider):
    def __init__(self, config: RoleConfig):
        self.config = config; self._llm = None

    @property
    def model(self) -> str: return self.config.model

    def _get_llm(self):
        if self._llm is None:
            if not self.config.gguf_path:
                raise ValueError("gguf_path required for llamacpp")
            from llama_cpp import Llama
            logger.info(f"Loading GGUF: {self.config.gguf_path}")
            n_ctx = self.config.n_ctx or 4096
            n_threads = self.config.n_threads or None  # 0 → None = auto
            n_gpu_layers = self.config.n_gpu_layers
            self._llm = Llama(
                model_path=self.config.gguf_path,
                n_ctx=n_ctx,
                n_threads=n_threads,
                n_gpu_layers=n_gpu_layers,
                verbose=False,
            )
            logger.info(f"GGUF loaded (n_ctx={n_ctx}, n_gpu_layers={n_gpu_layers}, threads={n_threads})")
        return self._llm

    async def generate(self, system_prompt: str, user_prompt: str,
                       temperature: float | None = None, max_tokens: int | None = None,
                       **kwargs) -> str:
        import asyncio
        temp = temperature if temperature is not None else self.config.temperature
        max_tok = max_tokens if max_tokens is not None else self.config.max_tokens
        llm = self._get_llm()
        loop = asyncio.get_event_loop()

        # Build sampling kwargs for llama.cpp
        sampling = {}
        if temp != 1.0:
            sampling["temperature"] = temp
        if self.config.top_p != 1.0:
            sampling["top_p"] = self.config.top_p
        if self.config.top_k > 0:
            sampling["top_k"] = self.config.top_k
        if self.config.repeat_penalty != 1.1:
            sampling["repeat_penalty"] = self.config.repeat_penalty
        if self.config.min_p > 0.0:
            sampling["min_p"] = self.config.min_p
        if self.config.seed >= 0:
            sampling["seed"] = self.config.seed
        if self.config.stop:
            sampling["stop"] = self.config.stop

        def _gen():
            r = llm.create_chat_completion(messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ], max_tokens=max_tok, **sampling)
            return r  # return full response for usage tracking
        result = await loop.run_in_executor(None, _gen)
        text = result["choices"][0]["message"]["content"]
        _record_usage(self.model, result, system_prompt, user_prompt, text, self.config)
        return text


    async def generate_with_tools(
        self, system_prompt: str, user_prompt: str,
        tools: list[ToolDefinition] | None = None,
        temperature: float | None = None, max_tokens: int | None = None,
    ) -> tuple[str, list[ToolCall]]:
        """llama.cpp tool calling (via create_chat_completion)."""
        temp = temperature if temperature is not None else self.config.temperature
        max_tok = max_tokens if max_tokens is not None else self.config.max_tokens
        if not tools:
            text = await self.generate(system_prompt, user_prompt, temperature=temp, max_tokens=max_tok)
            return text, []
        import asyncio
        llm = self._get_llm()
        loop = asyncio.get_event_loop()

        sampling = {}
        if temp != 1.0:
            sampling["temperature"] = temp
        if self.config.top_p != 1.0:
            sampling["top_p"] = self.config.top_p
        if self.config.top_k > 0:
            sampling["top_k"] = self.config.top_k
        if self.config.repeat_penalty != 1.1:
            sampling["repeat_penalty"] = self.config.repeat_penalty
        if self.config.min_p > 0.0:
            sampling["min_p"] = self.config.min_p
        if self.config.seed >= 0:
            sampling["seed"] = self.config.seed
        if self.config.stop:
            sampling["stop"] = self.config.stop

        def _gen():
            r = llm.create_chat_completion(messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ], max_tokens=max_tok,
               tools=[t.get("function", {}) for t in tools if t.get("type") == "function"],
               **sampling)
            msg = r["choices"][0]["message"]
            content = msg.get("content", "") or ""
            raw_calls = msg.get("tool_calls") or []
            return r, content, [
                {"id": tc["id"], "type": "function",
                 "function": {"name": tc["function"]["name"], "arguments": tc["function"]["arguments"]}}
                for tc in raw_calls
            ]
        r, content, tool_calls = await loop.run_in_executor(None, _gen)
        _record_usage(self.model, r, system_prompt, user_prompt, content or "", self.config)
        return content, tool_calls
    async def check_connection(self) -> bool:
        if not self.config.gguf_path: return False
        from pathlib import Path; return Path(self.config.gguf_path).exists()

    async def list_models(self) -> list[str]:
        return [self.config.gguf_path] if self.config.gguf_path else []

    async def close(self):
        if self._llm: del self._llm; self._llm = None


# ─── Factory ──────────────────────────────────────────────────

NATIVE_PROVIDERS = {"anthropic": AnthropicProvider, "llamacpp": LlamaCppProvider}

def create_provider_from_role(role_config: RoleConfig) -> AiProvider:
    cls = NATIVE_PROVIDERS.get(role_config.provider, OpenAICompatibleProvider)
    return cls(role_config)

def create_provider(config: AiConfig) -> AiProvider:
    """Backward-compat: create from shared config."""
    rc = config.get_role_config("director")
    return create_provider_from_role(rc)

OllamaProvider = OpenAICompatibleProvider
OpenAiProvider = OpenAICompatibleProvider
