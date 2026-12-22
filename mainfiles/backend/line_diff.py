"""line_diff.py — line diffs that cannot go quadratic (P27-PERF).

``difflib.SequenceMatcher`` with ``autojunk=False`` is quadratic on
alternating edits: measured on this machine, diffing two texts
with every second line changed took 0.07 / 0.28 / 1.17 s CPU at
1k / 2k / 4k lines (~4x per doubling), so a 40k-line file inside
the 1 MiB snapshot cap extrapolates past 100 s — a hang on the
hunk-review endpoint, the everyday text compare (10k-line cap,
~7 s), the quality preview, and the agent write-file diff (which
computed the whole diff only to truncate it to 2,000 chars).

This module keeps semantics where they are pinned and bounds the
rest:

- Small inputs (``len(old) * len(new) <= 1_000_000``, i.e. up to
  roughly 1,000x1,000 lines) delegate to ``difflib`` exactly, so
  ordinary diffs, hunk ids and added/removed counts are
  byte-identical to before.
- Large inputs use patience diff: lines unique in both texts are
  anchors, a longest increasing subsequence keeps them in order,
  and the segments between anchors recurse. Alternating edits
  anchor on every unchanged line, so the pathological case becomes
  linear. A segment with no anchors falls back to ``difflib`` when
  small, or one coarse replace opcode when large — always a valid
  diff (applying the opcodes reconstructs the new text exactly,
  pinned by fuzz tests), only the granularity coarsens.
- Total anchor-scanning work is budgeted; a crafted input that
  keeps peeling one anchor off a huge segment exhausts the budget
  and the remainder becomes one replace opcode instead of
  rescanning quadratically.

Opcodes use difflib's shape: ``(tag, i1, i2, j1, j2)`` with tag in
``equal/delete/insert/replace``, covering both sequences fully,
in order, with adjacent equal blocks merged.
"""

from __future__ import annotations

import difflib
from bisect import bisect_left
from collections.abc import Iterator, Sequence

# Exact-difflib budget: 1,000x1,000 lines measured ~0.07 s CPU
# worst-case (alternating edits); ordinary files stay identical.
_EXACT_PRODUCT = 1_000_000
# A no-anchor segment at or below this product still gets the
# fine-grained difflib treatment inside a large diff.
_SEGMENT_PRODUCT = 250_000


def _merge(opcodes: list[tuple]) -> list[tuple]:
    merged: list[tuple] = []
    for tag, i1, i2, j1, j2 in opcodes:
        if i1 == i2 and j1 == j2:
            continue
        if (merged and tag == "equal" and merged[-1][0] == "equal"
                and merged[-1][2] == i1 and merged[-1][4] == j1):
            merged[-1] = ("equal", merged[-1][1], i2, merged[-1][3], j2)
        else:
            merged.append((tag, i1, i2, j1, j2))
    return merged


def _lis_anchors(pairs: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Longest subsequence of (old_pos, new_pos) increasing in both.

    ``pairs`` arrives sorted by old_pos with distinct new_pos, so a
    patience-sorting LIS over new_pos gives anchors that are in
    order in both texts.
    """
    tails: list[int] = []          # smallest tail new_pos per length
    tail_pair: list[int] = []      # index into pairs for that tail
    parent: list[int] = [-1] * len(pairs)
    for idx, (_old_pos, new_pos) in enumerate(pairs):
        slot = bisect_left(tails, new_pos)
        if slot == len(tails):
            tails.append(new_pos)
            tail_pair.append(idx)
        else:
            tails[slot] = new_pos
            tail_pair[slot] = idx
        if slot:
            parent[idx] = tail_pair[slot - 1]
    out: list[tuple[int, int]] = []
    if tail_pair:
        idx = tail_pair[-1]
        while idx != -1:
            out.append(pairs[idx])
            idx = parent[idx]
        out.reverse()
    return out


def _patience_opcodes(old: Sequence, new: Sequence) -> list[tuple]:  # noqa: PLR0912, PLR0915 — one segment loop, read top-down
    opcodes: list[tuple] = []
    # Work budget: anchor scans are linear in segment size; without
    # a cap, peeling one anchor per scan is quadratic. 8x the input
    # is generous for real diffs (alternating edits scan ~2x).
    budget = 8 * (len(old) + len(new)) + 1024
    # Explicit stack of segments; processed left-to-right via a
    # reversed push so opcodes come out in order.
    stack: list[tuple[int, int, int, int]] = [(0, len(old), 0, len(new))]
    while stack:
        i1, i2, j1, j2 = stack.pop()
        # Common prefix/suffix inside the segment: exact, and it
        # keeps anchor scans off already-equal runs.
        start_i, start_j = i1, j1
        while i1 < i2 and j1 < j2 and old[i1] == new[j1]:
            i1 += 1
            j1 += 1
        end_i, end_j = i2, j2
        while end_i > i1 and end_j > j1 and old[end_i - 1] == new[end_j - 1]:
            end_i -= 1
            end_j -= 1
        suffix = (end_i, i2, end_j, j2) if end_i < i2 else None
        if i1 > start_i:
            opcodes.append(("equal", start_i, i1, start_j, j1))
        if i1 >= end_i or j1 >= end_j:
            if i1 < end_i:
                opcodes.append(("delete", i1, end_i, j1, j1))
            if j1 < end_j:
                opcodes.append(("insert", i1, i1, j1, end_j))
            if suffix:
                opcodes.append(("equal", *suffix))
            continue
        segment_work = (end_i - i1) + (end_j - j1)
        if segment_work > budget:
            opcodes.append(("replace", i1, end_i, j1, end_j))
            if suffix:
                opcodes.append(("equal", *suffix))
            continue
        budget -= segment_work
        # Unique-in-both lines are anchors.
        old_positions: dict = {}
        for pos in range(i1, end_i):
            line = old[pos]
            old_positions[line] = pos if line not in old_positions else -1
        new_positions: dict = {}
        for pos in range(j1, end_j):
            line = new[pos]
            new_positions[line] = pos if line not in new_positions else -1
        pairs = sorted(
            (old_pos, new_positions[line])
            for line, old_pos in old_positions.items()
            if old_pos >= 0 and new_positions.get(line, -1) >= 0
        )
        anchors = _lis_anchors(pairs)
        if not anchors:
            if (end_i - i1) * (end_j - j1) <= _SEGMENT_PRODUCT:
                matcher = difflib.SequenceMatcher(
                    a=list(old[i1:end_i]), b=list(new[j1:end_j]),
                    autojunk=False)
                opcodes.extend(
                    (tag, a + i1, b + i1, c + j1, d + j1)
                    for tag, a, b, c, d in matcher.get_opcodes())
            else:
                opcodes.append(("replace", i1, end_i, j1, end_j))
            if suffix:
                opcodes.append(("equal", *suffix))
            continue
        # Push sub-segments right-to-left; anchors become equal
        # opcodes emitted between them via marker segments.
        pieces: list[tuple[int, int, int, int]] = []
        prev_i, prev_j = i1, j1
        for anchor_i, anchor_j in anchors:
            pieces.append((prev_i, anchor_i, prev_j, anchor_j))
            pieces.append((anchor_i, anchor_i + 1, anchor_j, anchor_j + 1))
            prev_i, prev_j = anchor_i + 1, anchor_j + 1
        pieces.append((prev_i, end_i, prev_j, end_j))
        if suffix:
            pieces.append(suffix)
        stack.extend(reversed(pieces))
    return _merge(opcodes)


def line_opcodes(old: Sequence, new: Sequence,
                 *, exact_product: int = _EXACT_PRODUCT) -> list[tuple]:
    """Difflib-shaped opcodes; exact difflib for small inputs.

    ``exact_product`` lets a caller with a tighter latency budget
    (track-changes review, FIX27-B) switch to patience sooner; the
    default keeps every existing caller's semantics unchanged."""
    if len(old) * len(new) <= exact_product:
        return difflib.SequenceMatcher(
            a=list(old), b=list(new), autojunk=False).get_opcodes()
    return _patience_opcodes(old, new)


def grouped_opcodes(opcodes: list[tuple], n: int = 3) -> Iterator[list[tuple]]:
    """Mirror ``SequenceMatcher.get_grouped_opcodes`` on our opcodes."""
    codes = list(opcodes)
    if not codes:
        codes = [("equal", 0, 1, 0, 1)]
    if codes[0][0] == "equal":
        tag, i1, i2, j1, j2 = codes[0]
        codes[0] = (tag, max(i1, i2 - n), i2, max(j1, j2 - n), j2)
    if codes[-1][0] == "equal":
        tag, i1, i2, j1, j2 = codes[-1]
        codes[-1] = (tag, i1, min(i2, i1 + n), j1, min(j2, j1 + n))
    group: list[tuple] = []
    for tag, i1, i2, j1, j2 in codes:
        if tag == "equal" and i2 - i1 > 2 * n:
            group.append((tag, i1, min(i2, i1 + n), j1, min(j2, j1 + n)))
            yield group
            group = [(tag, max(i1, i2 - n), i2, max(j1, j2 - n), j2)]
            continue
        group.append((tag, i1, i2, j1, j2))
    if group and not (len(group) == 1 and group[0][0] == "equal"):
        yield group


def unified_diff(old: Sequence, new: Sequence, *,  # noqa: PLR0913 — mirrors difflib.unified_diff
                 fromfile: str = "", tofile: str = "",
                 n: int = 3, lineterm: str = "\n") -> Iterator[str]:
    """``difflib.unified_diff`` shape; exact for small inputs."""
    if len(old) * len(new) <= _EXACT_PRODUCT:
        yield from difflib.unified_diff(
            old, new, fromfile=fromfile, tofile=tofile, n=n,
            lineterm=lineterm)
        return
    started = False
    for group in grouped_opcodes(line_opcodes(old, new), n):
        if not started:
            started = True
            yield f"--- {fromfile}{lineterm}"
            yield f"+++ {tofile}{lineterm}"
        first, last = group[0], group[-1]
        old_range = _format_range_unified(first[1], last[2])
        new_range = _format_range_unified(first[3], last[4])
        yield f"@@ -{old_range} +{new_range} @@{lineterm}"
        for tag, i1, i2, j1, j2 in group:
            if tag == "equal":
                for line in old[i1:i2]:
                    yield " " + line
                continue
            if tag in ("replace", "delete"):
                for line in old[i1:i2]:
                    yield "-" + line
            if tag in ("replace", "insert"):
                for line in new[j1:j2]:
                    yield "+" + line


def _format_range_unified(start: int, stop: int) -> str:
    # Same convention as difflib._format_range_unified.
    beginning = start + 1
    length = stop - start
    if length == 1:
        return str(beginning)
    if not length:
        beginning -= 1
    return f"{beginning},{length}"
