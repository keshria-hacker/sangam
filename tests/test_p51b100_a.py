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
    req = (ROOT / "docs/planning/requirements/REQ-B-BIG-APPS.md").read_text(encoding="utf-8")
    record = (ROOT / "docs/planning/phase51/P51B100-A.md").read_text(encoding="utf-8")
    assert "B100 chunk re-audit addendum (2026-12-22)" in req
    assert "A1–B6" in req and "43 rows" in req
    for row in [f"A{i}" for i in range(1, 11)] + [f"B{i}" for i in range(1, 7)]:
        assert f"| {row} |" in req
        assert row in record
    assert "have 1, partial 15" in record
