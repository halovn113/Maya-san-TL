"""
Summary Manager - manages scene/chapter/volume summaries.

Structure:
- knowledge/summary/scene/{scene_id}.json
- knowledge/summary/chapter/{chapter_id}.json
- knowledge/summary/volume/{volume_id}.json

Summary Pyramid:
  scene → chapter → volume → global

Each summary level feeds into the next.
"""

import hashlib
import json
import logging
from pathlib import Path
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger("novelflow.knowledge.summary")


class SummaryManager:
    """
    Manages summary pyramid: scene → chapter → volume → global.

    Provides:
    - add_scene(), add_chapter(), add_volume()
    - get_recent(n) - most recent summaries for context
    - get_chapter_context() - formatted context for translation
    """

    def __init__(self, project_root: Path):
        self.project_root = project_root
        self.summary_dir = project_root / "knowledge" / "summary"
        self._cache: dict[str, list[dict]] = {
            "scene": [],
            "chapter": [],
            "volume": [],
        }

    # ─── Read ──────────────────────────────────────────────────

    def get_recent(self, level: str = "chapter", count: int = 2) -> list[dict]:
        """
        Get most recent summaries at a level.
        Used for context injection during translation.
        """
        if level not in self._cache:
            return []
        # Other managers may have updated the files since this instance was created.
        self._load_level(level, force=True)
        summaries = self._cache.get(level, [])
        return summaries[-count:] if summaries else []

    def get_chapter_context(self, max_chars: int = 1500) -> str:
        """
        Get formatted chapter context for translation prompt.
        Returns most recent 1-2 chapter summaries, truncated.
        """
        recent = self.get_recent("chapter", 2)
        if not recent:
            return ""

        parts = []
        for summary in recent:
            text = summary.get("summary_text", summary.get("text", ""))
            chapter = summary.get("chapter_id", "unknown")
            parts.append(f"### Chapter {chapter}\n{text}")

        full = "\n\n".join(parts)
        if len(full) > max_chars:
            return full[:max_chars] + "..."
        return full

    def get_global_summary(self) -> str:
        """Get global story summary (bird-eye view)."""
        volumes = self.get_recent("volume", 1)
        if volumes:
            return volumes[0].get("summary_text", "")
        return ""

    # ─── Compact Scene State Card (~80 tokens, all languages) ──

    @property
    def _scene_state_path(self) -> Path:
        return self.summary_dir / "scene_state.json"

    def update_scene_state(
        self,
        active_chars: list[str] | None = None,
        pronoun_notes: list[str] | None = None,
        last_beat: str = "",
    ) -> dict:
        """Persist a compact 3-line scene state card for long-novel continuity."""
        self.summary_dir.mkdir(parents=True, exist_ok=True)
        prev = self.get_scene_state() or {}
        state = {
            "active_chars": [c for c in (active_chars or prev.get("active_chars") or []) if c][:6],
            "pronoun_notes": [p for p in (pronoun_notes or prev.get("pronoun_notes") or []) if p][:6],
            "last_beat": (last_beat or prev.get("last_beat") or "").strip()[:220],
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        self._scene_state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        return state

    def get_scene_state(self) -> dict | None:
        """Read current scene state card if present."""
        if not self._scene_state_path.exists():
            return None
        try:
            return json.loads(self._scene_state_path.read_text(encoding="utf-8"))
        except Exception:
            return None

    def format_scene_state(self) -> str:
        """Format compact ~80-token scene state card for prompt injection."""
        state = self.get_scene_state()
        if not state:
            return ""
        lines: list[str] = []
        if state.get("active_chars"):
            lines.append("Active characters: " + ", ".join(state["active_chars"][:6]))
        if state.get("pronoun_notes"):
            lines.append("Active pronouns: " + " | ".join(state["pronoun_notes"][:6]))
        if state.get("last_beat"):
            lines.append("Latest beat: " + state["last_beat"])
        return "\n".join(lines)

    # ─── Write ─────────────────────────────────────────────────

    def add_scene(
        self,
        scene_id: str,
        summary_text: str,
        characters: list[str] | None = None,
        locations: list[str] | None = None,
    ) -> dict:
        """Add or update a scene summary."""
        return self._add_summary("scene", scene_id, summary_text, characters, locations)

    def add_chapter(
        self,
        chapter_id: str,
        summary_text: str,
        characters: list[str] | None = None,
        locations: list[str] | None = None,
    ) -> dict:
        """Add or update a chapter summary."""
        return self._add_summary("chapter", chapter_id, summary_text, characters, locations)

    def add_volume(
        self,
        volume_id: str,
        summary_text: str,
        arc_name: str = "",
    ) -> dict:
        """Add or update a volume summary."""
        level = "volume"
        self._load_level(level, force=True)
        now = datetime.now(timezone.utc).isoformat()

        existing_idx = None
        for i, s in enumerate(self._cache[level]):
            if s.get("volume_id") == volume_id:
                existing_idx = i
                break

        summary = {
            "volume_id": volume_id,
            "arc_name": arc_name,
            "summary_text": summary_text,
            "updated_at": now,
        }

        if existing_idx is not None:
            self._cache[level][existing_idx] = summary
        else:
            self._cache[level].append(summary)

        self._save_level(level)
        logger.debug(f"Summary: added volume {volume_id}")
        return summary

    def append_to_chapter(
        self,
        chapter_id: str,
        additional_text: str,
    ) -> dict:
        """
        Append to existing chapter summary.
        Used by delta updates to add scene notes to chapter summary.
        """
        self._load_level("chapter", force=True)
        now = datetime.now(timezone.utc).isoformat()

        for summary in self._cache["chapter"]:
            if summary.get("chapter_id") == chapter_id:
                existing = summary.get("summary_text", "")
                summary["summary_text"] = existing + "\n" + additional_text
                summary["updated_at"] = now
                self._save_level("chapter")
                return summary

        # Chapter doesn't exist, create new
        return self.add_chapter(chapter_id, additional_text)

    # ─── Delta Update ──────────────────────────────────────────

    def update_from_delta(
        self,
        chunk_id: str,
        summary_text: str,
        chapter_id: str | None = None,
        characters: list[str] | None = None,
    ):
        """
        Called by Director Delta after each chunk translation.
        Appends chunk summary to chapter.
        """
        if chapter_id:
            self.append_to_chapter(chapter_id, summary_text)
        else:
            # Use scene-based: each chunk is a scene
            self.add_scene(chunk_id, summary_text, characters)

    # ─── Bootstrap ─────────────────────────────────────────────

    def apply_bootstrap_summary(self, summary_data: dict):
        """Apply initial summaries from bootstrap."""
        for scene in summary_data.get("scenes", []):
            self.add_scene(
                scene_id=scene.get("id", f"scene_{len(self._cache['scene'])}"),
                summary_text=scene.get("text", ""),
            )
        for chapter in summary_data.get("chapters", []):
            self.add_chapter(
                chapter_id=chapter.get("id", f"ch_{len(self._cache['chapter'])}"),
                summary_text=chapter.get("text", ""),
            )
        logger.info("Summary: applied bootstrap summaries")

    # ─── Internal ─────────────────────────────────────────────

    def _add_summary(
        self,
        level: str,
        id_value: str,
        summary_text: str,
        characters: list[str] | None = None,
        locations: list[str] | None = None,
    ) -> dict:
        """Generic add/update for scene/chapter."""
        self._load_level(level, force=True)
        now = datetime.now(timezone.utc).isoformat()

        existing_idx = None
        for i, s in enumerate(self._cache[level]):
            key = f"{level}_id"
            if s.get(key) == id_value:
                existing_idx = i
                break

        summary = {
            f"{level}_id": id_value,
            "summary_text": summary_text,
            "characters": characters or [],
            "locations": locations or [],
            "updated_at": now,
        }

        if existing_idx is not None:
            self._cache[level][existing_idx] = summary
        else:
            self._cache[level].append(summary)

        self._save_level(level)
        logger.debug(f"Summary: added {level} {id_value}")
        return summary

    def _load_level(self, level: str, force: bool = False):
        """Load summaries for a level from disk."""
        if not force and level in self._cache and self._cache[level]:
            return  # already loaded

        level_dir = self.summary_dir / level
        summaries = []

        if level_dir.exists():
            for file_path in sorted(level_dir.glob("*.json")):
                try:
                    data = json.loads(file_path.read_text(encoding="utf-8"))
                    summaries.append(data)
                except Exception:
                    continue

        self._cache[level] = summaries

    def _save_level(self, level: str):
        """Persist summaries for a level to disk."""
        level_dir = self.summary_dir / level
        level_dir.mkdir(parents=True, exist_ok=True)

        # Preserve existing filenames and unrelated files. Chapter titles can contain
        # path separators or Windows-reserved names, so new filenames use a hash.
        paths = {}
        for file_path in level_dir.glob("*.json"):
            try:
                item = json.loads(file_path.read_text(encoding="utf-8"))
                paths[item.get(f"{level}_id")] = file_path
            except (OSError, ValueError):
                logger.warning("Skipping unreadable summary %s", file_path)

        for summary in self._cache.get(level, []):
            id_value = summary.get(f"{level}_id", "unknown")
            digest = hashlib.sha256(str(id_value).encode("utf-8")).hexdigest()
            file_path = paths.get(id_value, level_dir / f"summary_{digest}.json")
            temp_path = file_path.with_suffix(".json.tmp")
            temp_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
            temp_path.replace(file_path)
