"""track_changes.py — P15-OFFICE track-changes-lite.

Sangam documents are immutable whole-content version snapshots (no live
suggestion markup in the editor), so review is a diff between two saved
versions: each line-level change can be kept or undone individually, and
applying the decisions produces a draft the user saves as a new version.
History is never rewritten. Pure stdlib, no AI, weak-laptop
friendly; bounds mirror the existing revision-diff endpoint.
"""
from __future__ import annotations

import re

from .line_diff import line_opcodes

MAX_CHARS = 128_000
MAX_LINES = 1_500
# Word-level segments are for readability; a huge changed block falls
# back to whole-block removed/added instead of an O(n^2) token diff.
_MAX_SEGMENT_TOKENS = 4_000
# FIX27-B: raw difflib here was super-quadratic on a fully-rewritten
# document inside the caps above (measured on the throttled VM:
# 200 all-changed lines 0.5 s, 400 lines 4.9 s, 1,500 lines minutes)
# and ran on the event loop, freezing every chat. line_diff is exact
# difflib for ordinary documents and patience-bounded beyond this
# product (the artifact-diff / hunk-review precedent); opcodes still
# partition both texts, so keep-all/undo-all stay byte-exact and
# review/apply recompute the same change ids.
_EXACT_PRODUCT = 250_000
_TOKEN = re.compile(r"\w+|[^\w\s]|\s+", re.UNICODE)


class TrackChangesError(ValueError):
    """Caller-actionable review failure (routes map to 422)."""


def _lines(old: str, new: str) -> tuple[list[str], list[str]]:
    if max(len(old), len(new)) > MAX_CHARS:
        raise TrackChangesError(
            "These versions are too large to review change by change "
            f"(over {MAX_CHARS:,} characters). Compare them in History "
            "instead.")
    old_lines = old.splitlines(keepends=True)
    new_lines = new.splitlines(keepends=True)
    if max(len(old_lines), len(new_lines)) > MAX_LINES:
        raise TrackChangesError(
            "These versions are too large to review change by change "
            f"(over {MAX_LINES:,} lines). Compare them in History "
            "instead.")
    return old_lines, new_lines


def change_opcodes(old: str, new: str):
    old_lines, new_lines = _lines(old, new)
    return old_lines, new_lines, line_opcodes(
        old_lines, new_lines, exact_product=_EXACT_PRODUCT)


def word_segments(old_text: str, new_text: str) -> list[dict]:
    """Word-level equal/added/removed segments reconstructing both sides."""
    if not old_text:
        return [{"kind": "added", "text": new_text}] if new_text else []
    if not new_text:
        return [{"kind": "removed", "text": old_text}]
    old_tokens = _TOKEN.findall(old_text)
    new_tokens = _TOKEN.findall(new_text)
    if max(len(old_tokens), len(new_tokens)) > _MAX_SEGMENT_TOKENS:
        return [{"kind": "removed", "text": old_text},
                {"kind": "added", "text": new_text}]
    segments: list[dict] = []

    def push(kind: str, text: str) -> None:
        if not text:
            return
        if segments and segments[-1]["kind"] == kind:
            segments[-1]["text"] += text
        else:
            segments.append({"kind": kind, "text": text})

    for tag, i1, i2, j1, j2 in line_opcodes(
            old_tokens, new_tokens, exact_product=_EXACT_PRODUCT):
        if tag in ("delete", "replace"):
            push("removed", "".join(old_tokens[i1:i2]))
        if tag in ("insert", "replace"):
            push("added", "".join(new_tokens[j1:j2]))
        if tag == "equal":
            push("equal", "".join(old_tokens[i1:i2]))
    return segments


def review_changes(old: str, new: str) -> dict:
    """Readable change list between two saved versions."""
    old_lines, new_lines, opcodes = change_opcodes(old, new)
    changes = []
    counts = {"added": 0, "removed": 0, "changed": 0}
    for tag, i1, i2, j1, j2 in opcodes:
        if tag == "equal":
            continue
        kind = {"insert": "added", "delete": "removed"}.get(tag, "changed")
        counts[kind] += 1
        old_text = "".join(old_lines[i1:i2]).rstrip("\n").rstrip("\r")
        new_text = "".join(new_lines[j1:j2]).rstrip("\n").rstrip("\r")
        changes.append({
            "id": len(changes),
            "kind": kind,
            "old_text": old_text,
            "new_text": new_text,
            "segments": word_segments(old_text, new_text),
        })
    return {
        "identical": not changes,
        "counts": {**counts, "total": len(changes)},
        "changes": changes,
    }


def apply_decisions(old: str, new: str,
                    decisions: dict) -> tuple[str, int, int]:
    """(content, kept, undone) — keep takes the new lines, undo the old.

    Undecided changes are kept. Keep-all reproduces ``new`` and undo-all
    reproduces ``old`` byte for byte, because hunks partition both texts.
    """
    old_lines, new_lines, opcodes = change_opcodes(old, new)
    total = sum(1 for tag, *_ in opcodes if tag != "equal")
    normalised: dict[int, str] = {}
    for key, value in (decisions or {}).items():
        try:
            change_id = int(key)
        except (TypeError, ValueError):
            raise TrackChangesError(
                f"Unknown change {key!r} — reload the review and try "
                "again.") from None
        if not 0 <= change_id < total:
            raise TrackChangesError(
                f"Unknown change {change_id} — reload the review and "
                "try again.")
        if value not in ("keep", "undo"):
            raise TrackChangesError(
                "Each change must be kept or undone — reload the review "
                "and try again.")
        normalised[change_id] = value
    out: list[str] = []
    change_id = kept = undone = 0
    for tag, i1, i2, j1, j2 in opcodes:
        if tag == "equal":
            out.extend(old_lines[i1:i2])
            continue
        if normalised.get(change_id, "keep") == "keep":
            out.extend(new_lines[j1:j2])
            kept += 1
        else:
            out.extend(old_lines[i1:i2])
            undone += 1
        change_id += 1
    return "".join(out), kept, undone
