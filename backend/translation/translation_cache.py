"""
Translation Cache - caches translation results with version tagging.

Cache invalidation strategy: optimistic versioning (stale OK).
If cache version != current version → stale → re-translate.

Cache location: project/cache/translation/{source_hash}.json

Flow:
  translate(chunk)
    → cache.get(chunk) → if stale return None
    → cache miss → translate → cache.set(result)
    → return result
"""

import hashlib
import json
import logging
import re
from pathlib import Path
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger("novelflow.translation.cache")

# Standalone numbers (integers, decimals, comma-grouped numbers) for Fuzzy TM
_NUM_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_])(\d+(?:[.,]\d+)*)(?![A-Za-z0-9_])")


def normalize_numeric_template(text: str) -> tuple[str, list[str]]:
    """Replace 1..4 standalone numbers with `⟪N0⟫`, `⟪N1⟫`, ... for 0-cost Fuzzy TM.

    Only activates when the string has 1..4 numeric tokens AND at least 6 non-numeric
    characters so bare numbers/chapter indices are never over-generalized.
    """
    if not text or len(text) > 300:
        return "", []
    nums = _NUM_TOKEN_RE.findall(text)
    if not (1 <= len(nums) <= 4):
        return "", []
    non_num = _NUM_TOKEN_RE.sub("", text).strip()
    if len(non_num) < 6:
        return "", []
    idx = 0

    def _repl(_m: re.Match) -> str:
        nonlocal idx
        tok = f"⟪N{idx}⟫"
        idx += 1
        return tok

    return _NUM_TOKEN_RE.sub(_repl, text), nums


def _apply_numeric_template(template_translation: str, nums: list[str]) -> Optional[str]:
    out = template_translation
    for i, val in enumerate(nums):
        tok = f"⟪N{i}⟫"
        if tok not in out:
            return None
        out = out.replace(tok, val, 1)
    return out


class TranslationCache:
    """
    Translation cache with version-tagged invalidation.

    Cache entry:
    {
      "source_hash": "abc123",
      "source_text": "...", (first 100 chars for debug)
      "translation": "...",
      "dictionary_version": 7,
      "wiki_version": 3,
      "style_version": 2,
      "created_at": "2026-05-31T...",
      "chunk_id": "chunk_0042_abc123"
    }

    Stale detection:
    - If any version mismatch → cache miss → re-translate
    - No complex invalidation - stale cache just gets overwritten
    """

    def __init__(self, project_root: Path):
        self.project_root = project_root
        self.cache_dir = project_root / "knowledge" / "cache" / "translation"
        self._memory_cache: dict[str, dict] = {}  # in-memory for same-session hits

    # ─── Cache Read/Write ──────────────────────────────────────

    def get(
        self,
        chunk_text: str,
        dictionary_version: int,
        wiki_version: int,
        style_version: int,
        prompt_fingerprint: str = "",
    ) -> Optional[str]:
        """
        Check cache for a valid translation.

        Returns translation string if cache hit and not stale.
        Returns None if cache miss or stale.

        prompt_fingerprint captures the static translator system prompt
        (genre/source_lang/style/template). A mismatch is treated as stale so
        prompt improvements actually re-translate instead of serving old output.
        """
        source_hash = self._hash_source(chunk_text)

        # Check in-memory cache first (same session)
        cache_key = f"{source_hash}_v{dictionary_version}_{wiki_version}_{style_version}_{prompt_fingerprint}"
        if cache_key in self._memory_cache:
            logger.debug(f"Cache hit (memory): {source_hash[:12]}")
            return self._memory_cache[cache_key]["translation"]

        # Check disk cache
        cache_path = self.cache_dir / f"{source_hash}.json"
        if not cache_path.exists():
            # 2B: Numeric-normalized Fuzzy TM fallback (0-cost hit for repeated UI/RPG strings)
            tmpl, nums = normalize_numeric_template(chunk_text)
            if tmpl and nums:
                tmpl_hash = self._hash_source(f"__numtm__:{tmpl}")
                tmpl_key = f"{tmpl_hash}_v{dictionary_version}_{wiki_version}_{style_version}_{prompt_fingerprint}"
                tmpl_entry = self._memory_cache.get(tmpl_key)
                if tmpl_entry is None:
                    tmpl_path = self.cache_dir / f"{tmpl_hash}.json"
                    if tmpl_path.exists():
                        try:
                            cand = json.loads(tmpl_path.read_text(encoding="utf-8"))
                            if (
                                cand.get("dictionary_version") == dictionary_version
                                and cand.get("wiki_version") == wiki_version
                                and cand.get("style_version") == style_version
                                and (not prompt_fingerprint or cand.get("prompt_fingerprint", "") == prompt_fingerprint)
                            ):
                                tmpl_entry = cand
                                self._memory_cache[tmpl_key] = cand
                        except (json.JSONDecodeError, OSError):
                            tmpl_entry = None
                if tmpl_entry and tmpl_entry.get("translation"):
                    reconstructed = _apply_numeric_template(tmpl_entry["translation"], nums)
                    if reconstructed:
                        logger.debug(f"Fuzzy TM hit (numeric): {tmpl_hash[:12]}")
                        return reconstructed
            return None

        try:
            entry = json.loads(cache_path.read_text(encoding="utf-8"))

            # Check version mismatch → stale
            if entry.get("dictionary_version") != dictionary_version:
                logger.debug(f"Cache stale (dict): {source_hash[:12]}, expected {dictionary_version}, got {entry.get('dictionary_version')}")
                return None
            if entry.get("wiki_version") != wiki_version:
                logger.debug(f"Cache stale (wiki): {source_hash[:12]}")
                return None
            if entry.get("style_version") != style_version:
                logger.debug(f"Cache stale (style): {source_hash[:12]}")
                return None
            # Empty fingerprint = caller opted out of the check (back-compat).
            if prompt_fingerprint and entry.get("prompt_fingerprint", "") != prompt_fingerprint:
                logger.debug(f"Cache stale (prompt): {source_hash[:12]}")
                return None

            # Valid hit
            logger.debug(f"Cache hit (disk): {source_hash[:12]}")
            self._memory_cache[cache_key] = entry
            return entry["translation"]

        except (json.JSONDecodeError, OSError) as e:
            logger.warning(f"Cache read error: {e}")
            return None

    def set(
        self,
        chunk_text: str,
        translation: str,
        dictionary_version: int,
        wiki_version: int,
        style_version: int,
        chunk_id: str = "",
        prompt_fingerprint: str = "",
    ) -> str:
        """
        Cache a translation result.
        Returns the source hash.
        """
        source_hash = self._hash_source(chunk_text)

        entry = {
            "source_hash": source_hash,
            "source_text": chunk_text[:100],  # first 100 chars for debugging
            "translation": translation,
            "dictionary_version": dictionary_version,
            "wiki_version": wiki_version,
            "style_version": style_version,
            "prompt_fingerprint": prompt_fingerprint,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "chunk_id": chunk_id,
        }

        self.cache_dir.mkdir(parents=True, exist_ok=True)
        cache_path = self.cache_dir / f"{source_hash}.json"
        cache_path.write_text(json.dumps(entry, ensure_ascii=False, indent=2), encoding="utf-8")

        # Also update memory cache
        cache_key = f"{source_hash}_v{dictionary_version}_{wiki_version}_{style_version}_{prompt_fingerprint}"
        self._memory_cache[cache_key] = entry

        # 2B: Store numeric-normalized Fuzzy TM template if source & translation share the exact same numbers
        tmpl_src, src_nums = normalize_numeric_template(chunk_text)
        if tmpl_src and src_nums:
            tr_nums = _NUM_TOKEN_RE.findall(translation)
            if tr_nums == src_nums:
                tmpl_tr, _ = normalize_numeric_template(translation)
                if tmpl_tr and all(f"⟪N{i}⟫" in tmpl_tr for i in range(len(src_nums))):
                    tmpl_hash = self._hash_source(f"__numtm__:{tmpl_src}")
                    tmpl_entry = {
                        **entry,
                        "source_hash": tmpl_hash,
                        "source_text": tmpl_src[:100],
                        "translation": tmpl_tr,
                    }
                    (self.cache_dir / f"{tmpl_hash}.json").write_text(
                        json.dumps(tmpl_entry, ensure_ascii=False, indent=2), encoding="utf-8"
                    )
                    tmpl_key = f"{tmpl_hash}_v{dictionary_version}_{wiki_version}_{style_version}_{prompt_fingerprint}"
                    self._memory_cache[tmpl_key] = tmpl_entry

        logger.debug(f"Cache set: {source_hash[:12]} ({len(translation)} chars)")
        return source_hash

    def invalidate_for_term(self, term: str):
        """
        Invalidate cache entries containing a specific term.
        Called when a dictionary entry is updated.
        """
        invalidated = 0
        if not self.cache_dir.exists():
            return 0

        term_lower = term.lower()
        for cache_file in self.cache_dir.glob("*.json"):
            try:
                entry = json.loads(cache_file.read_text(encoding="utf-8"))
                source_text = entry.get("source_text", "").lower()
                if term_lower in source_text:
                    cache_file.unlink()
                    invalidated += 1
            except (json.JSONDecodeError, OSError):
                continue

        # Also purge in-memory entries for the same term — otherwise a
        # same-session re-translate (e.g. the pipelined consistency fix) would
        # still hit the stale memory cache and silently re-break the term.
        # Runs even when no disk entry was deleted (disk may already be clean).
        for key in [k for k in self._memory_cache
                    if term_lower in (self._memory_cache[k].get("source_text", "").lower())]:
            del self._memory_cache[key]

        if invalidated:
            logger.info(f"Cache invalidated: {invalidated} entries for term '{term}'")
        return invalidated

    def clear_all(self):
        """Clear all translation cache."""
        count = 0
        if self.cache_dir.exists():
            for cache_file in self.cache_dir.glob("*.json"):
                cache_file.unlink()
                count += 1
        self._memory_cache.clear()
        logger.info(f"Cache cleared: {count} entries removed")
        return count

    def get_stats(self) -> dict:
        """Get cache statistics."""
        if not self.cache_dir.exists():
            return {"total_entries": 0, "total_size_kb": 0}

        entries = list(self.cache_dir.glob("*.json"))
        total_size = sum(f.stat().st_size for f in entries)

        return {
            "total_entries": len(entries),
            "total_size_kb": round(total_size / 1024, 1),
        }

    # ─── Helpers ─────────────────────────────────────────────

    @staticmethod
    def _hash_source(text: str) -> str:
        """Create a hash of source text for cache key."""
        return hashlib.md5(text.encode("utf-8")).hexdigest()[:24]

    def get_cache_key_for_chunk(
        self,
        chunk_text: str,
        versions: dict[str, int],
    ) -> str:
        """Generate a cache key for a chunk with given versions."""
        source_hash = self._hash_source(chunk_text)
        return f"{source_hash}_v{versions.get('dictionary', 0)}_{versions.get('wiki', 0)}_{versions.get('style', 0)}"