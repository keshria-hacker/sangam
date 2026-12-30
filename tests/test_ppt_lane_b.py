"""PPT defect re-verification lane B (owner slides 6-10).

6 action bar while Thinking: already fixed (defect B) — pinned here
  for message + code actions on the generating flag.
7/8 brown bracket on mouse click in Thought/code: the container
  outline was :focus-within, so any click inside drew it. Keyboard
  focus on the scroller itself keeps a ring; mouse gets none.
9 Continue: multi-line preamble / close+lead-in+reopen stacked a
  second html block or glued prose into the code.
10 scroll fade: menu already faded both ends (defect A); the code
  block itself had no fade at either end.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

from backend.continuation import join_continuation  # noqa: E402

CSS = (FE / "css/style.css").read_text(encoding="utf-8")
MARKDOWN = (FE / "js/shared/markdown.js").read_text(encoding="utf-8")


def test_slide6_no_actions_while_generating():
    assert (".messages[data-generating] "
            ":is(.msg-actions,.copy-code-btn){display:none;}") in CSS


def test_slides7_8_bracket_only_for_keyboard_focus():
    # Mouse click inside Thought/code/answer: no container outline.
    assert ".assistant-response:focus-within" not in CSS
    assert ".code-block:focus-within" not in CSS
    assert ".msg-reasoning details:focus-within" not in CSS
    # Keyboard focus on the scroller itself still rings the block,
    # and the inner element does not draw a second ring.
    assert ".code-block:has(>pre:focus-visible)" in CSS
    assert ".code-block>pre:focus-visible{outline:none;}" in CSS
    # Thought summary rings itself on keyboard focus only.
    assert ".msg-thinking summary:focus-visible{outline:2px" in CSS


def test_slide10_code_and_menu_fade_both_ends():
    for cls in ("menu-more-below", "menu-more-above",
                "menu-more-above.menu-more-below"):
        rule = CSS[CSS.index(f").{cls}{{mask-image"):]
        assert ".msg-more-menu" in CSS[:CSS.index(f").{cls}{{mask-image")]
        assert rule.startswith(f").{cls}{{mask-image:linear-gradient")
    # Code scrollers (final + streaming) share the menu fade rules
    # and sync on scroll and on paint.
    assert CSS.count(".code-block pre,pre[data-stream-code],") == 3
    assert "syncScrollFade" in MARKDOWN
    assert "pre.addEventListener('scroll'" in MARKDOWN


PREFIX = "```html\n<body>\n<h1>Hi"
CASES = [
    # Multi-line preamble before a reopened fence.
    ("I will continue the code now.\n"
     "The remaining part completes the game:\n"
     "```html\n</h1>\n</body>\n```",
     "```html\n<body>\n<h1>Hi</h1>\n</body>\n```"),
    # Bare close, lead-in, reopen.
    ("```\nHere is the rest:\n```html\n</h1>\n</body>\n```",
     "```html\n<body>\n<h1>Hi</h1>\n</body>\n```"),
    # Remainder, close, lead-in, reopen, sources: one block.
    ("</h1>\n```\nNow the script part:\n"
     "```html\n<script>go()</script>\n</body>\n```\nSources: x",
     "```html\n<body>\n<h1>Hi</h1>\n<script>go()</script>\n"
     "</body>\n```\nSources: x"),
    # Real prose after finished code is never eaten.
    ("</h1>\n</body>\n```\nThat completes the page. "
     "Open it in a browser.",
     "```html\n<body>\n<h1>Hi</h1>\n</body>\n```\n"
     "That completes the page. Open it in a browser."),
    # Code between fences is not a lead-in.
    ("</h1>\n```\nconst x = 1;\n```html\n<p>More</p>\n```",
     "```html\n<body>\n<h1>Hi</h1>\n```\nconst x = 1;\n"
     "```html\n<p>More</p>\n```"),
]


@pytest.mark.parametrize("cont,expected", CASES)
def test_slide9_continue_completes_main_code(cont, expected):
    assert join_continuation(PREFIX, cont) == expected


def test_slide9_js_mirror_matches_backend():
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    module = (FE / "js/features/chat/continuation_join.js").as_uri()
    cases = [[PREFIX, cont] for cont, _ in CASES]
    script = (f"const m = await import({json.dumps(module)});"
              f"const cases = {json.dumps(cases)};"
              "console.log(JSON.stringify("
              "cases.map(c => m.joinContinuation(c[0], c[1]))))")
    out = subprocess.run([node, "--input-type=module", "-e", script],
                         capture_output=True, text=True, timeout=30,
                         check=False)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == [expected for _, expected in CASES]
