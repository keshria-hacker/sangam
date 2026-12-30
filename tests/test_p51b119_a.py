"""P51B119-A: continuation join parity (display == saved).

P51B118-A found the one divergence its probe could not fix in a
no-behaviour-change batch: JS joined "First part." +
"Second part." with a single newline, the backend with a
paragraph break. The backend is right — P51B25-A decided a
sentence terminator owns the join and the paragraph break is
what gets saved (pinned since FIX41-B); the JS mirror simply
never got that guard, so the screen disagreed with the saved
reply. The JS labelled-section block now carries the same
terminator guard, and its list-item shape mirrors the backend
_item exactly (the old \\w+[.)] also caught Q1./Q2. sections
before the label rule could give them the paragraph break).

The probe also found the reverse gap: the JS label match is
case-insensitive, the backend was not, so a lowercase restart
("step 2: ...") showed a new line but was saved glued. The
backend label/Q matches are now case-insensitive too, so the
saved text takes the line break the screen already showed.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"

# (prefix, continuation, expected join) — expected is the
# decided correct text, asserted on BOTH sides.
CASES = [
    # The 118-A divergence: paragraph break wins after a
    # sentence terminator, even for labelled sections.
    ("First part.", "Second part.", "First part.\n\nSecond part."),
    ("First part!", "Second part.", "First part!\n\nSecond part."),
    ("Step 1: Open it.", "Step 2: Close it.",
     "Step 1: Open it.\n\nStep 2: Close it."),
    ("Q1. What is it.", "Q2. Why is it.",
     "Q1. What is it.\n\nQ2. Why is it."),
    ("Note: careful here.", "Warning: danger ahead.",
     "Note: careful here.\n\nWarning: danger ahead."),
    ("Pros: fast.", "Cons: slow.", "Pros: fast.\n\nCons: slow."),
    # No terminator: a labelled section still takes one line.
    ("First part", "Second part", "First part\nSecond part"),
    ("Step 1: Open it", "Step 2: Close it",
     "Step 1: Open it\nStep 2: Close it"),
    ("Q1. What is", "Q2. Why is", "Q1. What is\nQ2. Why is"),
    # Lowercase restart: line break on screen AND in saved text
    # (was glued when saved).
    ("Step 1: Open it", "step 2: Close it",
     "Step 1: Open it\nstep 2: Close it"),
    ("q1. What is it", "q2. Why is it",
     "q1. What is it\nq2. Why is it"),
    # Lowercase continuation after a terminator is mid-sentence:
    # one space, no paragraph break, both sides.
    ("Step 1: Open it.", "step 2: Close it.",
     "Step 1: Open it. step 2: Close it."),
    # True list items keep a single newline even after a full
    # stop (they are items, not sections).
    ("1. First item.", "2. Second item.",
     "1. First item.\n2. Second item."),
    ("a) First.", "b) Second.", "a) First.\nb) Second."),
    ("- First item.", "- Second item.",
     "- First item.\n- Second item."),
    # Controls: mid-word glue and plain sentence joins unchanged.
    ("Hello wor", "world again", "Hello world again"),
    ("The answer is", " 42.", "The answer is 42."),
    ("First part.", "then go", "First part. then go"),
]


def test_backend_join_expected():
    from backend.continuation import join_continuation
    for prefix, continuation, expected in CASES:
        assert join_continuation(prefix, continuation) == expected, (
            prefix, continuation)


def test_js_join_matches_backend_and_expected():
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    from backend.continuation import join_continuation
    pairs = [(p, c) for p, c, _ in CASES]
    module = (FE / "js/features/chat/continuation_join.js").as_uri()
    script = (
        f"const m = await import({json.dumps(module)});"
        f"const cases = {json.dumps(pairs)};"
        "console.log(JSON.stringify("
        "cases.map(c => m.joinContinuation(c[0], c[1]))))")
    out = subprocess.run([node, "--input-type=module", "-e", script],
                         capture_output=True, text=True, timeout=30, check=False)
    assert out.returncode == 0, out.stderr
    js = json.loads(out.stdout)
    for (prefix, continuation, expected), got in zip(CASES, js, strict=False):
        assert got == expected, (prefix, continuation, got)
        assert got == join_continuation(prefix, continuation)
