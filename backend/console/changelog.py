"""
ChangeLog — append-only record of console actions, with undo.

Every mutating action the assistant performs is recorded with enough before/after
state to reverse it. Stored as JSON Lines at knowledge/console_log.jsonl so it is
human-readable and survives restarts.
"""

import json
import logging
import uuid
from pathlib import Path
from datetime import datetime, timezone

logger = logging.getLogger("novelflow.console.changelog")


class ChangeLog:
    def __init__(self, project_root: Path):
        self.path = Path(project_root) / "knowledge" / "console_log.jsonl"

    # ─── Write ─────────────────────────────────────────────────

    def append(
        self,
        action: str,
        target: str = "",
        key: str = "",
        before=None,
        after=None,
        reversible: bool = True,
        summary: str = "",
    ) -> dict:
        """Record an action. Returns the stored entry (with id)."""
        entry = {
            "id": uuid.uuid4().hex[:12],
            "ts": datetime.now(timezone.utc).isoformat(),
            "action": action,
            "target": target,      # "dictionary" | "style" | ...
            "key": key,            # the source term / field name
            "before": before,      # prior state (None if created)
            "after": after,        # new state (None if deleted)
            "reversible": reversible,
            "summary": summary,
            "undone": False,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    # ─── Read ──────────────────────────────────────────────────

    def _read_all(self) -> list[dict]:
        if not self.path.exists():
            return []
        out = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return out

    def list(self, limit: int = 50) -> list[dict]:
        """Most recent entries first."""
        entries = self._read_all()
        return list(reversed(entries))[:limit]

    def get(self, action_id: str) -> dict | None:
        for e in self._read_all():
            if e.get("id") == action_id:
                return e
        return None

    # ─── Undo bookkeeping ──────────────────────────────────────

    def mark_undone(self, action_id: str) -> bool:
        """Rewrite the log marking the given entry undone (and append an undo record)."""
        entries = self._read_all()
        found = False
        for e in entries:
            if e.get("id") == action_id and not e.get("undone"):
                e["undone"] = True
                found = True
                break
        if not found:
            return False
        self.path.write_text(
            "\n".join(json.dumps(e, ensure_ascii=False) for e in entries) + "\n",
            encoding="utf-8",
        )
        self.append(action="undo", target="", key=action_id,
                    reversible=False, summary=f"Undid action {action_id}")
        return True
