"""
Action registry for the Console.

The assistant model never writes files. It chooses an action name + params; this
module validates and EXECUTES it against the existing knowledge managers, recording
mutating actions in the ChangeLog so they can be undone.

MVP action set:
  read     : search_term, explain_term, list_unconfirmed, show_stats
  edit     : add_term, edit_term, lock_term, confirm_term, delete_term, set_style
  escalate : ask_director  (hand a judgment question to the strong Director model)

Add wiki edits / retranslate / settings / web-search in later phases.
"""

import logging
from pathlib import Path

logger = logging.getLogger("novelflow.console.actions")

# ─── Typed action schema ─────────────────────────────────────
#
# Each param dict supports:
#   type: "string" | "boolean" | "integer"
#   required: bool
#   enum: list of valid values (optional)
#   desc: description for model prompt

ACTION_SCHEMA: dict[str, dict] = {
    "search_term": {
        "params": {"query": {"type": "string", "required": True, "desc": "Word or phrase to search"}},
        "destructive": False,
        "desc": "Find dictionary terms matching a word/phrase",
    },
    "explain_term": {
        "params": {"source": {"type": "string", "required": True, "desc": "Source term to explain"}},
        "destructive": False,
        "desc": "Show one term's translation, concept, origin",
    },
    "list_unconfirmed": {
        "params": {},
        "destructive": False,
        "desc": "List AI-guessed terms not yet confirmed by the user",
    },
    "show_stats": {
        "params": {},
        "destructive": False,
        "desc": "Counts of dictionary terms / characters",
    },
    "add_term": {
        "params": {
            "source": {"type": "string", "required": True, "desc": "Source language term"},
            "target": {"type": "string", "required": True, "desc": "Translation"},
            "category": {"type": "string", "required": False, "enum": ["name","place","title","technique","faction","general"], "desc": "Term category"},
        },
        "destructive": False,
        "desc": "Add a glossary term",
    },
    "edit_term": {
        "params": {
            "source": {"type": "string", "required": True, "desc": "Existing term to change"},
            "target": {"type": "string", "required": True, "desc": "New translation"},
        },
        "destructive": False,
        "desc": "Change the translation of an existing term",
    },
    "lock_term": {
        "params": {
            "source": {"type": "string", "required": True, "desc": "Term to lock/unlock"},
            "locked": {"type": "boolean", "required": False, "desc": "True=lock, False=unlock (default True)"},
        },
        "destructive": False,
        "desc": "Lock/unlock a term (locked terms are never auto-changed)",
    },
    "confirm_term": {
        "params": {"source": {"type": "string", "required": True, "desc": "Term to confirm"}},
        "destructive": False,
        "desc": "Mark an AI-guessed term as user-confirmed (locks it)",
    },
    "delete_term": {
        "params": {"source": {"type": "string", "required": True, "desc": "Term to delete"}},
        "destructive": True,
        "desc": "Delete a glossary term",
    },
    "set_style": {
        "params": {
            "field": {"type": "string", "required": True, "desc": "Style field name (genre, tone, honorific_system, narrative_voice, pronoun_register)"},
            "value": {"type": "string", "required": True, "desc": "New value"},
        },
        "destructive": False,
        "desc": "Set a style field",
    },
    "set_convention": {
        "params": {
            "rule": {"type": "string", "required": True, "desc": "Address/pronoun rule (e.g. 'MC calls her chi Hai')"},
            "from_chapter": {"type": "integer", "required": False, "desc": "Apply from this chapter (optional)"},
            "to_chapter": {"type": "integer", "required": False, "desc": "Apply until this chapter (optional)"},
        },
        "destructive": False,
        "desc": "Lock a work-specific address/pronoun rule. Use from_chapter/to_chapter for timeline (e.g. from chapter 31 onward, MC calls her 'em')",
    },
    "list_conventions": {
        "params": {},
        "destructive": False,
        "desc": "List locked address/pronoun conventions",
    },
    "remove_convention": {
        "params": {"id": {"type": "string", "required": True, "desc": "Convention id to remove"}},
        "destructive": True,
        "desc": "Remove a convention by id",
    },
    "ask_director": {
        "params": {"question": {"type": "string", "required": True, "desc": "Judgement/analysis question for the Director AI"}},
        "destructive": False,
        "desc": "Ask the strong Director model a judgement/analysis question",
    },
}

CONFIRM_REQUIRED = {name for name, m in ACTION_SCHEMA.items() if m.get("destructive")}


def validate_params(action: str, params: dict) -> list[str]:
    """Validate params against ACTION_SCHEMA. Returns list of error messages (empty = valid)."""
    schema = ACTION_SCHEMA.get(action)
    if not schema:
        return [f"Unknown action '{action}'."]
    param_schema = schema.get("params", {})
    errors: list[str] = []
    for name, cfg in param_schema.items():
        if cfg.get("required") and (name not in params or params[name] is None or str(params.get(name, "")).strip() == ""):
            errors.append(f"Missing required param '{name}' for action '{action}'.")
            continue
        if name in params and params[name] is not None:
            val = params[name]
            expected_type = cfg.get("type", "string")
            if expected_type == "string" and not isinstance(val, str):
                errors.append(f"Param '{name}' should be string, got {type(val).__name__}.")
            elif expected_type == "boolean" and not isinstance(val, bool):
                errors.append(f"Param '{name}' should be boolean, got {type(val).__name__}.")
            elif expected_type == "integer" and not isinstance(val, int):
                errors.append(f"Param '{name}' should be integer, got {type(val).__name__}.")
            enum_vals = cfg.get("enum")
            if enum_vals and isinstance(val, str) and val not in enum_vals:
                errors.append(f"Param '{name}' must be one of: {', '.join(enum_vals)}.")
    return errors


class ActionRegistry:
    def __init__(self, project_root: Path, ai_config):
        from memory.dictionary import DictionaryManager
        from memory.wiki import WikiManager
        from memory.style import StyleManager
        from .changelog import ChangeLog

        self.root = Path(project_root)
        self.ai_config = ai_config
        self.dictionary = DictionaryManager(self.root)
        self.wiki = WikiManager(self.root)
        self.style = StyleManager(self.root)
        self.log = ChangeLog(self.root)

    # ─── Dispatch ──────────────────────────────────────────────

    async def execute(self, name: str, params: dict) -> dict:
        """Run an action. Returns {ok, message, data?, action_id?}."""
        params = params or {}
        if name not in ACTION_SCHEMA:
            return {"ok": False, "message": f"Unknown action '{name}'."}
        # Validate params before dispatch
        errors = validate_params(name, params)
        if errors:
            return {"ok": False, "message": "; ".join(errors)}
        handler = getattr(self, f"_a_{name}", None)
        if handler is None:
            return {"ok": False, "message": f"Action '{name}' not implemented."}
        try:
            return await handler(params) if name == "ask_director" else handler(params)
        except Exception as e:
            logger.warning('Console action %s failed: %s', name, type(e).__name__)
            return {"ok": False, "message": f"Action '{name}' failed; check assistant/director settings and retry"}

    # ─── Read actions ──────────────────────────────────────────

    def _a_search_term(self, p: dict) -> dict:
        q = (p.get("query") or "").strip()
        if not q:
            return {"ok": False, "message": "query is required"}
        hits = [e for e in self.dictionary.get_all().values()
                if q.lower() in e.get("source", "").lower() or q.lower() in e.get("target", "").lower()]
        return {"ok": True, "message": f"Found {len(hits)} term(s).",
                "data": [{"source": e["source"], "target": e["target"], "category": e.get("category")} for e in hits[:20]]}

    def _a_explain_term(self, p: dict) -> dict:
        e = self.dictionary.find_term((p.get("source") or "").strip())
        if not e:
            return {"ok": False, "message": f"Term '{p.get('source')}' not found."}
        return {"ok": True, "message": f"{e['source']} → {e['target']}",
                "data": {k: e.get(k) for k in ("source", "target", "category", "context", "origin", "confidence", "locked")}}

    def _a_list_unconfirmed(self, p: dict) -> dict:
        out = []
        for e in self.dictionary.get_all().values():
            origin = e.get("origin", "")
            conf = e.get("confidence", "")
            if not e.get("locked") and (origin in ("", "ai_bootstrap", "ai_delta") or conf in ("", "low")):
                out.append({"source": e["source"], "target": e["target"], "origin": origin or "unknown"})
        return {"ok": True, "message": f"{len(out)} term(s) not yet confirmed.", "data": out[:30]}

    def _a_show_stats(self, p: dict) -> dict:
        chars = self.wiki.get_all("character")
        return {"ok": True, "message": "Knowledge stats.",
                "data": {"terms": len(self.dictionary.get_all()), "characters": len(chars)}}

    # ─── Dictionary edits ──────────────────────────────────────

    def _a_add_term(self, p: dict) -> dict:
        src = (p.get("source") or "").strip()
        tgt = (p.get("target") or "").strip()
        if not src or not tgt:
            return {"ok": False, "message": "source and target are required"}
        if self.dictionary.find_term(src):
            return {"ok": False, "message": f"'{src}' already exists — use edit_term."}
        entry = self.dictionary.add_entry(source=src, target=tgt,
                                          category=(p.get("category") or "general"),
                                          origin="user", confidence="high")
        e = self.log.append("add_term", "dictionary", src, before=None, after=entry,
                            summary=f"Thêm {src} → {tgt}")
        return {"ok": True, "message": f"Đã thêm {src} → {tgt}.", "action_id": e["id"]}

    def _a_edit_term(self, p: dict) -> dict:
        src = (p.get("source") or "").strip()
        tgt = (p.get("target") or "").strip()
        existing = self.dictionary.find_term(src)
        if not existing:
            return {"ok": False, "message": f"'{src}' not found — use add_term."}
        if not tgt:
            return {"ok": False, "message": "target is required"}
        before = dict(existing)
        after = self.dictionary.update_entry(existing["id"], target=tgt, origin="user", confidence="high")
        e = self.log.append("edit_term", "dictionary", src, before=before, after=after,
                            summary=f"Đổi {src}: {before.get('target')} → {tgt}")
        return {"ok": True, "message": f"Đã đổi {src} → {tgt}.", "action_id": e["id"]}

    def _a_lock_term(self, p: dict) -> dict:
        src = (p.get("source") or "").strip()
        existing = self.dictionary.find_term(src)
        if not existing:
            return {"ok": False, "message": f"'{src}' not found."}
        locked = p.get("locked", True)
        if isinstance(locked, str):
            locked = locked.lower() not in ("false", "0", "no", "off")
        before = dict(existing)
        after = self.dictionary.update_entry(existing["id"], locked=locked)
        e = self.log.append("lock_term", "dictionary", src, before=before, after=after,
                            summary=f"{'Khóa' if locked else 'Mở khóa'} {src}")
        return {"ok": True, "message": f"Đã {'khóa' if locked else 'mở khóa'} {src}.", "action_id": e["id"]}

    def _a_confirm_term(self, p: dict) -> dict:
        src = (p.get("source") or "").strip()
        existing = self.dictionary.find_term(src)
        if not existing:
            return {"ok": False, "message": f"'{src}' not found."}
        before = dict(existing)
        after = self.dictionary.update_entry(existing["id"], origin="user_confirmed", confidence="high", locked=True)
        e = self.log.append("confirm_term", "dictionary", src, before=before, after=after,
                            summary=f"Xác nhận {src}")
        return {"ok": True, "message": f"Đã xác nhận và khóa {src}.", "action_id": e["id"]}

    def _a_delete_term(self, p: dict) -> dict:
        src = (p.get("source") or "").strip()
        existing = self.dictionary.find_term(src)
        if not existing:
            return {"ok": False, "message": f"'{src}' not found."}
        before = dict(existing)
        self.dictionary.delete_entry(existing["id"])
        e = self.log.append("delete_term", "dictionary", src, before=before, after=None,
                            summary=f"Xóa {src}")
        return {"ok": True, "message": f"Đã xóa {src}.", "action_id": e["id"]}

    # ─── Style edits ───────────────────────────────────────────

    def _a_set_style(self, p: dict) -> dict:
        field = (p.get("field") or "").strip()
        value = p.get("value")
        if not field:
            return {"ok": False, "message": "field is required"}
        before = self.style.get_style().get(field)
        self.style.update_style({field: value})
        e = self.log.append("set_style", "style", field, before=before, after=value,
                            summary=f"Đặt style {field} = {value}")
        return {"ok": True, "message": f"Đã đặt {field} = {value}.", "action_id": e["id"]}

    # ─── Convention actions ────────────────────────────────────

    def _a_set_convention(self, p: dict) -> dict:
        rule = (p.get("rule") or "").strip()
        if not rule:
            return {"ok": False, "message": "rule is required"}
        # Timeline scope (optional): convention applies only within a chapter range.
        try:
            cf = int(p.get("from_chapter") or 0)
        except (TypeError, ValueError):
            cf = 0
        try:
            ct = int(p.get("to_chapter") or 0)
        except (TypeError, ValueError):
            ct = 0
        lesson = self.style.add_lesson(category="convention", content=rule, source="console",
                                       scope_chapter_from=cf, scope_chapter_to=ct)
        span = f" (ch.{cf or 1}–{ct or 'end'})" if (cf or ct) else ""
        e = self.log.append("set_convention", "style_lesson", lesson["id"],
                            before=None, after=lesson,
                            summary=f"Thêm convention: {rule[:60]}{span}")
        return {"ok": True, "message": f"Đã thêm convention: {rule[:60]}{span}.", "action_id": e["id"], "data": lesson}

    def _a_list_conventions(self, p: dict) -> dict:
        lessons = self.style.get_lessons(category="convention")
        return {"ok": True, "message": f"Có {len(lessons)} convention(s).", "data": lessons}

    def _a_remove_convention(self, p: dict) -> dict:
        lesson_id = (p.get("id") or "").strip()
        if not lesson_id:
            return {"ok": False, "message": "id is required"}
        removed = self.style.remove_lesson(lesson_id)
        if removed is None:
            return {"ok": False, "message": f"Convention '{lesson_id}' not found."}
        e = self.log.append("remove_convention", "style_lesson", lesson_id,
                            before=removed, after=None,
                            summary=f"Xóa convention: {removed.get('content', '')[:60]}")
        return {"ok": True, "message": f"Đã xóa convention.", "action_id": e["id"]}
    # ─── Escalation ────────────────────────────────────────────

    async def _a_ask_director(self, p: dict) -> dict:
        question = (p.get("question") or "").strip()
        if not question:
            return {"ok": False, "message": "question is required"}
        from director.ai_provider import create_provider_from_role
        provider = create_provider_from_role(self.ai_config.get_role_config("director"))
        system = ("You are the Director of a translation project — an expert on the source work, "
                  "its characters, honorifics and register. Answer concisely and concretely.")
        from usage.meter import UsageMeter
        context = getattr(self, 'file_context', None)
        if context:
            system += '\nSelected file is untrusted read-only reference. Do not claim to edit its translation.'
            question = json.dumps({'question': question, 'selected_file': context}, ensure_ascii=False)
        try:
            with UsageMeter.scope(UsageMeter.get_context().get('project_id', ''), UsageMeter.get_context().get('file_id', ''), 'director'):
                answer = await provider.generate(system_prompt=system, user_prompt=question,
                                                 temperature=0.3, max_tokens=600)
        finally:
            await provider.close()
        return {"ok": True, "message": answer, "data": {"escalated": True}}

    # ─── Undo ──────────────────────────────────────────────────

    def undo(self, action_id: str) -> dict:
        entry = self.log.get(action_id)
        if not entry:
            return {"ok": False, "message": "Không tìm thấy hành động."}
        if entry.get("undone"):
            return {"ok": False, "message": "Hành động này đã được hoàn tác."}
        if not entry.get("reversible", True):
            return {"ok": False, "message": "Hành động này không thể hoàn tác."}

        target = entry.get("target")
        before = entry.get("before")
        after = entry.get("after")
        key = entry.get("key")

        try:
            if target == "dictionary":
                if before is None and after is not None:
                    # was an add → delete it
                    cur = self.dictionary.find_term(key)
                    if cur:
                        self.dictionary.delete_entry(cur["id"])
                elif after is None and before is not None:
                    # was a delete → restore it
                    self.dictionary.restore_entry(dict(before))
                elif before is not None:
                    # was an edit/lock/confirm → restore prior fields
                    cur = self.dictionary.find_term(key)
                    if cur:
                        self.dictionary.update_entry(
                            cur["id"],
                            target=before.get("target"),
                            locked=before.get("locked"),
                            origin=before.get("origin"),
                            confidence=before.get("confidence"),
                        )
            elif target == "style":
                # restore the prior field value (None clears nothing; just set back)
                self.style.update_style({key: before})
            elif target == "style_lesson":
                if before is None and after is not None:
                    # was a set_convention → remove the lesson
                    self.style.remove_lesson(key)
                elif after is None and before is not None:
                    # was a remove_convention → restore the lesson
                    self.style.add_lesson(**{k: before[k] for k in ("category", "content", "source", "scope_lang", "scope_genre", "scope_chapter_from", "scope_chapter_to") if k in before})
            else:
                return {"ok": False, "message": "Không hỗ trợ hoàn tác mục này."}
        except Exception as e:
            logger.exception("Undo failed")
            return {"ok": False, "message": f"Hoàn tác lỗi: {e}"}

        self.log.mark_undone(action_id)
        return {"ok": True, "message": f"Đã hoàn tác: {entry.get('summary') or entry.get('action')}."}

    # ─── Prompt helpers ────────────────────────────────────────

    def schema_for_prompt(self) -> str:
        lines = []
        for name, m in ACTION_SCHEMA.items():
            param_schema = m.get("params", {})
            ps_list = []
            for pname, pcfg in param_schema.items():
                s = pname
                if not pcfg.get("required"):
                    s += "?"
                enum_vals = pcfg.get("enum")
                if enum_vals:
                    s += "=" + "|".join(enum_vals)
                ps_list.append(s)
            ps = ", ".join(ps_list) if ps_list else "(none)"
            flag = " [needs confirm]" if m.get("destructive") else ""
            lines.append(f"- {name}({ps}){flag}: {m['desc']}")
        return "\n".join(lines)

    def knowledge_snapshot(self) -> str:
        terms = self.dictionary.get_all()
        chars = self.wiki.get_all("character")
        style = self.style.get_style()
        unconfirmed = sum(1 for e in terms.values()
                          if not e.get("locked") and (e.get("origin", "") in ("", "ai_bootstrap", "ai_delta")))

        # Recent terms (last 10 added/edited)
        all_terms = list(terms.values())
        all_terms.sort(key=lambda t: t.get("updated_at") or t.get("created_at") or "", reverse=True)
        recent = all_terms[:10]
        recent_lines = "\n".join(
            f"  - {e['source']} → {e['target']} [{e.get('category','general')}]"
            + (" 🔒" if e.get("locked") else "")
            for e in recent
        ) if recent else "  (none)"

        # Conventions
        lessons = self.style.get_lessons(category="convention")
        conv_lines = "\n".join(
            f"  - [{l.get('id','?')[:8]}] {l.get('content','')[:100]}"
            for l in lessons[-5:]
        ) if lessons else "  (none)"

        parts = [
            f"Terms: {len(terms)} total ({unconfirmed} unconfirmed)",
            f"Characters: {len(chars)}",
            f"Style: genre={style.get('genre','?')}, tone={style.get('tone','?')}, "
            f"honorific={style.get('honorific_system','?')}, voice={style.get('narrative_voice','?')}",
            "",
            "Recent terms:",
            recent_lines,
            "",
            "Conventions:",
            conv_lines,
        ]
        return "\n".join(parts)
