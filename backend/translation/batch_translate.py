"""
Batch Translation - async bulk translation via provider Batch API.

Supports Anthropic Message Batches (v1) and OpenAI Batches (v1).
Flow:
  1. prepare: collect all uncached items across all chunks
  2. submit: build requests (custom_id = chunk_id + item_idx) → submit_batch
  3. poll: poll provider until done → write cache → assemble output

Job persistence: project/knowledge/cache/batch_jobs.json
"""

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from director.ai_provider import AiConfig, RoleConfig, create_provider_from_role
from knowledge.knowledge_compiler import KnowledgeCompiler
from memory.version_tracker import VersionTracker
from translation.translation_cache import TranslationCache
from translator.translator_ai import (
    _build_system_prompt as _build_sys_prompt,
    _build_user_block,
    _lang_name,
)

logger = logging.getLogger("novelflow.translation.batch")

BATCH_JOBS_FILE = "batch_jobs.json"


@dataclass
class BatchJob:
    batch_id: str
    provider: str
    project_id: str
    file_id: str
    status: str  # "submitted" | "in_progress" | "completed" | "failed" | "cancelled"
    created_at: str
    updated_at: str
    total_items: int = 0
    completed_items: int = 0
    failed_items: int = 0
    mapping: dict[str, dict] = field(default_factory=dict)  # custom_id -> {chunk_id, item_idx, text, versions}
    result: dict = field(default_factory=dict)
    error: str = ""

    def to_dict(self) -> dict:
        return {
            "batch_id": self.batch_id,
            "provider": self.provider,
            "project_id": self.project_id,
            "file_id": self.file_id,
            "status": self.status,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "total_items": self.total_items,
            "completed_items": self.completed_items,
            "failed_items": self.failed_items,
            "mapping": self.mapping,
            "result": self.result,
            "error": self.error,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "BatchJob":
        return cls(
            batch_id=data.get("batch_id", ""),
            provider=data.get("provider", ""),
            project_id=data.get("project_id", ""),
            file_id=data.get("file_id", ""),
            status=data.get("status", "submitted"),
            created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at", ""),
            total_items=data.get("total_items", 0),
            completed_items=data.get("completed_items", 0),
            failed_items=data.get("failed_items", 0),
            mapping=data.get("mapping", {}),
            result=data.get("result", {}),
            error=data.get("error", ""),
        )


class BatchTranslator:
    """Orchestrates batch translation for an entire file."""

    def __init__(
        self,
        project_root: Path,
        ai_config: AiConfig,
        target_lang: str = "vi",
        content_type: str = "novel",
        rule_id: str = "",
    ):
        self.project_root = project_root
        self.ai_config = ai_config
        self.target_lang = target_lang
        self.content_type = content_type
        self.rule_id = rule_id
        self.compiler = KnowledgeCompiler(project_root, target_lang=target_lang, content_type=content_type)
        self.cache = TranslationCache(project_root)
        self.versions = VersionTracker(project_root)
        self._jobs_path = project_root / "knowledge" / "cache" / BATCH_JOBS_FILE
        self._jobs_path.parent.mkdir(parents=True, exist_ok=True)

    # ─── Provider helpers ──────────────────────────────────────

    def _get_provider(self):
        rc = self.ai_config.get_role_config("translator")
        return create_provider_from_role(rc)

    def supports_batch(self) -> bool:
        try:
            return self._get_provider().supports_batch()
        except Exception:
            return False

    # ─── Job persistence ───────────────────────────────────────

    def _load_jobs(self) -> dict[str, BatchJob]:
        if not self._jobs_path.exists():
            return {}
        try:
            raw = json.loads(self._jobs_path.read_text(encoding="utf-8"))
            return {k: BatchJob.from_dict(v) for k, v in raw.items()}
        except Exception as e:
            logger.warning(f"Failed to load batch jobs: {e}")
            return {}

    def _save_jobs(self, jobs: dict[str, BatchJob]):
        data = {k: v.to_dict() for k, v in jobs.items()}
        self._jobs_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    def list_jobs(self) -> list[BatchJob]:
        jobs = self._load_jobs()
        return sorted(jobs.values(), key=lambda j: j.created_at, reverse=True)

    def get_job(self, batch_id: str) -> Optional[BatchJob]:
        return self._load_jobs().get(batch_id)

    # ─── Prepare requests ────────────────────────────────────

    def _build_system_prompt(self, context: str, glossary: str, characters: str,
                             honorific_rule: str, style_guide: str, custom_rule: str) -> str:
        # Batch API path: one self-contained prompt per request (caching isn't the
        # goal here). Combine the static system prompt with the per-request
        # context/glossary/characters block, preserving the prior behaviour.
        tgt_name = _lang_name(self.target_lang)
        system = _build_sys_prompt(
            target_lang=tgt_name, genre="",
            honorific_rule=honorific_rule, name_rule="preserve original order",
            style_guide=style_guide, custom_rule=custom_rule,
        )
        user_block = _build_user_block(context, glossary, characters)
        return f"{system}\n\n{user_block}" if user_block else system

    def prepare(
        self,
        file_id: str,
        chunks: list[dict],
    ) -> tuple[list[dict], dict[str, dict]]:
        """
        Collect all uncached items across chunks and build batch requests.

        Returns:
            (requests, mapping) where requests = list of {"custom_id": ..., "params": {...}}
            and mapping = dict custom_id -> {chunk_id, item_idx, text, versions}
        """
        versions = self.versions.get_versions()
        requests: list[dict] = []
        mapping: dict[str, dict] = {}

        for chunk in chunks:
            chunk_id = chunk.get("id", "")
            items = chunk.get("items", [])
            chunk_text = chunk.get("text") or " ".join(it.get("text", "") for it in items)
            ch_no = self._chunk_chapter(chunk)

            # Build context per chunk (same as realtime)
            context, metadata, compiler_output = self.compiler.build_for_prompt(
                chunk_text=chunk_text,
                chunk_id=chunk_id,
                current_chapter=ch_no,
            )
            glossary = self._format_glossary(metadata, compiler_output)
            characters = self._format_characters(metadata, compiler_output)
            style_guide = self.compiler.style.get_for_prompt()
            honorific_rule = self.compiler.style.get_honorific_rule()
            custom_rule = self._load_custom_rule()

            system_prompt = self._build_system_prompt(
                context=context, glossary=glossary, characters=characters,
                honorific_rule=honorific_rule, style_guide=style_guide, custom_rule=custom_rule,
            )

            for item_idx, item in enumerate(items):
                item_text = item.get("text", "")
                if not item_text:
                    continue
                cached = self.cache.get(
                    chunk_text=item_text,
                    dictionary_version=versions["dictionary"],
                    wiki_version=versions["wiki"],
                    style_version=versions["style"],
                )
                if cached:
                    continue

                custom_id = f"{chunk_id}_item_{item_idx}"
                mapping[custom_id] = {
                    "chunk_id": chunk_id,
                    "item_idx": item_idx,
                    "text": item_text,
                    "versions": dict(versions),
                }

                # Build Anthropic/OpenAI compatible params
                rc = self.ai_config.get_role_config("translator")
                effective_temp = rc.temperature if rc.temperature != 0.3 else 0.6
                max_tok = max(len(item_text) * 3, 256)

                params = {
                    "model": rc.model or self.ai_config.model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": item_text},
                    ],
                    "temperature": effective_temp,
                    "max_tokens": max_tok,
                }

                # Anthropic uses "system" top-level, not inside messages
                if rc.provider == "anthropic" or getattr(rc, "api_format", "openai") == "anthropic":
                    params = {
                        "model": rc.model or self.ai_config.model,
                        "system": system_prompt,
                        "messages": [{"role": "user", "content": item_text}],
                        "temperature": effective_temp,
                        "max_tokens": max_tok,
                    }
                    if rc.top_p != 1.0:
                        params["top_p"] = rc.top_p
                    if rc.stop:
                        params["stop_sequences"] = rc.stop

                requests.append({"custom_id": custom_id, "params": params})

        logger.info(f"Batch prepare: {len(requests)} uncached items across {len(chunks)} chunks")
        return requests, mapping

    # ─── Submit ──────────────────────────────────────────────

    async def submit(
        self,
        file_id: str,
        chunks: list[dict],
    ) -> BatchJob:
        """Submit a batch job for all uncached items in a file."""
        requests, mapping = self.prepare(file_id, chunks)
        if not requests:
            logger.info("Batch submit: all items cached, nothing to submit")
            return BatchJob(
                batch_id="",
                provider="",
                project_id=str(self.project_root),
                file_id=file_id,
                status="completed",
                created_at=datetime.now(timezone.utc).isoformat(),
                updated_at=datetime.now(timezone.utc).isoformat(),
                total_items=0,
                completed_items=0,
                failed_items=0,
                mapping={},
                result={"message": "All items already cached"},
            )

        provider = self._get_provider()
        if not provider.supports_batch():
            raise RuntimeError(f"Provider {self.ai_config.get_role_config('translator').provider} does not support batch API")

        batch_id = await provider.submit_batch(requests)
        rc = self.ai_config.get_role_config("translator")

        job = BatchJob(
            batch_id=batch_id,
            provider=rc.provider,
            project_id=str(self.project_root),
            file_id=file_id,
            status="submitted",
            created_at=datetime.now(timezone.utc).isoformat(),
            updated_at=datetime.now(timezone.utc).isoformat(),
            total_items=len(requests),
            completed_items=0,
            failed_items=0,
            mapping=mapping,
        )
        jobs = self._load_jobs()
        jobs[batch_id] = job
        self._save_jobs(jobs)
        logger.info(f"Batch submitted: {batch_id} ({len(requests)} items)")
        return job

    # ─── Poll & write results ─────────────────────────────────

    async def poll(self, batch_id: str) -> BatchJob:
        """Poll a batch job and update status. If completed, write cache."""
        jobs = self._load_jobs()
        job = jobs.get(batch_id)
        if not job:
            raise ValueError(f"Batch job not found: {batch_id}")

        if job.status in ("completed", "failed", "cancelled"):
            return job

        provider = self._get_provider()
        try:
            poll_result = await provider.poll_batch(batch_id)
        except Exception as e:
            job.status = "failed"
            job.error = str(e)
            job.updated_at = datetime.now(timezone.utc).isoformat()
            jobs[batch_id] = job
            self._save_jobs(jobs)
            raise

        raw_status = poll_result.get("status", "unknown")
        # Map provider statuses to ours
        if raw_status in ("in_progress", "validating", "in_progress"):
            job.status = "in_progress"
        elif raw_status in ("ended", "completed"):
            job.status = "completed"
        elif raw_status in ("canceling", "cancelling"):
            job.status = "cancelled"
        elif raw_status in ("failed", "expired"):
            job.status = "failed"
        else:
            job.status = raw_status

        job.updated_at = datetime.now(timezone.utc).isoformat()

        results = poll_result.get("results")
        if results and job.status == "completed":
            job.completed_items = 0
            job.failed_items = 0
            for entry in results:
                custom_id = entry.get("custom_id", "")
                output = entry.get("output")
                error = entry.get("error")
                info = job.mapping.get(custom_id)
                if not info:
                    logger.warning(f"Batch result unknown custom_id: {custom_id}")
                    continue
                if error or output is None:
                    job.failed_items += 1
                    logger.warning(f"Batch item failed {custom_id}: {error}")
                    continue
                # Write cache
                self.cache.set(
                    chunk_text=info["text"],
                    translation=output,
                    dictionary_version=info["versions"]["dictionary"],
                    wiki_version=info["versions"]["wiki"],
                    style_version=info["versions"]["style"],
                    chunk_id=info["chunk_id"],
                )
                job.completed_items += 1

        jobs[batch_id] = job
        self._save_jobs(jobs)
        logger.info(f"Batch poll {batch_id}: {job.status} ({job.completed_items}/{job.total_items})")
        return job

    # ─── Assemble translated output ────────────────────────────

    def assemble_translated_chunks(self, file_id: str, chunks: list[dict]) -> list[dict]:
        """Assemble final translated chunks using cache (after batch or mixed)."""
        versions = self.versions.get_versions()
        out_chunks = []
        for chunk in chunks:
            chunk_id = chunk.get("id", "")
            items = chunk.get("items", [])
            out_items = []
            for item in items:
                text = item.get("text", "")
                if not text:
                    out_items.append({**item, "translation": "", "model": "cache"})
                    continue
                cached = self.cache.get(
                    chunk_text=text,
                    dictionary_version=versions["dictionary"],
                    wiki_version=versions["wiki"],
                    style_version=versions["style"],
                )
                out_items.append({
                    **item,
                    "translation": cached or "",
                    "model": "batch" if cached else "",
                })
            out_chunks.append({**chunk, "items": out_items})
        return out_chunks

    # ─── Format helpers (mirrors TranslationLoop) ─────────────

    def _format_glossary(self, metadata: dict, compiler_output=None) -> str:
        if compiler_output is not None:
            terms = getattr(compiler_output, 'relevant_dictionary', [])
        else:
            terms = metadata.get("relevant_dictionary", [])
        if not terms:
            return ""
        lines = ["Key terms:"]
        for term in terms[:15]:
            locked = " [LOCKED]" if term.get("locked") else ""
            category = term.get("category", "general")
            if category == "title":
                lines.append(f"- **{term['source']} → {term['target']}** [TITLE]{locked}")
            elif category == "name":
                lines.append(f"- {term['source']} → {term['target']} [NAME]{locked}")
            elif category == "place":
                lines.append(f"- {term['source']} → {term['target']} [PLACE]{locked}")
            else:
                lines.append(f"- {term['source']} → {term['target']}{locked}")
        return "\n".join(lines)

    def _format_characters(self, metadata: dict, compiler_output=None) -> str:
        if compiler_output is not None:
            entities = getattr(compiler_output, 'relevant_wiki', [])
        else:
            entities = metadata.get("relevant_wiki", [])
        if not entities:
            return ""
        lines = []
        for entity in entities[:5]:
            name = entity.get("name", "")
            role = entity.get("role", "")
            speech_parts = []
            speech = entity.get("speech_pattern", "")
            if speech:
                speech_parts.append(speech)
            voice = entity.get("voice_profile", "")
            if voice:
                speech_parts.append(f"giọng: {voice}")
            self_term = entity.get("self_term", "")
            if self_term:
                speech_parts.append(f'tự xưng "{self_term}"')
            address = entity.get("address_default", "")
            if address:
                speech_parts.append(f'gọi người khác "{address}"')
            desc = f"({' · '.join(speech_parts)})" if speech_parts else ""
            lines.append(f"- **{name}**: {role} {desc}".strip())
        return "\n".join(lines)

    def _load_custom_rule(self) -> str:
        if not self.rule_id:
            return ""
        try:
            rules_path = self.project_root / "memory" / "rules.json"
            if rules_path.exists():
                data = json.loads(rules_path.read_text(encoding="utf-8"))
                for r in data.get("rules", []):
                    if r.get("id") == self.rule_id:
                        return r.get("content", "")
        except Exception as e:
            logger.debug(f"Failed to load custom rule: {e}")
        return ""

    @staticmethod
    def _chunk_chapter(chunk: dict) -> int:
        meta = chunk.get("metadata", {})
        if isinstance(meta, dict):
            ch = meta.get("chapter")
            if ch is not None:
                try:
                    return int(ch)
                except Exception:
                    pass
        return chunk.get("chapter_index", 0) + 1
