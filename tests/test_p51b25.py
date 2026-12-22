"""P51B25-A/J: tiny-model repetition loop + auth-first shortcut gate.

Snake length-loop variance: anti-loop sampling defaults for tiny
long replies (Tune wins), a stream repetition detector that stops
the burn early as a length finish (Continue offered), concise code
steering. Swarm J reroute: app shortcuts inert behind login and
composer popovers init after login, first-load still under budget.
Record: docs/planning/phase51/P51B25.md.
"""
from __future__ import annotations

import gzip
import os
import re
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.providers.ollama import (  # noqa: E402
    repetition_loop_detected,
    tiny_anti_loop_options,
)

APP = (_ROOT / "mainfiles/frontend/js/app.js").read_text(encoding="utf-8")
OLLAMA = (_ROOT / "mainfiles/backend/providers/ollama.py").read_text(encoding="utf-8")
STREAM = (_ROOT / "mainfiles/backend/api_routes/chat_stream_routes.py").read_text(encoding="utf-8")


def _msgs(user):
    return [{"role": "user", "content": user}]


def test_anti_loop_only_tiny_long_reply():
    assert tiny_anti_loop_options(
        "qwen2.5:0.5b", _msgs("write a snake game in python"), {}) == {
            "repeat_penalty": 1.18, "repeat_last_n": 256}
    # Plain tiny chat keeps fast defaults.
    assert tiny_anti_loop_options("qwen2.5:0.5b", _msgs("hi"), {}) == {}
    # Bigger local model untouched.
    assert tiny_anti_loop_options(
        "llama3.1:8b", _msgs("write a snake game in python"), {}) == {}


def test_anti_loop_tune_sampling_wins():
    assert tiny_anti_loop_options(
        "gemma3:1b", _msgs("snake game banao"),
        {"repeat_penalty": 1.0}) == {}


def test_detector_same_line_loop():
    text = "```python\n" + "snake.append(new_head_position)\n" * 8
    assert repetition_loop_detected(text)


def test_detector_cycle_loop():
    block = "move_snake_forward_one_step()\ndraw_the_board_again_now()\n"
    assert repetition_loop_detected(block * 5)


def test_detector_honest_code_not_flagged():
    code = "\n".join(f"value_{i} = compute_step_number_{i}()" for i in range(40))
    assert not repetition_loop_detected(code)
    # Short structural repeats are honest code.
    assert not repetition_loop_detected("else:\n    pass\n" * 10)
    assert not repetition_loop_detected("short reply")


def test_stream_stops_loop_as_length():
    assert "repetition_loop_detected(streamed_text)" in OLLAMA
    assert '"repetition_loop"' in OLLAMA
    assert "FinishReason.LENGTH" in OLLAMA


def test_continue_paragraph_break_after_full_stop():
    from backend.continuation import join_continuation
    assert join_continuation("First part.", "Second part.") == \
        "First part.\n\nSecond part."
    # Label sections without a terminator still take one line.
    assert join_continuation("First, do this", "Second, do that") == \
        "First, do this\nSecond, do that"


def test_concise_code_steering():
    assert "under 120 lines" in STREAM
    assert "never repeat a line or block" in STREAM


def test_auth_first_shortcuts_inert_behind_login():
    assert "authOverlay" in APP
    assert "app shortcuts stay inert behind login" in APP


def test_popovers_init_after_login_once():
    init_body = APP[APP.index("async function init()"):]
    assert "initPopovers();" not in init_body
    assert "popoversReady" in APP


def test_first_load_454621_under_budget():
    frontend = _ROOT / "mainfiles/frontend"
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [frontend / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [frontend / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    total = sum(len(gzip.compress(p.read_bytes(), compresslevel=9,
                                  mtime=0)) for p in files)
    # Exact pin retired P51B90-G (seam repins each batch);
    # budget is the durable invariant.
    assert total < 455000
