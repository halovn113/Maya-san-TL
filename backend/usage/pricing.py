"""
Pricing table & cost estimation for Usage & Cost tracking.

PRICING: $/1M tokens per model (input, output, cache_hit).
_cost() matches model names roughly (substring) — unknown models → $0.
Users can override rates via /usage/pricing. Local providers always $0.
"""

import json
import logging
import re
import time
from pathlib import Path
from typing import Optional

logger = logging.getLogger("novelflow.usage.pricing")

PRICING: dict[str, dict[str, float]] = {
    # DeepSeek — official api.deepseek.com pricing ($/1M; cache = cache-hit input)
    "deepseek-v4-flash":      {"in": 0.14,  "out": 0.28, "cache": 0.0028},
    "deepseek-v4-pro":        {"in": 0.435, "out": 0.87, "cache": 0.003625},
    "deepseek-chat":          {"in": 0.27,  "out": 1.10, "cache": 0.07},
    "deepseek-v3":            {"in": 0.27,  "out": 1.10, "cache": 0.07},
    "deepseek-r1":            {"in": 0.55,  "out": 2.19, "cache": 0.14},
    # OpenAI
    "gpt-4o-mini":            {"in": 0.15,  "out": 0.60, "cache": 0.075},
    "gpt-4o":                 {"in": 2.50,  "out": 10.0, "cache": 1.25},
    "gpt-4-turbo":            {"in": 10.0,  "out": 30.0, "cache": 0.0},
    "gpt-3.5-turbo":          {"in": 0.50,  "out": 1.50, "cache": 0.0},
    # Anthropic
    "claude-3-5-sonnet":      {"in": 3.0,   "out": 15.0, "cache": 0.30},
    "claude-3-haiku":         {"in": 0.25,  "out": 1.25, "cache": 0.03},
    "claude-3-opus":          {"in": 15.0,  "out": 75.0, "cache": 1.50},
    # Gemini
    "gemini-2.0-flash":       {"in": 0.10,  "out": 0.40, "cache": 0.025},
    "gemini-2.0-pro":         {"in": 2.0,   "out": 8.0,  "cache": 0.50},
    "gemini-1.5-pro":         {"in": 3.50,  "out": 10.5, "cache": 0.0},
    # Groq
    "groq-llama-3.3-70b":     {"in": 0.59,  "out": 0.79, "cache": 0.0},
    "groq-llama-3.1-8b":     {"in": 0.05,  "out": 0.08, "cache": 0.0},
    "groq-mixtral-8x7b":     {"in": 0.24,  "out": 0.24, "cache": 0.0},
    # Local
    "_local":                 {"in": 0.0,   "out": 0.0,  "cache": 0.0},
}

# Allow user overrides merged on top (loaded from global config or data/pricing_overrides.json)
_user_overrides: dict[str, dict[str, float]] = {}


def set_user_overrides(overrides: dict[str, dict[str, float]]) -> None:
    """Replace user pricing overrides (from /usage/pricing PUT)."""
    global _user_overrides
    _user_overrides = {k: v.copy() for k, v in overrides.items()}
    _lookup_cache.clear()


def get_user_overrides() -> dict[str, dict[str, float]]:
    """Return current user pricing overrides."""
    return {k: v.copy() for k, v in _user_overrides.items()}


# ─── Fetched pricing (auto, from LiteLLM's community price table) ────────────
# So we don't hand-maintain a list: download a big model→price JSON, cache it,
# and slot it between user overrides and the bundled fallback table.

# LiteLLM maintains this freely; ~hundreds of models, updated frequently.
_LITELLM_URL = "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"
_CACHE_PATH = Path("data/pricing_cache.json")
_CACHE_MAX_AGE = 7 * 24 * 3600  # refresh weekly

_fetched_prices: dict[str, dict[str, float]] = {}
_fetched_loaded = False
# Memoize model→key resolution (the candidate table is large; this is hit once
# per event during summary/history recompute). Cleared when any table changes.
_lookup_cache: dict[str, Optional[str]] = {}


def _ensure_fetched_loaded() -> None:
    """Lazily load the cached fetched price table from disk (once)."""
    global _fetched_loaded
    if _fetched_loaded:
        return
    _fetched_loaded = True
    try:
        if _CACHE_PATH.exists():
            raw = json.loads(_CACHE_PATH.read_text(encoding="utf-8"))
            _fetched_prices.update(raw.get("models", {}))
            _lookup_cache.clear()
            logger.info("Loaded %d fetched model prices from cache", len(_fetched_prices))
    except Exception:
        logger.warning("Failed to load pricing cache", exc_info=True)


def _parse_litellm(data: dict) -> dict[str, dict[str, float]]:
    """Convert LiteLLM's per-token table into our $/1M {in,out,cache} shape.

    Indexes each model under its full name AND its provider-stripped name
    (e.g. 'deepseek/deepseek-chat' → also 'deepseek-chat') for easier matching.
    """
    out: dict[str, dict[str, float]] = {}
    for name, info in data.items():
        if not isinstance(info, dict):
            continue
        ic = info.get("input_cost_per_token")
        oc = info.get("output_cost_per_token")
        if ic is None and oc is None:
            continue
        cache_c = (info.get("cache_read_input_token_cost")
                   or info.get("cache_read_input_token_cost_above_128k_tokens") or 0)
        rate = {
            "in": round((ic or 0) * 1_000_000, 6),
            "out": round((oc or 0) * 1_000_000, 6),
            "cache": round((cache_c or 0) * 1_000_000, 6),
        }
        out[name] = rate
        if "/" in name:  # strip provider prefix
            short = name.split("/", 1)[1]
            out.setdefault(short, rate)
    return out


async def refresh_fetched_prices(force: bool = False) -> int:
    """Fetch the LiteLLM price table if the cache is stale. Returns model count.

    Network-failure safe: on any error keeps whatever is cached/bundled.
    """
    _ensure_fetched_loaded()
    try:
        fresh = (_CACHE_PATH.exists()
                 and (time.time() - _CACHE_PATH.stat().st_mtime) < _CACHE_MAX_AGE)
        if fresh and not force and _fetched_prices:
            return len(_fetched_prices)

        import httpx
        async with httpx.AsyncClient(timeout=20) as client:
            resp = await client.get(_LITELLM_URL)
            resp.raise_for_status()
            data = resp.json()

        parsed = _parse_litellm(data)
        if not parsed:
            return len(_fetched_prices)

        _fetched_prices.clear()
        _fetched_prices.update(parsed)
        _lookup_cache.clear()
        _CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        _CACHE_PATH.write_text(
            json.dumps({"fetched_at": time.time(), "models": parsed}, ensure_ascii=False),
            encoding="utf-8",
        )
        logger.info("Refreshed %d model prices from LiteLLM", len(parsed))
        return len(parsed)
    except Exception:
        logger.warning("Pricing refresh failed (keeping cache/bundle)", exc_info=True)
        return len(_fetched_prices)


def _lookup_model(model: str) -> Optional[str]:
    """Find the closest pricing key for a model name.

    Exact match first, then substring (case-insensitive).
    Returns the PRICING key or None.
    """
    _ensure_fetched_loaded()
    if model in _lookup_cache:
        return _lookup_cache[model]
    result = _resolve_model(model)
    _lookup_cache[model] = result
    return result


def _resolve_model(model: str) -> Optional[str]:
    # Exact match (override > fetched > bundle)
    if model in _user_overrides or model in _fetched_prices or model in PRICING:
        return model

    ml = model.lower()
    # Substring match ONLY against the curated tables (overrides + bundled
    # PRICING). The fetched LiteLLM table (~3.7k keys) is used for EXACT matches
    # only — its many regional/gateway aliases (e.g. "apac.anthropic.claude-…-v2:0",
    # "openrouter/…") carry markup and would mis-match under substring.
    candidates = set(_user_overrides) | set(PRICING)
    for key in sorted(candidates, key=len, reverse=True):
        if key == "_local":
            continue
        if key.lower() in ml or ml in key.lower():
            return key
    # Local GGUF — detect by path extension
    if ".gguf" in ml or "gguf" in ml or "llama.cpp" in ml:
        return "_local"

    # Family fallback — an unknown variant of a known CLOUD provider family
    # (e.g. "deepseek-v4-flash") gets a representative model's rates so cost
    # isn't silently $0. Approximate; user can override. Only cloud families
    # here — NOT llama/qwen/gemma/mistral (those are usually local → $0).
    FAMILY_FALLBACK = (
        ("deepseek", "deepseek-chat"),
        ("gpt-4o", "gpt-4o"),
        ("gpt-4", "gpt-4-turbo"),
        ("gpt-3.5", "gpt-3.5-turbo"),
        ("gpt", "gpt-4o-mini"),
        ("claude-3-5", "claude-3-5-sonnet"),
        ("claude-3.5", "claude-3-5-sonnet"),
        ("claude-3-opus", "claude-3-opus"),
        ("claude", "claude-3-haiku"),
        ("gemini-2", "gemini-2.0-flash"),
        ("gemini", "gemini-1.5-pro"),
    )
    for fam, fallback in FAMILY_FALLBACK:
        if fam in ml and (fallback in PRICING or fallback in _user_overrides or fallback in _fetched_prices):
            return fallback
    return None


def pricing_status(model: str) -> str:
    """Describe the rate used; a family fallback is not an exact price."""
    key = _lookup_model(model)
    if key is None:
        return "unknown"
    if model in _user_overrides:
        return "configured"
    if key == model:
        return "exact"
    return "fallback"


def cost(model: str, input_tokens: int, output_tokens: int, cache_tokens: int = 0) -> float:
    """Estimate cost in USD for a model call.

    Model names are matched approximately. Unknown models → $0.
    """
    key = _lookup_model(model)
    if key is None:
        return 0.0

    # Rate priority: user override > fetched (LiteLLM) > bundled fallback
    rates = (_user_overrides.get(key) or _fetched_prices.get(key)
             or PRICING.get(key, {"in": 0, "out": 0, "cache": 0}))
    in_cost = (input_tokens / 1_000_000) * rates.get("in", 0)
    out_cost = (output_tokens / 1_000_000) * rates.get("out", 0)
    cache_cost = (cache_tokens / 1_000_000) * rates.get("cache", 0)
    return round(in_cost + out_cost + cache_cost, 6)


def estimate_tokens(text: str) -> int:
    """Rough token estimate: ~4 chars per token for English, ~2 for CJK.

    Returns floor integer.
    """
    if not text:
        return 0
    cjk = sum(1 for c in text if '\u4e00' <= c <= '\u9fff' or '\u3040' <= c <= '\u30ff'
              or '\uac00' <= c <= '\ud7af')
    non_cjk = len(text) - cjk
    return max(1, (non_cjk // 4) + (cjk // 2))
