"""
Consistency module - checks translation consistency.

Two-tier approach:
- Tier 1 (Code): Term consistency by string matching
- Tier 2 (AI): Pronoun/relationship consistency
"""

from .consistency_pass import ConsistencyPass, ConsistencyIssue

__all__ = ["ConsistencyPass", "ConsistencyIssue"]