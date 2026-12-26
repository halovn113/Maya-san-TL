"""
Console — the control chatbot ("front-desk assistant").

A thin NLU layer over the project's knowledge: the assistant model parses a
user message into a structured action, and CODE executes it against the existing
knowledge managers. Every mutating action is logged with before/after state so it
can be undone. Judgment-heavy requests escalate to the Director role.

Modules:
- changelog.py        : append-only action log + undo
- actions.py          : action registry (read / dictionary / style / escalate) + execution
- console_service.py  : chat loop (build prompt -> assistant -> parse JSON -> dispatch)
"""

from .console_service import ConsoleService

__all__ = ["ConsoleService"]
