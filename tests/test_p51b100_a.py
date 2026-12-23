"""P51B100-A: REQ-B A1-B6 re-audit + code-block edit fix.

Probed at base in backend/chat_perfection.py (REQ-B A8 edit/
regenerate surface): replacing a code block with a body that
itself contains a fence line (a markdown example) kept the old
fence, so that line closed the block early, the rest escaped as
prose, phantom blocks appeared, and the next edit hit the wrong
block. Also push_version deduped against the full text while
storing a truncated copy, so a >100k outgoing reply was kept as
a duplicate version every time.
"""
from pathlib import Path

from backend.chat_perfection import (
    MAX_VERSION_CHARS,
    code_block_languages,
    push_version,
    replace_code_block,
)

ROOT = Path(__file__).resolve().parents[1]

CONTENT = (
    "Before\n```python\nold()\n```\nAfter\n```js\nkeep()\n```\n"
)


def test_replace_body_with_fence_stays_one_block():
    body = "print('x')\n```\nnot prose\n```python\nprint('y')"
    out = replace_code_block(CONTENT, 0, body)
    assert code_block_languages(out) == ["python", "js"]
    assert body in out
    assert out.startswith("Before\n````python\n")
    assert "\nAfter\n```js\nkeep()\n```\n" in out


def test_next_edit_after_fence_body_hits_right_block():
    body = "print('x')\n```\nnot prose"
    out = replace_code_block(CONTENT, 0, body)
    out2 = replace_code_block(out, 1, "changed()")
    assert "changed()" in out2
    assert body in out2
    assert code_block_languages(out2) == ["python", "js"]


def test_longer_fence_in_body_lengthens_further():
    out = replace_code_block(CONTENT, 0, "a\n````\nb")
    assert out.startswith("Before\n`````python\n")
    assert code_block_languages(out) == ["python", "js"]


def test_tilde_fence_body():
    out = replace_code_block("~~~python\nold\n~~~\n", 0, "x\n~~~\ny")
    assert out == "~~~~python\nx\n~~~\ny\n~~~~\n"
    assert code_block_languages(out) == ["python"]


def test_plain_replace_keeps_original_fence():
    out = replace_code_block(CONTENT, 1, "let y = 2")
    assert out == CONTENT.replace("keep()", "let y = 2")


def test_push_version_truncated_duplicate_not_kept_twice():
    big = "a" * (MAX_VERSION_CHARS + 1)
    gen = push_version({}, content=big, model="m", reason="edited")
    gen = push_version(gen, content=big, model="m", reason="edited")
    assert len(gen["versions"]) == 1
    assert len(gen["versions"][0]["content"]) == MAX_VERSION_CHARS


def test_req_b_ab_chunk_reaudit_pinned():
    # Suite Y1 re-pin: per-batch doc literals expired at the
    # development-one freeze (deleted batch records are history,
    # never re-added). Durable current-truth invariants only.
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    def read(rel):
        return (root / rel).read_text(encoding="utf-8")
    state = read("docs/planning/CURRENT_STATE.md")
    assert "development-one" in state
    assert "729 Implemented / 4 Partially / 0 Not implemented of 733" in state
    assert "454,508 / 455,000" in state
    assert "No push" in state and "no ZIP" in state
    index = read("docs/README.md")
    assert "729 Implemented / 4 Partially" in index
    assert "planning/CURRENT_STATE.md" in index
    assert "Where things live" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|", links, re.M)]
    assert nums == list(range(1, 123))
    for rel in ("README.md", "ARCHITECTURE.md",
                "docs/planning/HANDOVER.md"):
        assert "Sangam" in read(rel), rel
