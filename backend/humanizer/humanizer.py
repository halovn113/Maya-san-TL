"""
Humanizer — post-translation editing pass.

Reads translated output (_translated.json), sends each chunk's items to AI
for naturalization, and writes back the polished translations.

Rules (from spec):
- Keep MEANING identical. Do not add/remove information.
- Improve fluency: fix stiff phrasing, awkward word order, unnatural rhythm.
- Apply address/pronoun conventions + locked glossary CONSISTENTLY.
- LOCKED terms must appear EXACTLY as given — never change them.
- Return EXACTLY one revised line per input line, same order.
- Do NOT merge/split lines (subtitle timing depends on it).
"""

import asyncio
import json
import logging
import re
from pathlib import Path

logger = logging.getLogger("novelflow.humanizer")


_DIALOGUE_MARKERS = ('"', '“', '”', '「', '」', '『', '』')
_CALQUE_RE = re.compile(
    r"\b(bị\s+bao\s+phủ\s+bởi|được\s+làm\s+bởi|một\s+cách\s+\w+|không\s+thể\s+không|ánh\s+mắt\s+rơi\s+lên|của\s+mình)\b",
    re.IGNORECASE,
)


def needs_polish(source: str, draft: str) -> bool:
    """Heuristic filter for selective humanization (~40-65% token savings).

    Polishes dialogue lines, complex prose (>=90 chars), and lines containing
    common translationese calques; skips short clean narration lines.
    """
    text = (draft or "").strip()
    if not text:
        return False
    if len(text) >= 90:
        return True
    if any(m in text for m in _DIALOGUE_MARKERS) or any(m in (source or "") for m in _DIALOGUE_MARKERS):
        return True
    if text.startswith(("—", "- ", "– ")):
        return True
    return bool(_CALQUE_RE.search(text))


class Humanizer:
    """Post-translation editor that polishes draft translations for naturalness."""

    def __init__(
        self,
        project_root: Path,
        ai_config,
        target_lang: str = "vi",
        content_type: str = "novel",
        rule_id: str = "",
        selective: bool = False,
    ):
        self._root = project_root
        self._target_lang = target_lang
        self._content_type = content_type
        self._selective = selective
        self._custom_rule = ""
        if rule_id:
            try:
                from memory.rules import RuleManager
                rm = RuleManager(project_root, target_lang=target_lang)
                rule = rm.get(rule_id)
                if rule:
                    self._custom_rule = rm.compile(rule)
            except Exception:
                pass

        # Lazy imports to avoid circular imports at module level
        from dataclasses import replace
        from director.ai_provider import create_provider_from_role
        from knowledge import KnowledgeCompiler

        rc = ai_config.get_role_config("translator")
        if getattr(rc, "enable_thinking", None) is None:
            try:
                rc = replace(rc, enable_thinking=False)
            except TypeError:
                pass
        self._provider = create_provider_from_role(rc)
        self._max_parallel = 1 if getattr(rc, "is_local", False) else 4
        self._compiler = KnowledgeCompiler(
            project_root,
            target_lang=target_lang,
            content_type=content_type,
        )

    # ─── Public API ────────────────────────────────────────────

    async def humanize_items(
        self, source_items: list[str], draft_items: list[str], chunk_id: str = "",
        selective: bool | None = None,
    ) -> list[str] | None:
        """Polish one chunk's draft translation. Returns revised lines (same
        length/order as draft_items) or None if the AI call failed — caller
        should keep the draft on None."""
        from translator.text_guards import is_translatable, translation_error
        use_selective = self._selective if selective is None else selective
        eligible = [(i, source, draft_items[i]) for i, source in enumerate(source_items)
                    if i < len(draft_items) and is_translatable(source)
                    and "⟪R" not in source and not translation_error(source, draft_items[i])
                    and (not use_selective or needs_polish(source, draft_items[i]))]
        if not eligible:
            return list(draft_items)
        if len(eligible) != len(source_items):
            revised = await self.humanize_items(
                [source for _, source, _ in eligible],
                [draft for _, _, draft in eligible],
                chunk_id,
                selective=False,
            )
            if revised is None:
                return None
            result = list(draft_items)
            for (index, source, draft), text in zip(eligible, revised):
                result[index] = draft if translation_error(source, text) else text
            return result
        chunk_text = " ".join(source_items)
        context, _, _ = self._compiler.build_for_prompt(chunk_text, chunk_id)
        locked = self._compiler.dictionary.get_locked()
        honorific = self._compiler.style.get_honorific_rule()
        try:
            revised = await self._humanize_chunk(source_items, draft_items, context, locked, honorific)
            if revised is None or any(translation_error(source, target) for source, target in zip(source_items, revised)):
                return None
            return revised
        except Exception as e:
            logger.warning(f"Humanize chunk {chunk_id[:12]} failed: {e}; keeping draft")
            return None

    async def close(self):
        if self._provider and hasattr(self._provider, "close"):
            await self._provider.close()

    async def humanize_file(self, file_id: str) -> dict:
        """Run humanizing pass on a translated file.

        Returns: {"ok": True, "chunks": n, "items": m} or {"ok": False, "error": str}
        """
        output_path = self._root / "translated" / f"{file_id}_translated.json"

        if not output_path.exists():
            return {"ok": False, "error": f"No translated output: {output_path}"}

        try:
            chunks = json.loads(output_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as e:
            return {"ok": False, "error": f"Failed to read translated output: {e}"}

        if not isinstance(chunks, list):
            return {"ok": False, "error": "Invalid _translated.json: expected list of chunks"}

        processed_chunks = 0
        processed_items = 0

        # Collect eligible chunks first, then polish concurrently (4x faster on Cloud APIs)
        work: list[tuple[dict, list[dict], list[str], list[str]]] = []
        for chunk in chunks:
            if not chunk.get("translated", False):
                continue
            if any(item.get("node_kind") for item in chunk.get("items", [])):
                # ponytail: preserve validated document wording; literary polish is prose-only.
                continue
            items = chunk.get("items", [])
            if not items:
                continue
            if chunk.get("humanized", False):
                logger.debug(f"Humanize: skipping chunk {chunk.get('id','?')[:12]} (already humanized)")
                continue
            work.append((
                chunk,
                items,
                [it.get("text", "") for it in items],
                [it.get("translation", "") for it in items],
            ))

        sem = asyncio.Semaphore(max(1, self._max_parallel))

        async def _polish_one(entry):
            chunk, items, source_items, draft_items = entry
            async with sem:
                revised = await self.humanize_items(source_items, draft_items, chunk.get("id", ""))
            return chunk, items, revised

        results = await asyncio.gather(*[_polish_one(e) for e in work]) if work else []

        for chunk, items, revised in results:
            if revised is None:
                continue
            applied = 0
            for i, item in enumerate(items):
                if i < len(revised) and revised[i]:
                    item["translation"] = revised[i]
                    applied += 1

            if applied > 0:
                chunk["humanized"] = True
                processed_chunks += 1
                processed_items += applied

        # Write back (same path, same structure)
        output_path.write_text(
            json.dumps(chunks, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        logger.info(
            f"Humanized: {processed_chunks} chunks, {processed_items} items "
            f"in {output_path.name}"
        )
        return {"ok": True, "chunks": processed_chunks, "items": processed_items}

    # ─── Core logic ─────────────────────────────────────────────

    async def _humanize_chunk(
        self,
        source_items: list[str],
        draft_items: list[str],
        context: str,
        locked: dict,
        honorific: str,
    ) -> list[str] | None:
        """Humanize one chunk's items. Returns list of revised translations (same length)."""
        # Build locked terms string
        locked_str = "none"
        if locked:
            locked_lines = []
            for term_src, info in locked.items():
                locked_lines.append(f"  {term_src} → {info.get('target', term_src)} [LOCKED]")
            locked_str = "\n".join(locked_lines)

        # Custom rule (Prompt Maker addon) — referenced by the f-string slot below
        custom_rule = self._custom_rule or "(none)"

        # Vietnamese polish rules (appended when target is Vietnamese)
        vi_rules = ""
        if self._target_lang.lower() == "vi":
            vi_rules = """
## Vietnamese Polish — viết cho CÓ HỒN (giữ nguyên nghĩa)
Mục tiêu: bản dịch đọc như một nhà văn Việt viết, KHÔNG phải máy dịch. Chỉ đổi
CÁCH diễn đạt — TUYỆT ĐỐI không thêm/bớt tình tiết, hình ảnh, hay thông tin.

NHỊP ĐIỆU & CÂU:
- Biến đổi độ dài câu theo cảm xúc: cảnh hành động/căng → câu ngắn, dồn dập;
  cảnh tả/tình cảm → câu dài hơn, mềm mại. Tránh mọi câu dài đều đều một nhịp.
- KHÔNG để nhiều câu liền nhau mở đầu cùng một từ (vd loạt câu bắt đầu "Hắn…").
- Gộp ý vụn bằng dấu phẩy/liên từ cho trôi — NHƯNG nếu là phụ đề (1 dòng/câu)
  thì GIỮ ranh giới dòng, chỉ làm mượt trong từng dòng.

THẨM TỪ:
- Giữ đúng cường độ và sắc thái của nguồn; không đổi động từ trung tính thành hành động mạnh hơn.
  Không tự thêm hình ảnh, âm thanh, tốc độ hoặc thái độ.
- Bỏ calque dịch máy: "một cái gì đó", "được làm bởi", "bị bao phủ bởi" →
  cách nói Việt tự nhiên.
- Dùng Hán-Việt để nâng register ở cảnh trang trọng/cổ trang khi hợp ("vĩnh hằng",
  "tịch mịch", "cô độc"); KHÔNG nhồi Hán-Việt vào lời nói đời thường.

THẺ DẪN THOẠI:
- Giữ trung tính nếu nguồn chỉ nói/hỏi. Chỉ dùng quát/thì thầm/gằn giọng khi nguồn có căn cứ.
- Không đổi xưng hô hoặc gán cảm xúc chỉ để tránh lặp từ.

LỜI THOẠI (trong ngoặc kép) — văn nói có cảm xúc:
- Tiểu từ cuối câu theo thái độ: à, ạ, nhé, nhỉ, đấy, chứ, thôi, mà, đi, cơ, hả…
  (mỗi câu tối đa 1, không lạm dụng).
- Đại từ theo quan hệ (anh/em, tao/mày, tớ/cậu…), nhất quán từng nhân vật.
- Để nghe được cảm xúc: tức giận/mỉa mai/sợ hãi lộ qua chọn từ + tiểu từ.

DẪN TRUYỆN (ngoài ngoặc kép): văn viết sạch, mượt — KHÔNG nhét tiểu từ khẩu ngữ.
"""

        system_prompt = f"""You are a literary editor polishing a draft {self._target_lang} translation. You do NOT translate from scratch — you REVISE the given draft to read naturally, like a native {self._target_lang} novelist wrote it.

Rules:
- Keep the MEANING identical. Do not add or remove information.
- Improve fluency: fix stiff/"translationese" phrasing, awkward word order, unnatural rhythm.
- Apply the address/pronoun conventions and locked glossary below CONSISTENTLY.
- LOCKED terms must appear EXACTLY as given — never change them.
- Return EXACTLY one revised line per input line, same order. Do NOT merge or split lines (subtitle timing depends on it).
- Output ONLY a JSON array with one object per input line: [{{"i":0,"translation":"..."}}]. The "i" must match the input item's "i". No markdown, no notes, no explanations.

## Conventions / Glossary / Style
{context}
Honorifics: {honorific}
LOCKED terms (keep verbatim):
{locked_str}

## Custom Rules (user-defined, optional)
{custom_rule}"""
        # Append Vietnamese-specific rules
        system_prompt += vi_rules

        # User prompt: JSON array of items to revise
        input_items = []
        for i, (src, draft) in enumerate(zip(source_items, draft_items)):
            input_items.append({
                "i": i,
                "source": src,
                "draft": draft,
            })

        user_prompt = json.dumps(input_items, ensure_ascii=False)

        # Estimate max_tokens
        total_draft_len = sum(len(d) for d in draft_items)
        max_tokens = max(1024, total_draft_len * 2 + 512)

        logger.debug(
            f"Humanize chunk: {len(draft_items)} items, "
            f"draft_len={total_draft_len}, max_tokens={max_tokens}"
        )

        # Call AI provider
        response = await self._provider.generate(
            system_prompt,
            user_prompt,
            temperature=0.6,
            max_tokens=max_tokens,
        )

        # Parse response
        revised = self._parse_humanize_response(response, len(draft_items))

        # Sanity: fill missing items with draft
        if len(revised) < len(draft_items):
            logger.warning(
                f"Humanize: got {len(revised)} revisions, expected {len(draft_items)}. "
                f"Keeping draft for missing items."
            )
            for i in range(len(revised), len(draft_items)):
                revised.append(draft_items[i])

        # Trim extra items
        result = revised[: len(draft_items)]

        return result

    @staticmethod
    def _parse_humanize_response(text: str, expected: int) -> list[str]:
        """Parse AI response into a list of revised translations.

        Handles common LLM output patterns:
          1. ```json ... ``` fence stripping
          2. Direct JSON array
          3. Missing brackets
        """
        # Strip markdown code fences
        cleaned = re.sub(r"^```(?:json)?\s*", "", text.strip(), flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)

        # Find JSON array boundaries
        start = cleaned.find("[")
        end = cleaned.rfind("]")

        if start == -1 or end == -1 or end <= start:
            # Try finding objects without array wrapper
            obj_start = cleaned.find('{"i":')
            if obj_start != -1:
                cleaned = "[" + cleaned[obj_start:] + "]"
                start, end = 0, len(cleaned) - 1
            else:
                raise ValueError(
                    f"Humanize response did not contain a JSON array "
                    f"(start={start}, end={end})"
                )

        json_str = cleaned[start: end + 1]

        try:
            data = json.loads(json_str)
        except json.JSONDecodeError as e:
            raise ValueError(f"Humanize response JSON parse failed: {e}") from e

        if not isinstance(data, list):
            raise ValueError(
                f"Humanize response is not a list, got {type(data).__name__}"
            )

        # Build result list. The model may answer in either of two shapes; accept both:
        #   1. [{"i":0,"translation":"..."}, ...]  — preferred, index-keyed
        #   2. ["...", "...", ...]                 — plain string array, positional
        result = [""] * expected

        for i, entry in enumerate(data):
            if isinstance(entry, dict):
                idx = entry.get("i", i)
                if isinstance(idx, int) and 0 <= idx < expected:
                    # "translation" is the documented key; tolerate a few aliases.
                    val = entry.get("translation")
                    if val is None:
                        val = entry.get("text") or entry.get("revised") or entry.get("line") or ""
                    result[idx] = val
            elif isinstance(entry, str):
                if 0 <= i < expected:
                    result[i] = entry
        # Fill gaps with empty strings (caller will backfill from draft)

        # Q5: guard — reject partial humanizer responses
        filled = sum(1 for r in result if r)
        if filled != expected:
            raise ValueError(
                f"Humanize response count mismatch: expected {expected}, "
                f"got {filled} non-empty entries"
            )

        return result
