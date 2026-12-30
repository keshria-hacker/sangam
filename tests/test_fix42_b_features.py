"""FIX42-B: length/code/analyze/features (owner 2026-12-19).

Replies still stopped at the length limit for plain phrasings
("snake game please"), prose Continue was saved with a blank
line mid-word while the screen showed glued text, Run refused
ordinary Python (class, __main__ guard, time/heapq imports,
iter/next), numeric Analyze fell through to a tiny/no model,
and image no-engine errors spoke in env vars.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

CHAT = (ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(encoding="utf-8")
JOIN_JS = (ROOT / "mainfiles/frontend/js/features/chat"
           / "continuation_join.js").read_text(encoding="utf-8")  # P51B118-A lazy split
INSTANT_JS = (ROOT / "mainfiles/frontend/js/features/chat"
              / "instant_commands.js").read_text(encoding="utf-8")
STREAM = (ROOT / "mainfiles/backend/api_routes"
          / "chat_stream_routes.py").read_text(encoding="utf-8")


def _budget(user, system=None, assistant=None):
    from backend.providers.ollama import ollama_tiny_reply_budget

    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": user})
    if assistant is not None:
        messages += [
            {"role": "assistant", "content": assistant},
            {"role": "user",
             "content": "Continue the previous response from "
                        "where it stopped."},
        ]
    return ollama_tiny_reply_budget("gemma3:1b", messages)


def test_plain_code_phrasings_get_room():
    for ask in ("snake game please", "I want a snake game",
                "game banao", "calculator banao", "todo app please",
                "algorithm for binary search",
                "leetcode solution for two sum",
                "make a calculator app", "website banao"):
        assert _budget(ask) == 2048, ask
    # Plain chat keeps the fast cap.
    assert _budget("hi") == 512
    assert _budget("who won the game yesterday") == 512


def test_long_form_analyze_research_get_room():
    assert _budget("analyze sales this month") == 2048
    assert _budget("write a long story about a farmer") == 2048
    assert _budget("summarize in detail") == 2048
    # Analyze mode / web material are long-form by construction.
    assert _budget("100 200 300",
                   system="Analyze mode. Answer in plain words") == 2048
    assert _budget("latest news [Web search reference material]") == 2048
    # Continue leg keeps the original ask's budget.
    assert _budget("snake game please",
                   assistant="Here is the game so far") == 2048


def test_code_guidance_shared_detector_and_runnable_form():
    assert "is_code_ask(_last_user_text)" in STREAM
    assert "_CODE_ASK_RE" not in STREAM
    assert "no input(), no open()" in STREAM
    assert "Run button shows it working" in STREAM


def test_join_continuation_prose_glues_mid_sentence():
    from backend.continuation import join_continuation

    assert join_continuation("Hello wor", "ld, how are you") == \
        "Hello world, how are you"
    assert join_continuation("The answer is", " 42.") == \
        "The answer is 42."
    # Clean sentence end keeps the paragraph break.
    assert join_continuation("First part.", "Second part.") == \
        "First part.\n\nSecond part."
    # Code fence: reopened fence dropped, glued at the cut.
    joined = join_continuation(
        "```python\nx = 1\n", "```python\ny = 2\n```")
    assert joined == "```python\nx = 1\ny = 2\n```"
    # Frontend mirrors the saved join (display == history).
    assert "export function joinContinuation" in JOIN_JS
    assert "joinContinuation(resumeResponse.content, collected)" in CHAT


def _run(code):
    from backend.programmatic_tools import run_programmatic

    return asyncio.run(run_programmatic(code, [], timeout=5))


def test_code_run_typical_small_model_python():
    snake = (
        "import random\n"
        "class Snake:\n"
        "    def __init__(self):\n"
        "        self.body = [(5, 5)]\n"
        "        self._score = 0\n"
        "    def move(self):\n"
        "        x, y = self.body[0]\n"
        "        self.body.insert(0, (x + 1, y))\n"
        "        self._score += 1\n"
        "def main():\n"
        "    s = Snake()\n"
        "    s.move()\n"
        "    print(s.body, s._score)\n"
        "if __name__ == '__main__':\n"
        "    main()\n")
    out = _run(snake)
    assert out["ok"] and out["output"] == "[(6, 5), (5, 5)] 1\n", out
    for code, expected in (
            ("import heapq\nprint(heapq.nsmallest(2, [3, 1, 2]))",
             "[1, 2]\n"),
            ("import time\nprint(time.time() > 0)", "True\n"),
            ("it = iter([1, 2])\nprint(next(it))", "1\n"),
            ("count = 0\ndef inc():\n    global count\n"
             "    count += 1\ninc()\nprint(count)", "1\n"),
            ("def g():\n    yield 1\n    yield 2\n"
             "print(list(g()))", "[1, 2]\n"),
            ("from dataclasses import dataclass\n"
             "@dataclass\nclass P:\n    x: int = 1\nprint(P().x)",
             "1\n"),
            ("class A:\n    def hi(self):\n        return 'A'\n"
             "class B(A):\n    def hi(self):\n"
             "        return super().hi() + 'B'\nprint(B().hi())",
             "AB\n"),
            ("print(type(3).__name__)", "int\n")):
        out = _run(code)
        assert out["ok"] and out["output"] == expected, (code, out)


def test_code_run_escapes_still_refused_plainly():
    from backend.programmatic_tools import ProgrammaticError, plain_code_run_problem, validate_code

    for code in ("import os\nprint(os.listdir())",
                 "result = open('/etc/passwd').read()",
                 "x = (1).__class__",
                 "x = '{0.__class__}'.format(1)",
                 "eval('1+1')",
                 "import subprocess"):
        try:
            validate_code(code)
        except ProgrammaticError as exc:
            assert "sandbox" in str(exc)
            assert "ClassDef" not in str(exc)
        else:  # pragma: no cover
            raise AssertionError(code)
    problem = plain_code_run_problem("import pygame\npygame.init()")
    assert problem and "window" in problem
    assert "install" not in problem  # pygame message is honest
    problem = plain_code_run_problem("import os")
    assert problem and "install" not in problem
    problem = plain_code_run_problem("import numpy")
    # FIX47-B: not "after installing" — much of this is stdlib the
    # sandbox omits; the honest wording is "does not have".
    assert problem and "does not have" in problem
    assert "install" not in problem


def test_code_run_runtime_error_is_plain():
    out = _run("print(missing_name)")
    assert not out["ok"]
    assert "used before it is defined" in out["error"]
    assert "NameError" in out["error"]  # detail kept
    out = _run("print(1 / 0)")
    assert "divides by zero" in out["error"]


def test_analyze_numbers_instant_no_model():
    from backend.instant_commands import parse_instant_command, run_instant_command

    for ask in ("analyze sales 100 200 300",
                "analyze this data: jan 100 feb 150 mar 120",
                "analyse 10, 20 and 30"):
        plan = parse_instant_command(ask)
        assert plan and plan["command"] == "analyze_numbers", ask
    # Look-alikes still fall through to the model. (RM-A: a single
    # stated number now earns plain instant guidance instead.)
    for ask in ("analyze my life story",
                "analyze sales report essay"):
        assert parse_instant_command(ask) is None, ask
    result = asyncio.run(run_instant_command(
        None, user_id="1", text="analyze sales 100 200 300"))
    assert result["handled"] and result["model_used"] is False
    message = result["message"]
    for marker in ("What we know", "total = 600",
                   "average = 600 / 3 = 200", "What it means",
                   "went up from 100 to 300 (+200, +200%)",
                   "Missing or unsure"):
        assert marker in message, marker
    # Frontend candidate sends the shape; backend decides.
    assert "analyze|analyse" in INSTANT_JS


def test_image_no_engine_plain_honesty():
    for path in ("mainfiles/backend/api_routes/image_routes.py",
                 "mainfiles/backend/image_ops.py",
                 "mainfiles/backend/image_gen/service.py"):
        src = (ROOT / path).read_text(encoding="utf-8")
        assert "image making is not set up" in src, path
        assert "nothing was made" in src, path
        assert "Set IMAGE_OPENAI_API_KEY" not in src, path
