"""
Timeline Manager - manages chronological story-event timeline.

Distinct from the relationship-evolution timeline in the legacy (dead)
director/memory_manager.py pipeline — this tracks plot events in order,
not relationship changes.

Storage: <project>/knowledge/timeline.json
"""

import json
import logging
import uuid
from pathlib import Path
from datetime import datetime, timezone

logger = logging.getLogger("novelflow.memory.timeline")


class TimelineManager:
    """Manages chronological story-event timeline for a project."""

    def __init__(self, project_root: Path):
        self.project_root = project_root
        self.timeline_file = project_root / "knowledge" / "timeline.json"
        self._events: dict[str, dict] | None = None

    # ─── CRUD ──────────────────────────────────────────────────

    def add_event(
        self,
        title: str,
        description: str = "",
        chapter: int = 0,
        order: int = 0,
        characters: list[str] | None = None,
        tags: list[str] | None = None,
    ) -> dict:
        """Add a new timeline event. Returns the created event."""
        self._ensure_loaded()
        event_id = uuid.uuid4().hex[:12]
        now = datetime.now(timezone.utc).isoformat()
        event = {
            "id": event_id,
            "title": title,
            "description": description,
            "chapter": chapter,
            "order": order,
            "characters": characters or [],
            "tags": tags or [],
            "created_at": now,
            "updated_at": now,
        }
        self._events[event_id] = event
        self._save()
        logger.debug(f"Timeline: added event '{title}' (ch {chapter})")
        return event

    def get(self, event_id: str) -> dict | None:
        """Get an event by ID."""
        self._ensure_loaded()
        return self._events.get(event_id)

    def list_events(self) -> list[dict]:
        """List all events, sorted by (chapter, order)."""
        self._ensure_loaded()
        return sorted(self._events.values(), key=lambda e: (e.get("chapter", 0), e.get("order", 0)))

    def update_event(self, event_id: str, **kwargs) -> dict | None:
        """Update an event. Returns updated event or None."""
        self._ensure_loaded()
        event = self._events.get(event_id)
        if not event:
            return None
        for key in ("title", "description", "chapter", "order", "characters", "tags"):
            if key in kwargs:
                event[key] = kwargs[key]
        event["updated_at"] = datetime.now(timezone.utc).isoformat()
        self._save()
        return event

    def delete_event(self, event_id: str) -> bool:
        """Delete an event. Returns True if it existed."""
        self._ensure_loaded()
        if event_id in self._events:
            del self._events[event_id]
            self._save()
            return True
        return False

    # ─── Context Injection ─────────────────────────────────────

    def get_recent_context(self, current_chapter: int = 0, max_events: int = 8, max_chars: int = 500) -> str:
        """
        Format events up to current_chapter as compact context text.
        CODE only — deterministic, no AI.
        """
        events = self.list_events()
        if current_chapter > 0:
            events = [e for e in events if e.get("chapter", 0) <= current_chapter]
        events = events[-max_events:]
        if not events:
            return ""

        lines = [f"- [ch{e.get('chapter', 0)}] {e['title']}: {e['description']}" if e.get("description")
                 else f"- [ch{e.get('chapter', 0)}] {e['title']}"
                 for e in events]
        text = "\n".join(lines)
        if len(text) > max_chars:
            return text[:max_chars] + "..."
        return text

    # ─── Internal ───────────────────────────────────────────────

    def _ensure_loaded(self):
        if self._events is not None:
            return
        if self.timeline_file.exists():
            try:
                self._events = json.loads(self.timeline_file.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                self._events = {}
        else:
            self._events = {}

    def _save(self):
        self.timeline_file.parent.mkdir(parents=True, exist_ok=True)
        self.timeline_file.write_text(
            json.dumps(self._events, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
