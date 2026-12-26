"""
Migration script — migrate existing project learning sessions to global store.

Scans all projects' learning/sessions/*.json, extracts entries with
scope_lang + scope_genre tags, and adds them to the global learning store.

Usage:
    python backend/scripts/migrate_learning_to_global.py

Run this once after deploying the global learning feature.
"""

import json
import logging
import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from knowledge import get_global_learning_manager

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("migrate_learning_to_global")


def find_project_roots(data_dir: Path) -> list[Path]:
    """Find all project roots by scanning the projects database."""
    db_path = data_dir / "novelflow.db"
    if not db_path.exists():
        logger.warning(f"Database not found at {db_path}")
        return []

    # Try to read project paths from DB
    import sqlite3
    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT root_path FROM projects")
        roots = [Path(row[0]) for row in cursor.fetchall()]
    except sqlite3.OperationalError:
        logger.warning("Could not query projects table")
        roots = []
    conn.close()
    return roots


def migrate_project_sessions(project_root: Path, gl_mgr) -> dict:
    """Migrate all learning sessions from a project to global store."""
    learning_dir = project_root / "learning"
    sessions_dir = learning_dir / "sessions"

    if not sessions_dir.exists():
        return {"project": str(project_root.name), "sessions_found": 0, "migrated": {"terms": 0, "patterns": 0, "styles": 0}}

    stats = {"project": str(project_root.name), "sessions_found": 0, "migrated": {"terms": 0, "patterns": 0, "styles": 0}}

    for session_file in sorted(sessions_dir.glob("*.json")):
        try:
            session = json.loads(session_file.read_text(encoding="utf-8"))
        except Exception as e:
            logger.warning(f"  Failed to read {session_file}: {e}")
            continue

        if session.get("status") != "applied":
            continue

        stats["sessions_found"] += 1
        session_id = session["id"]

        # Check if already migrated
        existing_sessions = gl_mgr.get_sessions()
        if any(s["id"] == session_id for s in existing_sessions):
            logger.info(f"  Session {session_id} already migrated, skipping")
            continue

        source_lang = session.get("source_lang", "unk")
        target_lang = session.get("target_lang", "vi")
        genre = session.get("genre", "other")
        lang_pair = f"{source_lang}→{target_lang}"
        source_project = project_root.name

        # Load staging data if it exists
        staging_path = learning_dir / "staging" / f"{session_id}.json"
        staging = {}
        if staging_path.exists():
            try:
                staging = json.loads(staging_path.read_text(encoding="utf-8"))
            except Exception:
                pass

        if not staging:
            logger.info(f"  Session {session_id}: no staging data found, skipping")
            continue

        added_terms = 0
        added_patterns = 0
        added_styles = 0

        # Migrate terms
        for term in staging.get("terms", []):
            gl_mgr.add_term({
                "source": term.get("source", ""),
                "target": term.get("target", term.get(f"{target_lang}_form", "")),
                "category": term.get("category", "general"),
                "scope_lang": lang_pair,
                "scope_genre": genre,
                "confidence": term.get("confidence", "medium"),
                "source_session": session_id,
                "source_project": source_project,
            })
            added_terms += 1

        # Migrate name conventions → terms
        for name in staging.get("name_conventions", []):
            source = name.get("original_form", "")
            target = name.get(f"{target_lang}_form", "")
            if source and target:
                gl_mgr.add_term({
                    "source": source,
                    "target": target,
                    "category": name.get("type", "general"),
                    "scope_lang": lang_pair,
                    "scope_genre": genre,
                    "confidence": "high",
                    "source_session": session_id,
                    "source_project": source_project,
                })
                added_terms += 1

        # Migrate patterns
        for pattern in staging.get("translation_patterns", staging.get("style_patterns", [])):
            note = pattern.get("note", pattern.get("description", ""))
            content = pattern.get('source_pattern', pattern.get('pattern', ''))
            gl_mgr.add_pattern({
                "aspect": "translation_pattern",
                "source_pattern": pattern.get("source_pattern", pattern.get("pattern", "")),
                "target_pattern": pattern.get("target_pattern", pattern.get("note", "")),
                "note": note,
                "scope_lang": lang_pair,
                "scope_genre": genre,
                "confidence": pattern.get("confidence", "medium"),
                "source_session": session_id,
                "source_project": source_project,
            })
            added_patterns += 1

        # Migrate style observations
        for obs in staging.get("style_observations", []):
            desc = obs.get("description", "")
            if desc:
                gl_mgr.add_style({
                    "aspect": obs.get("aspect", "general"),
                    "content": desc,
                    "note": obs.get("example", ""),
                    "scope_lang": lang_pair,
                    "scope_genre": genre,
                    "source_session": session_id,
                    "source_project": source_project,
                })
                added_styles += 1

        # Record session metadata
        gl_mgr.add_session({
            "id": session_id,
            "source_project": source_project,
            "source_lang": source_lang,
            "target_lang": target_lang,
            "genre": genre,
            "translation_style": session.get("translation_style", ""),
            "register": session.get("register", "mixed"),
            "terms_applied": added_terms,
            "patterns_applied": added_patterns,
            "styles_applied": added_styles,
            "applied_at": session.get("stats", {}).get("applied_at", session.get("created_at", "")),
            "status": "applied",
            "migrated": True,
        })

        stats["migrated"]["terms"] += added_terms
        stats["migrated"]["patterns"] += added_patterns
        stats["migrated"]["styles"] += added_styles

        logger.info(f"  Session {session_id}: migrated {added_terms} terms, {added_patterns} patterns, {added_styles} styles")

    return stats


def main():
    """Main migration entry point."""
    # Data directory
    data_dir = Path(__file__).parent.parent / "data"
    if not data_dir.exists():
        logger.error(f"Data directory not found: {data_dir}")
        return

    gl_mgr = get_global_learning_manager()

    # Find all project roots
    project_roots = find_project_roots(data_dir)
    logger.info(f"Found {len(project_roots)} projects")

    total_stats = {"projects": 0, "sessions": 0, "terms": 0, "patterns": 0, "styles": 0}

    for root in project_roots:
        if not root.exists():
            logger.warning(f"  Project root does not exist: {root}")
            continue

        stats = migrate_project_sessions(root, gl_mgr)
        total_stats["projects"] += 1
        total_stats["sessions"] += stats["sessions_found"]
        total_stats["terms"] += stats["migrated"]["terms"]
        total_stats["patterns"] += stats["migrated"]["patterns"]
        total_stats["styles"] += stats["migrated"]["styles"]

        if stats["sessions_found"] > 0:
            logger.info(f"  {stats['project']}: {stats['sessions_found']} sessions → {stats['migrated']}")

    logger.info(f"Migration complete!")
    logger.info(f"  Projects scanned: {total_stats['projects']}")
    logger.info(f"  Sessions migrated: {total_stats['sessions']}")
    logger.info(f"  Terms added: {total_stats['terms']}")
    logger.info(f"  Patterns added: {total_stats['patterns']}")
    logger.info(f"  Styles added: {total_stats['styles']}")


if __name__ == "__main__":
    main()
