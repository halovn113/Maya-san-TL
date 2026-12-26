"""
Synchronous project accessor.

The async ProjectManager (orchestration/project_manager.py) owns project CRUD, but a
few synchronous call sites — notably the Learning API (api/learn.py) — need to look up a
project and its AI config without an event loop. This module provides that thin sync view
over the SAME SQLite store + per-project config.json.
"""

import logging
import sqlite3
from pathlib import Path

from database.connection import DB_PATH

logger = logging.getLogger("novelflow.database.project_db")


class ProjectDB:
    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = Path(db_path)

    def get_project(self, project_id: str) -> dict | None:
        """Return the project row as a dict (id, name, root_path, ...), or None."""
        if not self.db_path.exists():
            return None
        conn = sqlite3.connect(str(self.db_path))
        try:
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        finally:
            conn.close()
        return dict(row) if row else None

    def get_ai_config(self, project_id: str):
        """
        Resolve the AI config for a project as an AiConfig:
        the project's config.json `ai` section, else the global config, else defaults.
        """
        from orchestration.global_config import load_global_config, load_project_config

        project = self.get_project(project_id)
        if project and project.get("root_path"):
            return load_project_config(Path(project["root_path"]))
        return load_global_config()


_project_db: ProjectDB | None = None


def get_project_db() -> ProjectDB:
    """Get the global synchronous ProjectDB instance."""
    global _project_db
    if _project_db is None:
        _project_db = ProjectDB()
    return _project_db
