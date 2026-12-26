"""
Session Manager v0.2 - manages translation sessions with stable chunk IDs.

Key changes from v0.1:
- Uses stable chunk IDs instead of positional indices
- Tracks dirty chunks (affected by dictionary/wiki updates)
- Tracks knowledge versions for cache validation
- Chunk-level locking for concurrent translation

Session lifecycle:
    pending → in_progress → completed
                  ↓
               paused → in_progress (resume)
"""

import hashlib
import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

logger = logging.getLogger("novelflow.session_manager")

CHECKPOINT_FILE = "checkpoint.json"
TRANSLATIONS_FILE = "translations.json"  # Separate file for translations (can be large)
HUMANIZED_FILE = "humanized.json"  # Separate file for polished (humanized) translations


class SessionManager:
    """
    Manages hidden translation sessions.

    v0.2 improvements:
    - Stable chunk IDs (content-based, not positional)
    - Dirty chunk tracking
    - Knowledge version tracking
    - Separate translations file (for large translation sets)
    """

    def __init__(self, project_root: Path, db=None):
        self.root = project_root
        self.sessions_dir = project_root / "sessions"
        self.sessions_dir.mkdir(parents=True, exist_ok=True)
        self.db = db

    # ─── Session CRUD ────────────────────────────────────────

    def create_session(
        self,
        file_id: str,
        total_chunks: int,
        content_type: str = "novel",
        chunk_data: list[dict] | None = None,
    ) -> dict:
        """
        Create a new hidden translation session.

        Args:
            file_id: ID of the source file being translated
            total_chunks: Total number of chunks to translate
            content_type: 'novel' or 'subtitle'
            chunk_data: Optional list of chunk dicts for ID generation

        Returns:
            Session dict with id, status, checkpoint state
        """
        session_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()

        # Generate stable chunk IDs from content
        chunk_ids = []
        if chunk_data:
            for i, chunk in enumerate(chunk_data):
                chunk_text = "\n".join(item.get("text", "") for item in chunk.get("items", []))
                content_hash = hashlib.md5(chunk_text.encode()).hexdigest()[:12]
                chunk_id = f"chunk_{i:04d}_{content_hash}"
                chunk_ids.append(chunk_id)
        else:
            # Fallback to positional IDs
            chunk_ids = [f"chunk_{i:04d}" for i in range(total_chunks)]

        session = {
            "id": session_id,
            "file_id": file_id,
            "content_type": content_type,
            "status": "pending",
            "total_chunks": total_chunks,
            "chunk_ids": chunk_ids,  # Stable IDs
            "completed_chunks": 0,
            "failed_chunks": 0,
            "current_chunk_index": 0,
            "dirty_chunks": [],  # v0.2: chunks needing consistency check
            "translations": {},  # chunk_id → translated items
            "errors": [],
            "created_at": now,
            "updated_at": now,
            "completed_at": None,
        }

        # Create session directory first
        session_dir = self.sessions_dir / session_id
        session_dir.mkdir(parents=True, exist_ok=True)

        # Separate translations file for large datasets
        translations_path = session_dir / TRANSLATIONS_FILE
        translations_path.write_text(json.dumps({}, ensure_ascii=False), encoding="utf-8")

        self._save_checkpoint(session_id, session)
        logger.info(f"Session created: {session_id} ({total_chunks} chunks)")

        return session

    def get_session(self, session_id: str) -> Optional[dict]:
        """Get session state from checkpoint."""
        path = self.sessions_dir / session_id / CHECKPOINT_FILE
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def list_sessions(self) -> list[dict]:
        """List all sessions with their status."""
        sessions = []
        for session_dir in self.sessions_dir.iterdir():
            if not session_dir.is_dir():
                continue
            checkpoint = session_dir / CHECKPOINT_FILE
            if checkpoint.exists():
                try:
                    data = json.loads(checkpoint.read_text(encoding="utf-8"))
                    sessions.append({
                        "id": data["id"],
                        "file_id": data.get("file_id", ""),
                        "status": data.get("status", "unknown"),
                        "total_chunks": data.get("total_chunks", 0),
                        "completed_chunks": data.get("completed_chunks", 0),
                        "dirty_chunks": data.get("dirty_chunks", []),
                        "created_at": data.get("created_at", ""),
                    })
                except Exception:
                    pass
        return sorted(sessions, key=lambda s: s.get("created_at", ""), reverse=True)

    # ─── Translation Progress ──────────────────────────────────

    def save_chunk_translation(
        self,
        session_id: str,
        chunk_id: str,
        translated_items: list[dict],
    ):
        """
        Save a completed chunk translation.

        Uses chunk_id (stable) instead of positional index.
        """
        session = self.get_session(session_id)
        if not session:
            raise ValueError(f"Session not found: {session_id}")

        # Validate chunk_id is valid
        if chunk_id not in session.get("chunk_ids", []):
            logger.warning(f"Unknown chunk_id: {chunk_id}, using as-is")

        session["translations"][chunk_id] = translated_items
        session["completed_chunks"] = len(session["translations"])
        session["status"] = "in_progress"
        session["updated_at"] = datetime.now(timezone.utc).isoformat()

        self._save_checkpoint(session_id, session)
        self._save_translations(session_id, session["translations"])

        logger.debug(
            f"Session {session_id[:8]}: chunk {chunk_id} saved ({len(translated_items)} items)"
        )

    def mark_chunk_failed(self, session_id: str, chunk_id: str, error: str):
        """Mark a chunk as failed (will be retried later)."""
        session = self.get_session(session_id)
        if not session:
            return

        session["failed_chunks"] = session.get("failed_chunks", 0) + 1
        session["errors"].append({
            "chunk_id": chunk_id,
            "error": error,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })
        session["updated_at"] = datetime.now(timezone.utc).isoformat()
        self._save_checkpoint(session_id, session)

    def mark_chunk_dirty(self, session_id: str, chunk_ids: list[str]):
        """
        Mark chunks as dirty (affected by dictionary/wiki updates).
        Dirty chunks need consistency check before export.
        """
        session = self.get_session(session_id)
        if not session:
            return

        dirty = set(session.get("dirty_chunks", []))
        dirty.update(chunk_ids)
        session["dirty_chunks"] = list(dirty)
        session["updated_at"] = datetime.now(timezone.utc).isoformat()
        self._save_checkpoint(session_id, session)
        logger.debug(f"Session {session_id[:8]}: marked {len(chunk_ids)} chunks dirty")

    def clear_dirty_chunks(self, session_id: str, chunk_ids: list[str]):
        """Clear dirty flag from chunks after consistency pass."""
        session = self.get_session(session_id)
        if not session:
            return

        dirty = set(session.get("dirty_chunks", []))
        dirty.difference_update(chunk_ids)
        session["dirty_chunks"] = list(dirty)
        session["updated_at"] = datetime.now(timezone.utc).isoformat()
        self._save_checkpoint(session_id, session)

    def complete_session(self, session_id: str):
        """Mark session as completed."""
        session = self.get_session(session_id)
        if not session:
            return

        session["status"] = "completed"
        session["completed_at"] = datetime.now(timezone.utc).isoformat()
        session["updated_at"] = session["completed_at"]
        self._save_checkpoint(session_id, session)
        logger.info(f"Session {session_id[:8]}: COMPLETED")

    def pause_session(self, session_id: str):
        """Pause a session (can be resumed later)."""
        session = self.get_session(session_id)
        if not session:
            return

        session["status"] = "paused"
        session["updated_at"] = datetime.now(timezone.utc).isoformat()
        self._save_checkpoint(session_id, session)

    def abandon_session(self, session_id: str):
        """Mark session as abandoned (won't be picked up for resume)."""
        session = self.get_session(session_id)
        if not session:
            return
        session["status"] = "abandoned"
        session["updated_at"] = datetime.now(timezone.utc).isoformat()
        self._save_checkpoint(session_id, session)

    # ─── Resume ──────────────────────────────────────────────

    def get_next_pending_chunk(self, session_id: str) -> tuple[int, str] | None:
        """
        Get (index, chunk_id) of next chunk that needs translation.
        Used for resume after crash.
        """
        session = self.get_session(session_id)
        if not session:
            return None

        chunk_ids = session.get("chunk_ids", [])
        translations = session.get("translations", {})

        for i, chunk_id in enumerate(chunk_ids):
            if chunk_id not in translations:
                return i, chunk_id

        return None  # all done

    def get_translated_chunks(self, session_id: str) -> dict[str, list[dict]]:
        """Get all translated chunks (for export)."""
        return self._load_translations(session_id)

    def save_chunk_humanized(self, session_id: str, chunk_id: str, translated_items: list[dict]):
        """Save a polished (humanized) version of one chunk. Separate from the
        draft translations file so the draft is never lost if polish fails."""
        humanized = self._load_humanized(session_id)
        humanized[chunk_id] = translated_items
        session_dir = self.sessions_dir / session_id
        session_dir.mkdir(parents=True, exist_ok=True)
        (session_dir / HUMANIZED_FILE).write_text(
            json.dumps(humanized, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def get_humanized_chunks(self, session_id: str) -> dict[str, list[dict]]:
        return self._load_humanized(session_id)

    def get_progress(self, session_id: str) -> dict:
        """Get session progress as percentage + details."""
        session = self.get_session(session_id)
        if not session:
            return {"progress": 0, "status": "not_found"}

        total = session["total_chunks"]
        completed = session["completed_chunks"]
        dirty = len(session.get("dirty_chunks", []))

        return {
            "progress": round(completed / total * 100, 1) if total > 0 else 0,
            "status": session["status"],
            "completed_chunks": completed,
            "total_chunks": total,
            "failed_chunks": session.get("failed_chunks", 0),
            "dirty_chunks": dirty,
        }

    # ─── Export ────────────────────────────────────────────────

    def assemble_translated_content(
        self,
        session_id: str,
        original_chunks: list[dict],
    ) -> list[dict]:
        """
        Merge translated items back into original chunk structure.
        Returns chunks with 'translation' field filled.

        v0.2: Uses chunk_ids for stable matching.
        """
        session = self.get_session(session_id)
        if not session:
            logger.warning(f"Session not found: {session_id}")
            return original_chunks

        translations = self._load_translations(session_id)
        chunk_ids = session.get("chunk_ids", [])

        # chunk_ids was generated from create_session's chunk_data, which may be
        # a chapter-filtered subset of original_chunks (fewer entries, not
        # aligned by raw index) — match each original chunk to its chunk_id by
        # the same content hash create_session used, instead of assuming
        # position i in original_chunks lines up with position i in chunk_ids.
        by_hash: dict[str, list[str]] = {}
        for cid in chunk_ids:
            h = cid.rsplit("_", 1)[-1]
            by_hash.setdefault(h, []).append(cid)

        result = []
        for i, chunk in enumerate(original_chunks):
            chunk_text = "\n".join(item.get("text", "") for item in chunk.get("items", []))
            content_hash = hashlib.md5(chunk_text.encode()).hexdigest()[:12]
            candidates = by_hash.get(content_hash)
            if candidates:
                chunk_id = candidates.pop(0)
            elif i < len(chunk_ids) and len(chunk_ids) == len(original_chunks):
                chunk_id = chunk_ids[i]
            else:
                chunk_id = f"chunk_{i:04d}"

            translated_items = translations.get(chunk_id)
            if translated_items:
                from translator.text_guards import translation_error
                originals = chunk.get("items", [])
                if len(translated_items) != len(originals) or any(
                    item.get("error") or translation_error(original.get("text", ""), item.get("translation", ""), original.get("node_kind", ""))
                    for original, item in zip(originals, translated_items)
                ):
                    translated_items = None
                else:
                    translated_items = [{**original, **item} for original, item in zip(originals, translated_items)]
            if translated_items:
                result.append({
                    **chunk,
                    "id": chunk_id,
                    "items": translated_items,
                    "translated": True,
                })
            else:
                result.append({
                    **chunk,
                    "id": chunk_id,
                    "translated": False,
                })

        return result

    def save_translated_output(
        self,
        session_id: str,
        assembled: list[dict],
        output_dir: Path,
        filename: str,
    ) -> Path:
        """Save assembled translations to project/translated/ directory."""
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / filename
        output_path.write_text(
            json.dumps(assembled, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        logger.info(f"Translated output saved: {output_path}")
        return output_path

    # ─── Internal ─────────────────────────────────────────────

    def _save_checkpoint(self, session_id: str, data: dict):
        """Persist session state to disk (without translations)."""
        session_dir = self.sessions_dir / session_id
        session_dir.mkdir(parents=True, exist_ok=True)
        checkpoint_path = session_dir / CHECKPOINT_FILE
        checkpoint_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _save_translations(self, session_id: str, translations: dict):
        """Persist translations separately (can be large)."""
        session_dir = self.sessions_dir / session_id
        translations_path = session_dir / TRANSLATIONS_FILE
        translations_path.write_text(
            json.dumps(translations, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _load_translations(self, session_id: str) -> dict:
        """Load translations from separate file."""
        session_dir = self.sessions_dir / session_id
        translations_path = session_dir / TRANSLATIONS_FILE
        if not translations_path.exists():
            return {}
        try:
            return json.loads(translations_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}

    def _load_humanized(self, session_id: str) -> dict:
        """Load humanized (polished) translations from separate file."""
        path = self.sessions_dir / session_id / HUMANIZED_FILE
        if not path.exists():
            return {}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}

    # ─── Queue Persistence ─────────────────────────────────────

    def save_queue_state(self, project_id: str, queue_data: dict):
        """Persist queue state for crash recovery."""
        queue_path = self.root / "sessions" / f"queue_{project_id}.json"
        queue_path.parent.mkdir(parents=True, exist_ok=True)
        queue_path.write_text(json.dumps(queue_data, ensure_ascii=False, indent=2), encoding="utf-8")
        logger.debug(f"Queue state saved for project {project_id}")

    def load_queue_state(self, project_id: str) -> dict:
        """Load queue state on startup."""
        queue_path = self.root / "sessions" / f"queue_{project_id}.json"
        if not queue_path.exists():
            return {}
        try:
            return json.loads(queue_path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def clear_queue_state(self, project_id: str):
        """Clear queue state when job completes."""
        queue_path = self.root / "sessions" / f"queue_{project_id}.json"
        if queue_path.exists():
            queue_path.unlink()
        logger.debug(f"Queue state cleared for project {project_id}")