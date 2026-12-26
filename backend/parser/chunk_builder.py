"""
Chunk builder — splits parsed content into translation-sized chunks.

Strategies:
- Novel content: split by paragraph, group into chunks of ~N paragraphs
- Subtitle content: group consecutive entries into chunks of ~N entries

Each chunk maintains context for the AI to produce consistent translations.
"""

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger("novelflow.parser.chunk_builder")

_CONTINUATION_START_RE = re.compile(
    r'^(?:She|He|It|They|Her|His|Their|But|So|And|Yet|However|Then|Still|Unpredictable|"|“|「|『|—|- )',
    re.IGNORECASE,
)


def _split_paragraph_batches(paragraphs: list[str], max_items: int) -> list[tuple[int, list[str]]]:
    """Split paragraphs into chunks up to max_items, preferring natural scene breaks
    instead of cutting right before a pronoun/dialogue continuation."""
    batches: list[tuple[int, list[str]]] = []
    n = len(paragraphs)
    i = 0
    while i < n:
        end = min(i + max_items, n)
        if end < n and (end - i) >= 8:
            # Look back up to 4 paragraphs for a clean break where the next paragraph
            # does NOT open with a continuation pronoun or mid-conversation quote.
            best = end
            for cut in range(end, max(i + 6, end - 5), -1):
                nxt = paragraphs[cut].strip()
                prev = paragraphs[cut - 1].strip()
                prev_is_dialogue = prev.startswith(('"', '“', '「', '『', '—'))
                if not _CONTINUATION_START_RE.match(nxt) and not prev_is_dialogue:
                    best = cut
                    break
            end = best
        batches.append((i, paragraphs[i:end]))
        i = end
    return batches


@dataclass
class Chunk:
    """A single translatable chunk."""

    chunk_index: int
    content_type: str  # "paragraph" | "subtitle"
    items: list[dict] = field(default_factory=list)
    context: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "chunk_index": self.chunk_index,
            "content_type": self.content_type,
            "items": self.items,
            "context": self.context,
            "item_count": len(self.items),
        }


class ChunkBuilder:
    """
    Builds translation chunks from parsed content.

    For novels: groups paragraphs into chunks of ~max_items, maintaining chapter boundaries.
    For subtitles: groups consecutive entries into chunks of ~max_items.
    """

    def __init__(self, max_items: int = 20):
        """
        Args:
            max_items: Maximum paragraphs/entries per chunk.
                       ~20 paragraphs ≈ 500-1500 tokens for typical Japanese text.
        """
        self.max_items = max_items

    def from_epub(self, parsed: dict) -> dict:
        """
        Build chunks from parsed EPUB content.

        Each chapter's paragraphs are grouped into chunks.
        Chunks don't cross chapter boundaries.
        """
        all_chunks: list[Chunk] = []
        chunk_index = 0

        for chapter in parsed.get("chapters", []):
            paragraphs = chapter.get("paragraphs", [])
            chapter_title = chapter.get("title", "")

            for i in range(0, len(paragraphs), self.max_items):
                batch = paragraphs[i : i + self.max_items]
                items = [
                    {
                        "type": "paragraph",
                        "chapter": chapter_title,
                        "text": p,
                    }
                    for p in batch
                ]

                chunk = Chunk(
                    chunk_index=chunk_index,
                    content_type="novel",
                    items=items,
                    context={
                        "source": "epub",
                        "title": parsed.get("title", ""),
                        "chapter": chapter_title,
                        "paragraph_range": f"{i + 1}-{i + len(batch)}",
                    },
                )
                all_chunks.append(chunk)
                chunk_index += 1

        logger.info(
            f"Built {len(all_chunks)} novel chunks "
            f"from {len(parsed.get('chapters', []))} chapters"
        )

        return {
            "chunks": [c.to_dict() for c in all_chunks],
            "total_chunks": len(all_chunks),
            "content_type": "novel",
        }

    def from_txt(self, parsed: dict) -> dict:
        """
        Build chunks from parsed plain text.

        Groups paragraphs into chunks of max_items.
        """
        paragraphs = parsed.get("paragraphs", [])
        chunks: list[Chunk] = []

        for i, batch in _split_paragraph_batches(paragraphs, self.max_items):
            items = [
                {"type": "paragraph", "text": p}
                for p in batch
            ]

            chunk = Chunk(
                chunk_index=len(chunks),
                content_type="novel",
                items=items,
                context={
                    "source": "txt",
                    "paragraph_range": f"{i + 1}-{i + len(batch)}",
                },
            )
            chunks.append(chunk)

        logger.info(f"Built {len(chunks)} text chunks from {len(paragraphs)} paragraphs")

        return {
            "chunks": [c.to_dict() for c in chunks],
            "total_chunks": len(chunks),
            "content_type": "novel",
        }

    def from_subtitles(
        self,
        parsed: dict,
        subtitle_type: str = "srt",
    ) -> dict:
        """
        Build chunks from parsed subtitle content (SRT/ASS).

        Groups consecutive entries into chunks.
        Preserves character names and timestamps for context.
        """
        entries = parsed.get("entries", [])
        chunks: list[Chunk] = []

        # Detect speaking characters from ASS name field
        speakers: set[str] = set()
        for e in entries:
            name = e.get("name", "").strip()
            if name:
                speakers.add(name)

        for i in range(0, len(entries), self.max_items):
            batch = entries[i : i + self.max_items]
            items = [
                {
                    "type": "subtitle",
                    "index": e.get("index", i + j),
                    "start": e.get("start", ""),
                    "end": e.get("end", ""),
                    "text": e.get("text", ""),
                    "speaker": e.get("name", ""),
                }
                for j, e in enumerate(batch)
            ]

            chunk = Chunk(
                chunk_index=len(chunks),
                content_type="subtitle",
                items=items,
                context={
                    "source": subtitle_type,
                    "entry_range": f"{i + 1}-{i + len(batch)}",
                    "total_entries": len(entries),
                    "speakers": sorted(speakers) if speakers else [],
                },
            )
            chunks.append(chunk)

        logger.info(
            f"Built {len(chunks)} subtitle chunks from {len(entries)} entries"
        )

        return {
            "chunks": [c.to_dict() for c in chunks],
            "total_chunks": len(chunks),
            "content_type": "subtitle",
            "subtitle_format": subtitle_type,
        }
    def from_items(
        self,
        parsed: dict,
        content_type: str = "game",
    ) -> dict:
        """
        Build chunks from a flat list of items (used by game/docs parsers).

        Items have shape {"i": int, "text": str, "key": str|None}.
        Groups items into chunks of max_items.
        """
        items = parsed.get("items", [])
        chunks: list[Chunk] = []

        for i in range(0, len(items), self.max_items):
            batch = items[i : i + self.max_items]
            chunk = Chunk(
                chunk_index=len(chunks),
                content_type=content_type,
                items=batch,
                context={
                    "source": content_type,
                    "item_range": f"{i + 1}-{i + len(batch)}",
                },
            )
            chunks.append(chunk)

        logger.info(f"Built {len(chunks)} {content_type} chunks from {len(items)} items")
        return {
            "chunks": [c.to_dict() for c in chunks],
            "total_chunks": len(chunks),
            "content_type": content_type,
        }


    def save_json(self, data: dict, output_path: Path) -> Path:
        """Save chunk data as JSON to the project source directory."""
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        logger.info(f"Chunks saved to {output_path}")
        return output_path

    def load_json(self, path: Path) -> dict:
        """Load chunk data from JSON."""
        return json.loads(path.read_text(encoding="utf-8"))
