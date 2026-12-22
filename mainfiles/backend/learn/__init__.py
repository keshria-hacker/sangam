"""
backend.learn — learning mode (the classroom interactive classroom pattern).

Teacher agent produces structured, research-first lessons; Tutor agent
gives Socratic feedback on the learner's answers. Gated by FEATURE_LEARNING.

P3-61 adds the multi-agent classroom on top: classmates + roundtable
(``classmates``), project-based learning with milestones (``pbl``),
generated slide decks (``slides``), @-mention knowledge scoping for
lessons (``scoping``), and one deterministic guided scenario
(``scenario``).

P37-PERF: the public names resolve lazily (PEP 562). Startup only
needs this package for table registration (``learn.pbl`` /
``learn.progress``) and the extension manifest; importing the
package used to also compile classmates/scenario/scoping/slides —
and, through scoping, ``multimodal_rag`` — before the app could
answer. First attribute access loads the owning submodule and
caches the identical object, so ``from backend.learn import X``
behaves exactly as before.
"""
from __future__ import annotations

import importlib as _importlib

_LAZY_NAMES = {
    "MAX_ROUNDS": "classmates",
    "Roundtable": "classmates",
    "run_roundtable": "classmates",
    "Feedback": "classroom",
    "LearnError": "classroom",
    "Lesson": "classroom",
    "start_lesson": "classroom",
    "tutor_feedback": "classroom",
    "PBLSession": "pbl",
    "pbl_session_out": "pbl",
    "Scenario": "scenario",
    "advance_scenario": "scenario",
    "generate_scenario": "scenario",
    "parse_lesson_scope": "scoping",
    "parse_scope": "scoping",
    "resolve_scope_files": "scoping",
    "Deck": "slides",
    "generate_slides": "slides",
}


def __getattr__(name: str):
    submodule = _LAZY_NAMES.get(name)
    if submodule is None:
        raise AttributeError(
            f"module {__name__!r} has no attribute {name!r}")
    value = getattr(
        _importlib.import_module(f".{submodule}", __name__), name)
    globals()[name] = value  # cache: identical object from now on
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))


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
