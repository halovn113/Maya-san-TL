"""Atomic file revisions and compare-and-swap publishing. No memory or usage reset."""
import hashlib
import json
import os
import re
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path


def safe_id(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", value):
        raise ValueError("Invalid file or revision ID")
    return value


def output_path(root: Path, file_id: str) -> Path:
    return root / "translated" / f"{safe_id(file_id)}_translated.json"


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ""


def atomic_write(path: Path, content: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(content)
        os.replace(temporary, path)
    finally:
        if temporary and temporary.exists():
            temporary.unlink()


def revisions(root: Path, file_id: str) -> list[dict]:
    directory = root / "translated" / "revisions" / safe_id(file_id)
    result = []
    for path in sorted(directory.glob("*.json"), reverse=True):
        data = json.loads(path.read_text(encoding="utf-8"))
        result.append({key: data.get(key, "") for key in ("id", "created_at", "action", "target_lang")})
    return result


def publish(root: Path, file_id: str, content: bytes, expected_hash: str,
            source_hash: str, action: str, target_lang: str) -> bool:
    path = output_path(root, file_id)
    if file_hash(path) != expected_hash or file_hash(root / "source" / f"{file_id}_chunks.json") != source_hash:
        raise ValueError("Source or translation changed while this task ran. Result remains staged; refresh before retrying.")
    if path.exists() and path.read_bytes() == content:
        return False
    if path.exists():
        raw = path.read_bytes()
        json.loads(raw)  # validate before saving an opaque revision
        revision_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "_" + uuid.uuid4().hex[:12]
        snapshot = {"id": revision_id, "created_at": datetime.now(timezone.utc).isoformat(),
                    "action": action, "target_lang": target_lang, "source_hash": source_hash,
                    "content_hash": hashlib.sha256(raw).hexdigest(),
                    "raw_content": raw.decode("utf-8")}
        atomic_write(root / "translated" / "revisions" / safe_id(file_id) / f"{revision_id}.json",
                     json.dumps(snapshot, ensure_ascii=False).encode("utf-8"))
    atomic_write(path, content)
    return True


def restore(root: Path, file_id: str, revision_id: str, expected_hash: str):
    snapshot = json.loads((root / "translated" / "revisions" / safe_id(file_id) / f"{safe_id(revision_id)}.json").read_text(encoding="utf-8"))
    content = snapshot["raw_content"].encode("utf-8")
    if hashlib.sha256(content).hexdigest() != snapshot["content_hash"]:
        raise ValueError("Revision content is corrupt")
    source_hash = file_hash(root / "source" / f"{file_id}_chunks.json")
    if source_hash != snapshot["source_hash"]:
        raise ValueError("Source changed; cannot restore this revision")
    publish(root, file_id, content, expected_hash, source_hash, "restore", snapshot.get("target_lang", ""))
