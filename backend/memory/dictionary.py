"""
Dictionary Manager - manages term translations.

Structure:
- knowledge/dictionary/entries.json  (all entries)
- knowledge/dictionary/_meta.json     (version, stats)

Entry format:
{
  "id": "term_001",
  "source": "goblin",
  "target": "yêu tinh",
  "locked": false,
  "context": "common monster in fantasy",
  "category": "monster",
  "added_at": "2026-05-31T...",
  "source_chunk": "chunk_abc123"
}
"""

import json
import logging
import re
import unicodedata
import uuid
from pathlib import Path
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger("novelflow.knowledge.dictionary")

_LATIN_TERM_RE = re.compile(r"^[A-Za-zÀ-ỹ0-9'’\- ]+$")
_HANGUL_RE = re.compile(r"[\uac00-\ud7af]")
_KO_PARTICLES = r"(?:은|는|이|가|을|를|의|에게|에서|으로|로|와|과|도|만|부터|까지)?"


def _norm_lookup(s: str) -> str:
    """NFKC + unify CJK/Western middle dots for consistent multilingual matching."""
    return unicodedata.normalize("NFKC", s).replace("・", "·").replace("•", "·").lower()


def _count_term_matches(term: str, norm_text: str) -> int:
    """Multilingual match count: Latin plural/possessive, Korean particles, CJK substring."""
    norm_term = _norm_lookup(term).strip()
    if not norm_term:
        return 0
    if _LATIN_TERM_RE.match(norm_term):
        esc = re.escape(norm_term)
        # Support plural (-s/-es/-ies) and possessive ('s/’s) variants for Latin-script terms
        if norm_term.endswith("y") and len(norm_term) > 2:
            stem = re.escape(norm_term[:-1])
            pat = rf"(?<!\w)(?:{esc}(?:s|'s|’s)?|{stem}ies)(?!\w)"
        else:
            pat = rf"(?<!\w){esc}(?:es|s|'s|’s|s'|s’)?(?!\w)"
        return len(re.findall(pat, norm_text))
    if _HANGUL_RE.search(norm_term):
        pat = rf"{re.escape(norm_term)}{_KO_PARTICLES}"
        return len(re.findall(pat, norm_text))
    # CJK (zh/ja) and other scripts: direct normalized substring match
    return norm_text.count(norm_term)


class DictionaryManager:
    """
    Manages dictionary entries for a project.

    Provides:
    - add_entry, update_entry, delete_entry
    - lookup_terms(text) - find terms in text
    - get_all() - all entries
    - import_from_bootstrap() - initial entries from bootstrap
    """

    def __init__(self, project_root: Path, target_lang: str | None = None):
        self.target_lang = target_lang
        self.project_root = project_root
        self.dict_dir = project_root / "knowledge" / "dictionary"
        self.entries_file = self.dict_dir / "entries.json"
        self.meta_file = self.dict_dir / "_meta.json"
        self._entries: dict[str, dict] | None = None
        self._meta: dict | None = None

    def _legacy_target(self) -> str:
        if self._meta is not None and "legacy_target_lang" in self._meta:
            return self._meta["legacy_target_lang"]
        try:
            config = json.loads((self.project_root / "config.json").read_text(encoding="utf-8"))
            return config.get("target_lang", "")
        except (ValueError, OSError):
            return ""

    def bind_legacy_target(self, target_lang: str):
        """Pin legacy entries before the project changes its target language."""
        self._ensure_loaded()
        if "legacy_target_lang" not in self._meta:
            self._meta["legacy_target_lang"] = target_lang
            self._save()

    def _in_scope(self, entry: dict) -> bool:
        return self.target_lang is None or entry.get("target_lang", self._legacy_target()) == self.target_lang

    # ─── Read ──────────────────────────────────────────────────

    def get_all(self) -> dict[str, dict]:
        """Get all dictionary entries as dict."""
        self._ensure_loaded()
        return {key: entry for key, entry in self._entries.items() if self._in_scope(entry)}

    def get_locked(self) -> dict[str, dict]:
        """Get only locked entries (for consistency check)."""
        self._ensure_loaded()
        return {k: v for k, v in self.get_all().items() if v.get("locked", False)}

    def get_category(self, category: str) -> list[dict]:
        """Get entries in a category."""
        self._ensure_loaded()
        return [v for v in self.get_all().values() if v.get("category") == category]

    def lookup_terms(self, text: str, max_results: int = 20) -> list[dict]:
        """
        Find dictionary terms appearing in text (multilingual: Latin plural/possessive,
        Korean particles, CJK NFKC substring). Sorted by frequency (most mentioned first).
        """
        self._ensure_loaded()
        norm_text = _norm_lookup(text)
        scored: list[tuple[int, dict]] = []

        for entry in self.get_all().values():
            source = entry.get("source", "")
            cnt = _count_term_matches(source, norm_text)
            if cnt > 0:
                scored.append((cnt, entry))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [entry for _, entry in scored[:max_results]]

    def find_term(self, source_term: str) -> dict | None:
        """Find exact term by source text."""
        self._ensure_loaded()
        source_lower = source_term.lower()
        for entry in self.get_all().values():
            if entry.get("source", "").lower() == source_lower:
                return entry
        return None

    # ─── Write ─────────────────────────────────────────────────

    def add_entry(
        self,
        source: str,
        target: str,
        category: str = "general",
        context: str = "",
        locked: bool = False,
        source_chunk: str = "",
        origin: str = "",
        confidence: str = "",
        extra: dict | None = None,
    ) -> dict:
        """
        Add a new dictionary entry.

        origin: provenance of the entry — "curated" | "ai_bootstrap" | "ai_delta" | "learning" | "user".
                (Note: named `origin`, not `source`, because `source` is the source term.)
        confidence: "high" | "medium" | "low" — used later by the Director console to decide
                what to surface for confirmation vs trust silently.
        extra: optional extra fields merged into the entry (e.g. scope_lang/scope_genre tags
                set by the Learning module).
        """
        self._ensure_loaded()

        # Check if term already exists
        existing = self.find_term(source)
        if existing:
            if existing.get("locked"):
                return existing
            logger.warning(f"Term '{source}' already exists, updating instead")
            return self.update_entry(existing["id"], target=target, context=context)

        entry_id = f"term_{uuid.uuid4().hex[:12]}"
        now = datetime.now(timezone.utc).isoformat()

        entry = {
            "id": entry_id,
            "source": source,
            "target": target,
            "locked": locked,
            "context": context,
            "category": category,
            "origin": origin,
            "confidence": confidence,
            "added_at": now,
            "updated_at": now,
            "source_chunk": source_chunk,
            "target_lang": self.target_lang or self._legacy_target(),
        }
        if extra:
            entry.update(extra)

        self._entries[entry_id] = entry
        self._save()
        logger.debug(f"Dictionary: added '{source}' → '{target}'")
        return entry

    def update_entry(
        self,
        entry_id: str,
        target: str | None = None,
        context: str | None = None,
        locked: bool | None = None,
        origin: str | None = None,
        confidence: str | None = None,
        source: str | None = None,
        category: str | None = None,
    ) -> dict | None:
        """Update an existing entry."""
        self._ensure_loaded()
        if entry_id not in self._entries:
            return None

        entry = self._entries[entry_id]
        if target is not None:
            entry["target"] = target
        if context is not None:
            entry["context"] = context
        if locked is not None:
            entry["locked"] = locked
        if origin is not None:
            entry["origin"] = origin
        if confidence is not None:
            entry["confidence"] = confidence
        if source is not None:
            entry["source"] = source
        if category is not None:
            entry["category"] = category
        entry["updated_at"] = datetime.now(timezone.utc).isoformat()

        self._save()
        return entry

    def restore_entry(self, entry: dict) -> dict:
        """Re-insert a previously-removed entry verbatim (used by console undo)."""
        self._ensure_loaded()
        eid = entry.get("id") or f"term_{uuid.uuid4().hex[:12]}"
        entry["id"] = eid
        self._entries[eid] = entry
        self._save()
        return entry

    def delete_entry(self, entry_id: str) -> bool:
        """Delete an entry."""
        self._ensure_loaded()
        if entry_id in self._entries:
            del self._entries[entry_id]
            self._save()
            return True
        return False

    def lock_entry(self, entry_id: str, locked: bool = True) -> dict | None:
        """Lock/unlock an entry (prevents AI from modifying)."""
        return self.update_entry(entry_id, locked=locked)

    def batch_add(self, entries: list[dict]) -> int:
        """
        Add multiple entries at once (used by bootstrap).
        Returns count of entries added.
        """
        self._ensure_loaded()
        count = 0
        for entry_data in entries:
            source = entry_data.get("source", "")
            target = entry_data.get("target", "")
            if source and target and not self.find_term(source):
                self.add_entry(
                    source=source,
                    target=target,
                    category=entry_data.get("category", "general"),
                    context=entry_data.get("context", ""),
                    locked=entry_data.get("locked", False),
                    source_chunk=entry_data.get("source_chunk", ""),
                    origin=entry_data.get("origin", ""),
                    confidence=entry_data.get("confidence", ""),
                )
                count += 1
        return count

    # ─── Import/Export ──────────────────────────────────────────

    def import_markdown(self, markdown_text: str) -> int:
        """
        Import from markdown format (compatibility with v0.1).
        Format: - **term** → translation
        Returns count of entries imported.
        """
        self._ensure_loaded()
        count = 0

        for line in markdown_text.split("\n"):
            if line.strip().startswith("- **"):
                try:
                    # Extract term between **...**
                    parts = line.split("**")
                    if len(parts) >= 3:
                        source = parts[1]
                        rest = line.split("→")[-1].strip() if "→" in line else ""
                        if source and rest:
                            if not self.find_term(source):
                                self.add_entry(source=source, target=rest)
                                count += 1
                except Exception:
                    continue

        return count

    def export_markdown(self) -> str:
        """Export to markdown format for user viewing."""
        self._ensure_loaded()
        lines = ["# Dictionary\n"]

        # Group by category
        by_category: dict[str, list] = {}
        for entry in self.get_all().values():
            cat = entry.get("category", "general")
            by_category.setdefault(cat, []).append(entry)

        for category, entries in sorted(by_category.items()):
            lines.append(f"\n## {category.title()}")
            for entry in entries:
                locked_mark = " [LOCKED]" if entry.get("locked") else ""
                lines.append(f"- **{entry['source']}** → {entry['target']}{locked_mark}")

        return "\n".join(lines)

    # ─── Internal ─────────────────────────────────────────────

    def _ensure_loaded(self):
        """Load entries from disk if not cached."""
        if self._entries is not None:
            return

        if self.entries_file.exists():
            try:
                self._entries = json.loads(self.entries_file.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                self._entries = {}
        else:
            self._entries = {}

        if self.meta_file.exists():
            try:
                self._meta = json.loads(self.meta_file.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                self._meta = {}
        else:
            self._meta = {}

    def _save(self):
        """Persist entries and meta to disk."""
        self.dict_dir.mkdir(parents=True, exist_ok=True)
        self._meta.setdefault("legacy_target_lang", self._legacy_target())

        self.entries_file.write_text(
            json.dumps(self._entries, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        self._meta["entry_count"] = len(self._entries)
        self._meta["locked_count"] = sum(1 for e in self._entries.values() if e.get("locked"))
        self._meta["updated_at"] = datetime.now(timezone.utc).isoformat()

        self.meta_file.write_text(
            json.dumps(self._meta, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )