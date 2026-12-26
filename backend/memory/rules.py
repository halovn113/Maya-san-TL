"""
Rule Manager — manages custom translation rules (Prompt Maker).

Rules are user-defined translation preferences stored as JSON.
Each rule can have toggles (formality, honorific, prose) and free-form
custom instructions. The compile() method turns a rule into text
that gets injected into the {custom_rule} slot of the translator prompt.

Storage: <project>/knowledge/rules.json
"""

import json
import logging
from pathlib import Path
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger("novelflow.memory.rules")

TOGGLE_VALUES = {
    "formality": ["casual", "neutral", "formal"],
    "honorific": ["keep", "localize"],
    "prose": ["literal", "balanced", "liberal"],
}


class RuleManager:
    """Manages custom translation rules for a project."""

    def __init__(self, project_root: Path, target_lang: str | None = None):
        self.target_lang = target_lang
        self.project_root = project_root
        self.rules_file = project_root / "knowledge" / "rules.json"
        self._rules: dict[str, dict] = {}
        self._ensure_loaded()

    # ─── CRUD ──────────────────────────────────────────────────

    def add(self, name: str, custom_instructions: str = "",
            toggles: dict | None = None, role: str = "translator",
            scope: str = "project", target_lang: str = "") -> dict:
        """Create a new rule. Returns the created rule."""
        import uuid
        rule_id = uuid.uuid4().hex[:12]
        now = datetime.now(timezone.utc).isoformat()
        rule = {
            "id": rule_id,
            "name": name,
            "custom_instructions": custom_instructions,
            "toggles": toggles or {},
            "role": role,
            "scope": scope,
            "target_lang": target_lang or self.target_lang or "",
            "created_at": now,
            "updated_at": now,
        }
        self._rules[rule_id] = rule
        self._save()
        logger.debug(f"Rule added: {name} ({rule_id})")
        return rule

    def get(self, rule_id: str) -> dict | None:
        """Get a rule by ID."""
        rule = self._rules.get(rule_id)
        if rule and self.target_lang and rule.get("target_lang") not in (None, "", self.target_lang):
            return None
        return rule

    def list_all(self) -> list[dict]:
        """List all rules."""
        return [rule for rule in self._rules.values() if self.target_lang is None or rule.get("target_lang") in (None, "", self.target_lang)]

    def update(self, rule_id: str, **kwargs) -> dict | None:
        """Update a rule. Returns updated rule or None."""
        rule = self._rules.get(rule_id)
        if not rule:
            return None
        for key in ("name", "custom_instructions", "toggles", "role", "scope"):
            if key in kwargs:
                rule[key] = kwargs[key]
        rule["updated_at"] = datetime.now(timezone.utc).isoformat()
        self._save()
        return rule

    def delete(self, rule_id: str) -> dict | None:
        """Delete a rule. Returns deleted rule or None."""
        removed = self._rules.pop(rule_id, None)
        if removed:
            self._save()
        return removed

    def duplicate(self, rule_id: str) -> dict | None:
        """Duplicate a rule with a new ID. Returns new rule or None."""
        src = self._rules.get(rule_id)
        if not src:
            return None
        import uuid
        new_id = uuid.uuid4().hex[:12]
        now = datetime.now(timezone.utc).isoformat()
        new_rule = {**src, "id": new_id, "name": f"{src['name']} (copy)",
                    "created_at": now, "updated_at": now}
        self._rules[new_id] = new_rule
        self._save()
        return new_rule

    # ─── Compile (CODE, deterministic) ─────────────────────────

    def compile(self, rule: dict) -> str:
        """Compile a rule into text for the {custom_rule} prompt slot.

        This is CODE — deterministic, no AI involved.
        Toggles become short instruction sentences.
        custom_instructions are appended as-is.
        """
        if self.target_lang and rule.get("target_lang") not in (None, "", self.target_lang):
            return ""
        parts = []
        toggles = rule.get("toggles", {})

        formality = toggles.get("formality")
        if formality and formality != "neutral":
            labels = {"casual": "casual/informal",
                      "formal": "formal/literary"}
            parts.append(f"Use a {labels.get(formality, formality)} writing style.")

        honorific = toggles.get("honorific")
        if honorific and honorific != "keep":
            if honorific == "localize":
                parts.append("Localize honorifics to the target language culture.")

        prose = toggles.get("prose")
        if prose and prose != "balanced":
            labels = {"literal": "closer to the original sentence structure",
                      "liberal": "freer, meaning-based translation"}
            parts.append(f"Translate {labels.get(prose, prose)}.")

        forbidden = toggles.get("forbidden") or rule.get("forbidden", [])
        if forbidden:
            terms = ", ".join(forbidden) if isinstance(forbidden, list) else str(forbidden)
            parts.append(f"AVOID these words/terms: {terms}.")

        custom = rule.get("custom_instructions", "").strip()
        if custom:
            parts.append(custom)

        return "\n".join(parts) if parts else ""

    # ─── Import/Export ─────────────────────────────────────────

    def export_rule(self, rule_id: str) -> dict | None:
        """Export a rule as a portable dict."""
        rule = self._rules.get(rule_id)
        if not rule:
            return None
        return {k: v for k, v in rule.items() if k != "id"}

    def import_rule(self, data: dict) -> dict:
        """Import a rule from a portable dict. Returns created rule."""
        name = data.get("name", "Imported Rule")
        return self.add(
            name=name,
            custom_instructions=data.get("custom_instructions", ""),
            toggles=data.get("toggles", {}),
            role=data.get("role", "translator"),
            scope=data.get("scope", "project"),
        )

    # ─── Internal ──────────────────────────────────────────────

    def _ensure_loaded(self):
        if self._rules:
            return
        if self.rules_file.exists():
            try:
                raw = json.loads(self.rules_file.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self._rules = raw
                elif isinstance(raw, list):
                    # Legacy list format -> convert
                    for r in raw:
                        if "id" in r:
                            self._rules[r["id"]] = r
            except json.JSONDecodeError:
                self._rules = {}

    def _save(self):
        self.rules_file.parent.mkdir(parents=True, exist_ok=True)
        self.rules_file.write_text(
            json.dumps(self._rules, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
