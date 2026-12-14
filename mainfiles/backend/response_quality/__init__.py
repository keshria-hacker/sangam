"""
backend.response_quality — output quality: the slop lint cleanup + ADHD-friendly
formatting (petergyang/the slop lint, ayghri/the ADHD formatter).

Runs at persistence time on the fully-collected text (never the live stream),
alongside the confidence hedge in response_postprocessor.
"""
from __future__ import annotations

from .adhd import (
    adhd_format,
    adhd_style_enabled,
    adhd_style_text,
    apply_adhd_style_to_messages,
    build_state_strip,
    concise_replies_active,
    pre_send_check,
    restate_state,
)
from .eval import run_eval
from .humanizer import HONEST_NOTE, natural_rewrite
from .slop import detect_slop, remove_slop, remove_slop_with_changes
from .structure import detect_structure, readability_report


def apply_quality(
    text: str,
    *,
    no_slop: bool = False,
    adhd_friendly: bool = False,
) -> tuple[str, dict[str, int]]:
    """Apply enabled quality passes. Returns (text, stats)."""
    stats = {"slop_removed": 0, "adhd_changes": 0}
    if not text or not text.strip():
        return text, stats
    if no_slop:
        text, stats["slop_removed"] = remove_slop(text)
    if adhd_friendly:
        text, stats["adhd_changes"] = adhd_format(text)
    return text, stats


def register_quality_extension() -> bool:
    """Project response quality into the unified extension registry."""
    try:
        from ..extensions import ExtensionKind, ExtensionManifest, extensions
    except ImportError:
        return False
    extensions.register(
        ExtensionManifest(
            name="capability:response_quality",
            version="1.0.0",
            kind=ExtensionKind.CAPABILITY,
            description="Response quality: AI-slop cleanup and ADHD-friendly formatting.",
            enabled_by_default=True,
        )
    )
    return True


__all__ = [
    "HONEST_NOTE",
    "adhd_format",
    "adhd_style_enabled",
    "adhd_style_text",
    "apply_adhd_style_to_messages",
    "apply_quality",
    "build_state_strip",
    "concise_replies_active",
    "detect_slop",
    "detect_structure",
    "natural_rewrite",
    "pre_send_check",
    "readability_report",
    "register_quality_extension",
    "remove_slop",
    "remove_slop_with_changes",
    "restate_state",
    "run_eval",
]
