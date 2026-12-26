"""
Project manager — handles project CRUD, filesystem operations,
and project folder structure.

Project folder structure:
    Project/
     ├── source/       ← imported source files
     ├── translated/   ← translated output files
     ├── memory/       ← AI-generated memory (glossary, characters, summaries, etc.)
     │    ├── glossary.md
     │    ├── characters.md
     │    ├── relationship.md
     │    ├── summaries.md
     │    └── translation-memory.json
     ├── sessions/     ← session state files
     ├── exports/      ← exported final files
     └── config.json   ← project configuration
"""

import asyncio
import json
import logging
import os
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from database.connection import Database, get_db
from orchestration.genres import GENRE_TO_KB, pick_primary_genre

logger = logging.getLogger("novelflow.project_manager")

MEMORY_FILES = [
    "glossary.md",
    "characters.md",
    "relationship.md",
    "summaries.md",
    "translation-memory.json",
]


class ProjectManager:
    """Manages project lifecycle and filesystem."""

    def __init__(self, db: Database):
        self.db = db

    async def create_project(
        self,
        name: str,
        root_path: str,
        source_lang: str = "",
        target_lang: str = "vi",
        metadata: dict | None = None,
    ) -> dict:
        """Create a new project with folder structure."""
        conn = await self.db.connect()
        project_id = str(uuid.uuid4())
        root = Path(root_path)
        metadata = metadata or {}

        # Build folder structure
        folders = [
            root / "source",
            root / "translated",
            root / "memory",
            root / "sessions",
            root / "exports",
        ]
        for folder in folders:
            folder.mkdir(parents=True, exist_ok=True)
            logger.debug(f"Created folder: {folder}")

        # Initialize memory files
        memory_dir = root / "memory"
        for filename in MEMORY_FILES:
            filepath = memory_dir / filename
            if not filepath.exists():
                filepath.touch()
                if filename.endswith(".json"):
                    filepath.write_text("{}", encoding="utf-8")
                elif filename.endswith(".md"):
                    filepath.write_text(f"# {filename.replace('.md', '').replace('-', ' ').title()}\n\n", encoding="utf-8")

        # Write config.json
        config = {
            "name": name,
            "source_lang": source_lang,
            "target_lang": target_lang,
            "metadata": metadata,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        config_path = root / "config.json"
        config_path.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")

        # Insert into database
        now = datetime.now(timezone.utc).isoformat()
        await conn.execute(
            """INSERT INTO projects (id, name, root_path, source_lang, target_lang, metadata, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (project_id, name, str(root.absolute()), source_lang, target_lang,
             json.dumps(metadata), now, now),
        )

        # Create memory file records
        for filename in MEMORY_FILES:
            memory_id = str(uuid.uuid4())
            memory_type = filename.replace(".md", "").replace(".json", "")
            await conn.execute(
                """INSERT INTO memory_files (id, project_id, memory_type, file_path, updated_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (memory_id, project_id, memory_type,
                 str((memory_dir / filename).absolute()), now),
            )

        await conn.commit()
        logger.info(f"Project created: {name} ({project_id}) at {root}")

        # Auto-sync genre to StyleManager on creation
        self._sync_genre_to_style(root, metadata)

        return {
            "id": project_id,
            "name": name,
            "root_path": str(root.absolute()),
            "source_lang": source_lang,
            "target_lang": target_lang,
            "metadata": metadata,
            "created_at": now,
            "updated_at": now,
        }

    async def get_project(self, project_id: str) -> dict | None:
        """Get a single project by ID."""
        conn = await self.db.connect()
        cursor = await conn.execute(
            "SELECT * FROM projects WHERE id = ?", (project_id,)
        )
        row = await cursor.fetchone()
        if row is None:
            return None
        return self._parse_row(dict(row))

    async def update_project(self, project_id: str, data: dict) -> bool:
        """Update project fields (e.g., target_lang, source_lang, genre, description, cover, metadata)."""
        conn = await self.db.connect()
        project = await self.get_project(project_id)
        if not project:
            return False

        if "target_lang" in data and data["target_lang"] != project.get("target_lang"):
            from memory import DictionaryManager
            DictionaryManager(Path(project["root_path"])).bind_legacy_target(project.get("target_lang", ""))
        base_keys = {"source_lang", "target_lang"}
        meta_keys = {"genre", "description", "cover", "metadata"}
        
        # Determine which set clauses to update in DB
        set_clauses = []
        params = []
        
        for key in base_keys:
            if key in data:
                set_clauses.append(f"{key} = ?")
                params.append(data[key])

        # Merge metadata with genre/description/cover
        current_metadata = dict(project.get("metadata", {}) or {})
        changed = False
        
        if "metadata" in data and data["metadata"] is not None:
            current_metadata.update(data["metadata"])
            # Remove the alias keys from data so they don't double-apply
            for mk in ("genre", "description", "cover"):
                if mk in data:
                    del data[mk]
            changed = True
        
        for key in ("genre", "description", "cover"):
            if key in data and data[key] is not None:
                if key == "genre":
                    current_metadata["genre"] = data[key]
                elif key == "description":
                    current_metadata["description"] = data[key]
                elif key == "cover":
                    current_metadata["cover"] = data[key]
                changed = True

        if changed:
            set_clauses.append("metadata = ?")
            params.append(json.dumps(current_metadata))

        if not set_clauses:
            return True  # nothing to update

        now = datetime.now(timezone.utc).isoformat()
        await conn.execute(
            f"UPDATE projects SET {', '.join(set_clauses)}, updated_at = ? WHERE id = ?",
            [*params, now, project_id],
        )
        await conn.commit()

        # Update config.json on disk
        root = Path(project["root_path"])
        config_path = root / "config.json"
        if config_path.exists():
            cfg = json.loads(config_path.read_text(encoding="utf-8"))
            for key in base_keys:
                if key in data:
                    cfg[key] = data[key]
            if changed:
                cfg["metadata"] = current_metadata
            config_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")

        # Auto-sync genre to StyleManager
        if "genre" in data and data["genre"]:
            self._sync_genre_to_style(root, current_metadata)
        elif changed:
            # Also sync if metadata changed and might include genre
            self._sync_genre_to_style(root, current_metadata)

        return True

    async def get_project_summary(self, project_id: str) -> dict:
        """Compute lightweight summary stats for a project.
        
        Returns counts that are cheap to compute — no full-chunk loading.
        """
        project = await self.get_project(project_id)
        if not project:
            return {}

        root = Path(project["root_path"])

        # Count source files (just filenames, no content)
        source_dir = root / "source"
        source_files = 0
        if source_dir.exists():
            source_files = sum(1 for _ in source_dir.iterdir() if _.is_file())

        # Count sessions from DB
        conn = await self.db.connect()
        cursor = await conn.execute(
            "SELECT COUNT(*) as cnt FROM sessions WHERE project_id = ?",
            (project_id,),
        )
        row = await cursor.fetchone()
        sessions = dict(row)["cnt"] if row else 0

        # Compute translation progress from translated directory
        translated_dir = root / "translated"
        total_chunks = 0
        translated_chunks = 0
        if translated_dir.exists():
            for f in translated_dir.iterdir():
                if f.suffix == ".json" and f.name != "translation-memory.json":
                    try:
                        data = json.loads(f.read_text(encoding="utf-8"))
                        if isinstance(data, dict):
                            total_chunks += data.get("total_chunks", 0)
                            translated_chunks += data.get("translated_chunks", 0)
                        elif isinstance(data, list):
                            # Some formats store chunk list directly
                            total_chunks += len(data)
                            translated_chunks += sum(
                                1 for c in data if c.get("translated") or any(
                                    it.get("translation") for it in c.get("items", [])
                                )
                            )
                    except (json.JSONDecodeError, OSError):
                        pass

        # Glossary term count (from knowledge/dictionary v0.2, fallback to memory/glossary.md)
        glossary_terms = 0
        try:
            from memory.dictionary import DictionaryManager
            dm = DictionaryManager(root)
            glossary_terms = len(dm.get_all())
        except Exception:
            memory_dir = root / "memory"
            glossary_file = memory_dir / "glossary.md"
            if glossary_file.exists():
                content = glossary_file.read_text(encoding="utf-8")
                glossary_terms = content.count("- **")

        # Character count (from knowledge/wiki v0.2, fallback to memory/characters.md)
        characters = 0
        try:
            from memory.wiki import WikiManager
            wm = WikiManager(root)
            characters = len(wm.get_all("character"))
        except Exception:
            memory_dir = root / "memory"
            char_file = memory_dir / "characters.md"
            if char_file.exists():
                content = char_file.read_text(encoding="utf-8")
                characters = len([l for l in content.split("\n") if l.startswith("## ") and len(l.strip()) > 4])

        return {
            "source_files": source_files,
            "sessions": sessions,
            "total_chunks": total_chunks,
            "translated_chunks": translated_chunks,
            "glossary_terms": glossary_terms,
            "characters": characters,
        }
    @staticmethod
    def _sync_genre_to_style(root: Path, metadata: dict):
        """Auto-sync the first genre tag to StyleManager (genre → KB tie-in).
        
        If genre maps to a KB key via GENRE_TO_KB, sets style.genre to that key.
        StyleManager will create the style file if it doesn't exist yet.
        """
        from memory.style import StyleManager
        
        genres = metadata.get("genre", []) if isinstance(metadata, dict) else []
        if not genres:
            return
        first_genre = pick_primary_genre(genres)
        kb_key = GENRE_TO_KB.get(first_genre, "")
        if not kb_key:
            return  # No mapping — don't overwrite existing style.genre
        
        try:
            sm = StyleManager(root)
            sm.set_genre(kb_key)
            logger.debug(f"Style genre auto-synced: {first_genre} → {kb_key}")
        except Exception:
            logger.warning(f"Failed to auto-sync genre to style: {first_genre}", exc_info=True)

    async def list_projects(self) -> list[dict]:
        """List all projects, annotated with whether root_path still exists on disk."""
        conn = await self.db.connect()
        cursor = await conn.execute(
            "SELECT * FROM projects ORDER BY updated_at DESC"
        )
        rows = await cursor.fetchall()
        result = []
        for row in rows:
            data = self._parse_row(dict(row))
            data["path_exists"] = Path(data.get("root_path", "")).exists()
            result.append(data)
        return result

    @staticmethod
    def _parse_row(row: dict) -> dict:
        """Parse JSON string fields in a DB row to Python objects."""
        if isinstance(row.get("metadata"), str):
            try:
                row["metadata"] = json.loads(row["metadata"])
            except (json.JSONDecodeError, TypeError):
                row["metadata"] = {}
        if isinstance(row.get("context_json"), str):
            try:
                row["context_json"] = json.loads(row["context_json"])
            except (json.JSONDecodeError, TypeError):
                row["context_json"] = {}
        return row

    async def duplicate_project(self, project_id: str) -> dict:
        """Copy a project's files into a new sibling directory and register it."""
        project = await self.get_project(project_id)
        if not project:
            raise LookupError("Project not found")
        source = Path(project["root_path"]).resolve()
        if not source.is_dir() or not (source / "config.json").is_file():
            raise ValueError("Project folder or config.json is missing")

        # Reserve the destination atomically; never overwrite another project.
        for number in range(1, 10000):
            suffix = " - Copy" if number == 1 else f" - Copy {number}"
            destination = source.with_name(source.name + suffix)
            try:
                destination.mkdir()
                break
            except FileExistsError:
                continue
        else:
            raise ValueError("Could not find a free name for the copy")

        def copy_files():
            # Links could point outside the project or back into it; do not copy them.
            def ignore_links(directory, names):
                return [name for name in names if (Path(directory) / name).is_symlink()]
            shutil.copytree(source, destination, dirs_exist_ok=True, ignore=ignore_links)
            config_path = destination / "config.json"
            config = json.loads(config_path.read_text(encoding="utf-8"))
            config["name"] = project["name"] + suffix
            config["metadata"] = project.get("metadata") or {}
            config["created_at"] = datetime.now(timezone.utc).isoformat()
            config_path.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")
            # A copied in-progress session must not appear to still be running.
            for checkpoint in (destination / "sessions").glob("*/checkpoint.json"):
                data = json.loads(checkpoint.read_text(encoding="utf-8"))
                if data.get("status") == "in_progress":
                    data["status"] = "paused"
                    checkpoint.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

        try:
            await asyncio.to_thread(copy_files)
        except Exception:
            await asyncio.to_thread(shutil.rmtree, destination)
            raise
        # Keep the copied folder if database registration fails, so no user data is deleted.
        return await self.open_project(str(destination))

    async def delete_project(self, project_id: str) -> bool:
        """Delete a project from DB (does NOT delete filesystem)."""
        conn = await self.db.connect()
        cursor = await conn.execute(
            "DELETE FROM projects WHERE id = ?", (project_id,)
        )
        await conn.commit()
        deleted = cursor.rowcount > 0
        if deleted:
            logger.info(f"Project deleted: {project_id}")
        return deleted

    async def open_project(self, root_path: str) -> dict | None:
        """Open an existing project by its root path.
        Reads config.json and registers in DB if not already there.
        If project already in DB, returns it even if config.json is missing.
        """
        root = Path(root_path).expanduser().resolve()
        if not root.is_dir():
            raise ValueError("Project folder does not exist; select the folder containing config.json")
        config_path = root / "config.json"
        config = None
        if config_path.exists():
            try:
                config = json.loads(config_path.read_text(encoding="utf-8-sig"))
            except (ValueError, OSError) as e:
                raise ValueError("Cannot read project config.json") from e
            if (not isinstance(config, dict) or not isinstance(config.get("name"), str)
                    or not config["name"].strip()
                    or any(not isinstance(config.get(k, ""), str) for k in ("source_lang", "target_lang"))
                    or not isinstance(config.get("metadata", {}), dict)):
                raise ValueError("Invalid project config.json: name, languages or metadata")

        conn = await self.db.connect()
        cursor = await conn.execute("SELECT * FROM projects")
        rows = await cursor.fetchall()
        existing = next((row for row in rows if os.path.normcase(str(Path(row["root_path"]).resolve())) == os.path.normcase(str(root))), None)

        # Project in DB but config.json missing — recreate it from DB data and return
        if existing and not config_path.exists():
            row = dict(existing)
            logger.warning(f"Project '{row['name']}' in DB but config.json missing at {root_path}, recreating from DB")
            # Recreate config.json from DB record so future opens work cleanly
            config_data = {
                "name": row["name"],
                "source_lang": row.get("source_lang", ""),
                "target_lang": row.get("target_lang", "vi"),
                "metadata": json.loads(row.get("metadata", "{}") or "{}"),
            }
            config_path.parent.mkdir(parents=True, exist_ok=True)
            config_path.write_text(json.dumps(config_data, ensure_ascii=False, indent=2), encoding="utf-8")
            # Ensure memory dir exists
            memory_dir = root / "memory"
            if not memory_dir.exists():
                memory_dir.mkdir(parents=True, exist_ok=True)
            return self._parse_row(row)

        # Config.json required for new projects or to refresh existing data
        if not config_path.exists():
            logger.error(f"No config.json found at {root_path}")
            return None

        if existing:
            row = dict(existing)
            now = datetime.now(timezone.utc).isoformat()
            await conn.execute(
                "UPDATE projects SET name = ?, source_lang = ?, target_lang = ?, updated_at = ? WHERE id = ?",
                (
                    config.get("name", row["name"]),
                    config.get("source_lang", row.get("source_lang", "")),
                    config.get("target_lang", row.get("target_lang", "vi")),
                    now,
                    row["id"],
                ),
            )
            await conn.commit()

            # Ensure memory file records exist (may be missing if DB was rebuilt)
            memory_dir = root / "memory"
            if not memory_dir.exists():
                memory_dir.mkdir(parents=True, exist_ok=True)
            for filename in MEMORY_FILES:
                mpath = memory_dir / filename
                if not mpath.exists():
                    mpath.touch()
                    if filename.endswith(".json"):
                        mpath.write_text("{}", encoding="utf-8")
                    elif filename.endswith(".md"):
                        mpath.write_text(f"# {filename.replace('.md', '').replace('-', ' ').title()}\n\n", encoding="utf-8")
                # Only insert if not already in DB
                cur = await conn.execute(
                    "SELECT id FROM memory_files WHERE project_id = ? AND memory_type = ?",
                    (row["id"], filename.replace(".md", "").replace(".json", "")),
                )
                existing_mem = await cur.fetchone()
                if not existing_mem:
                    memory_id = str(uuid.uuid4())
                    await conn.execute(
                        """INSERT INTO memory_files (id, project_id, memory_type, file_path, updated_at)
                           VALUES (?, ?, ?, ?, ?)""",
                        (memory_id, row["id"],
                         filename.replace(".md", "").replace(".json", ""),
                         str(mpath.absolute()), now),
                    )
            await conn.commit()

            row["name"] = config.get("name", row["name"])
            row["source_lang"] = config.get("source_lang", row.get("source_lang", ""))
            row["target_lang"] = config.get("target_lang", row.get("target_lang", "vi"))
            row["updated_at"] = now
            logger.info(f"Project re-opened: {row['name']} ({row['id']})")
            return self._parse_row(row)

        # Register new project from existing folder
        project_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        metadata = config.get("metadata", {})
        source_lang = config.get("source_lang", "")
        target_lang = config.get("target_lang", "vi")

        await conn.execute(
            """INSERT INTO projects (id, name, root_path, source_lang, target_lang, metadata, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (project_id, config["name"], str(root.absolute()),
             source_lang, target_lang, json.dumps(metadata), now, now),
        )
        await conn.commit()

        # Register existing memory files on disk (glossary.md, characters.md, etc.)
        memory_dir = root / "memory"
        if not memory_dir.exists():
            memory_dir.mkdir(parents=True, exist_ok=True)
        for filename in MEMORY_FILES:
            mpath = memory_dir / filename
            if not mpath.exists():
                mpath.touch()
                if filename.endswith(".json"):
                    mpath.write_text("{}", encoding="utf-8")
                elif filename.endswith(".md"):
                    mpath.write_text(f"# {filename.replace('.md', '').replace('-', ' ').title()}\n\n", encoding="utf-8")
            memory_id = str(uuid.uuid4())
            memory_type = filename.replace(".md", "").replace(".json", "")
            await conn.execute(
                """INSERT INTO memory_files (id, project_id, memory_type, file_path, updated_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (memory_id, project_id, memory_type,
                 str(mpath.absolute()), now),
            )
        await conn.commit()

        logger.info(f"Existing project registered: {config['name']} ({project_id})")

        return {
            "id": project_id,
            "name": config["name"],
            "root_path": str(root.absolute()),
            "source_lang": source_lang,
            "target_lang": target_lang,
            "metadata": metadata,
            "created_at": now,
            "updated_at": now,
        }

    async def get_memory_files(self, project_id: str) -> list[dict]:
        """Get all memory files for a project."""
        conn = await self.db.connect()
        cursor = await conn.execute(
            "SELECT * FROM memory_files WHERE project_id = ? ORDER BY memory_type",
            (project_id,),
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]

    async def read_memory_file(self, project_id: str, memory_type: str) -> str | None:
        """Read the content of a specific memory file."""
        conn = await self.db.connect()
        cursor = await conn.execute(
            "SELECT * FROM memory_files WHERE project_id = ? AND memory_type = ?",
            (project_id, memory_type),
        )
        row = await cursor.fetchone()
        if row is None:
            return None
        filepath = Path(row["file_path"])
        if filepath.exists():
            return filepath.read_text(encoding="utf-8")
        return row["content"] or ""

    async def update_memory_file(
        self, project_id: str, memory_type: str, content: str
    ) -> bool:
        """Update a memory file on disk and in DB."""
        conn = await self.db.connect()
        cursor = await conn.execute(
            "SELECT * FROM memory_files WHERE project_id = ? AND memory_type = ?",
            (project_id, memory_type),
        )
        row = await cursor.fetchone()
        if row is None:
            return False

        now = datetime.now(timezone.utc).isoformat()
        filepath = Path(row["file_path"])
        filepath.write_text(content, encoding="utf-8")

        await conn.execute(
            "UPDATE memory_files SET content = ?, updated_at = ? WHERE id = ?",
            (content, now, row["id"]),
        )
        await conn.commit()
        logger.debug(f"Memory file updated: {memory_type} for project {project_id}")
        return True

    async def create_session(
        self, project_id: str, source_path: str | None = None
    ) -> dict:
        """Create a new translation session."""
        conn = await self.db.connect()
        session_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()

        await conn.execute(
            """INSERT INTO sessions (id, project_id, status, source_path, created_at)
               VALUES (?, ?, 'pending', ?, ?)""",
            (session_id, project_id, source_path, now),
        )
        await conn.commit()

        logger.info(f"Session created: {session_id} for project {project_id}")
        return {
            "id": session_id,
            "project_id": project_id,
            "status": "pending",
            "source_path": source_path,
            "context_json": {},
            "created_at": now,
            "completed_at": None,
        }

    async def list_sessions(self, project_id: str) -> list[dict]:
        """List all sessions for a project."""
        conn = await self.db.connect()
        cursor = await conn.execute(
            "SELECT * FROM sessions WHERE project_id = ? ORDER BY created_at DESC",
            (project_id,),
        )
        rows = await cursor.fetchall()
        return [self._parse_row(dict(row)) for row in rows]


_project_manager: ProjectManager | None = None


async def get_project_manager() -> ProjectManager:
    """Get or create the global project manager instance."""
    global _project_manager
    if _project_manager is None:
        db = await get_db()
        _project_manager = ProjectManager(db)
    return _project_manager
