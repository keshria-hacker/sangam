"""
backend.learn — learning mode (the classroom interactive classroom pattern).

Teacher agent produces structured, research-first lessons; Tutor agent
gives Socratic feedback on the learner's answers. Gated by FEATURE_LEARNING.

P3-61 adds the multi-agent classroom on top: classmates + roundtable
(``classmates``), project-based learning with milestones (``pbl``),
generated slide decks (``slides``), @-mention knowledge scoping for
lessons (``scoping``), and one deterministic guided scenario
(``scenario``).
"""
from __future__ import annotations

from .classmates import MAX_ROUNDS, Roundtable, run_roundtable
from .classroom import Feedback, LearnError, Lesson, start_lesson, tutor_feedback
from .pbl import PBLSession, pbl_session_out
from .scenario import Scenario, advance_scenario, generate_scenario
from .scoping import parse_lesson_scope, parse_scope, resolve_scope_files
from .slides import Deck, generate_slides


def register_learn_extension() -> bool:
    """Project learning mode into the unified extension registry."""
    try:
        from ..extensions import ExtensionKind, ExtensionManifest, extensions
    except ImportError:
        return False
    extensions.register(
        ExtensionManifest(
            name="capability:learning",
            version="1.0.0",
            kind=ExtensionKind.CAPABILITY,
            description=(
                "Learning mode: interactive classroom with teacher lessons, "
                "Socratic tutor feedback, classmate roundtables, "
                "project-based learning, slide decks, @-mention lesson "
                "scoping and guided scenarios."
            ),
            enabled_by_default=True,
        )
    )
    return True


__all__ = [
    "Deck",
    "Feedback",
    "LearnError",
    "Lesson",
    "MAX_ROUNDS",
    "PBLSession",
    "Roundtable",
    "Scenario",
    "advance_scenario",
    "generate_scenario",
    "generate_slides",
    "parse_lesson_scope",
    "parse_scope",
    "pbl_session_out",
    "register_learn_extension",
    "resolve_scope_files",
    "run_roundtable",
    "start_lesson",
    "tutor_feedback",
]
