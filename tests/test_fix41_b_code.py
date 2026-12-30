"""FIX41-B: small-model code path (owner laptop 2026-12-19 18:34/18:36).

gemma3:1b snake-game reply died at the 512-token tiny-model cap,
Continue joined with a blank line inside the code fence, and Run
answered a bare "syntax error: unexpected indent (line 33)".
Length-limit replies generally must auto-continue where safe
(local model, Auto limit) and otherwise offer a plain Continue.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

CHAT = (_ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(encoding="utf-8")
VIEW = (_ROOT / "mainfiles/frontend/js/features/chat/message_view.js").read_text(encoding="utf-8")
STREAM = (_ROOT / "mainfiles/backend/api_routes/chat_stream_routes.py").read_text(encoding="utf-8")


def _msgs(user, assistant=None):
    out = [{"role": "user", "content": user}]
    if assistant is not None:
        out += [{"role": "assistant", "content": assistant},
                {"role": "user", "content": "Continue the previous response"}]
    return out


def test_tiny_code_request_gets_room_for_single_file():
    from backend.providers.ollama import ollama_tiny_reply_budget
    snake = _msgs("give me python normal snake game in single file")
    assert ollama_tiny_reply_budget("gemma3:1b", snake) == 2048
    assert ollama_tiny_reply_budget("qwen2.5:0.5b", _msgs("write a function to sort a list")) == 2048
    assert ollama_tiny_reply_budget("gemma3:1b", _msgs("make a calculator app")) == 2048


def test_tiny_plain_chat_keeps_fast_cap_and_big_models_uncapped():
    from backend.providers.ollama import ollama_tiny_reply_budget
    assert ollama_tiny_reply_budget("gemma3:1b", _msgs("hi")) == 512
    assert ollama_tiny_reply_budget("gemma3:1b", _msgs("who won the game yesterday")) == 512
    assert ollama_tiny_reply_budget("llama3.1:8b", _msgs("give me python snake game")) is None
    assert ollama_tiny_reply_budget("custom:latest", _msgs("hi")) is None


def test_continuing_unclosed_code_fence_gets_code_budget():
    from backend.providers.ollama import ollama_tiny_reply_budget
    msgs = _msgs("snake game please", "```python\nimport random\nsnake = [(5, 5)]\nfor row in range(")
    assert ollama_tiny_reply_budget("gemma3:1b", msgs) == 2048


def test_join_continuation_inside_code_fence_no_blank_line_no_reopen():
    from backend.continuation import join_continuation
    prefix = "Here:\n```python\nfor row in range("
    joined = join_continuation(prefix, "10):\n    print(row)\n```\nDone.")
    assert joined == prefix + "10):\n    print(row)\n```\nDone."
    # Model reopened the fence anyway: the duplicate opener is dropped.
    joined2 = join_continuation(prefix, "```python\n10):\n    print(row)\n```")
    assert joined2.count("```python") == 1
    assert "range(\n\n" not in joined2 and "range(10)" in joined2


def test_join_continuation_drops_repeated_tail_lines():
    from backend.continuation import join_continuation
    prefix = "```python\nsnake = [(5, 5)]\nfood = (2, 3)\nwhile True:\n    move()"
    cont = "food = (2, 3)\nwhile True:\n    move()\n    draw()\n```"
    joined = join_continuation(prefix, cont)
    assert joined.count("food = (2, 3)") == 1
    assert joined.endswith("draw()\n```")


def test_join_continuation_prose_keeps_paragraph_break():
    from backend.continuation import join_continuation
    assert join_continuation("First part.", "Second part.") == "First part.\n\nSecond part."


def test_continuation_instruction_is_code_aware():
    from backend.continuation import continuation_instruction
    code = continuation_instruction("```python\nx = (")
    assert "code block" in code and "Do not" in code and "fence" in code
    assert "repeat" in continuation_instruction("Some prose").lower()
    assert "continuation_instruction(payload.resume_prefix)" in STREAM
    assert "join_continuation(payload.resume_prefix, collected)" in STREAM


def test_plain_code_run_problem_syntax_and_unsupported():
    from backend.programmatic_tools import plain_code_run_problem
    bad = plain_code_run_problem("x = 1\n    y = 2\n")
    assert bad and "line 2" in bad and "cannot run" in bad
    assert "ask" in bad.lower()  # a next step, not a bare error
    game = plain_code_run_problem("import pygame\npygame.init()\n")
    assert game and "pygame" in game and "sandbox" in game
    # FIX42-B: classes run in the sandbox now (typical snake game).
    assert plain_code_run_problem("class Snake:\n    pass\n") is None
    inp = plain_code_run_problem("name = input('who?')\n")
    assert inp and "input" in inp
    assert plain_code_run_problem("import random\nprint(random.randint(1, 6))\n") is None
    assert plain_code_run_problem("def add(a, b):\n    return a + b\nprint(add(2, 3))\n") is None


def test_auto_continue_only_where_safe():
    # Local model + Auto reply limit + truncated + capped attempts;
    # an explicit user limit or a paid model keeps manual Continue.
    assert "autoContinueCount" in CHAT
    assert "generation?.truncated === true" in CHAT
    assert "generation.max_tokens == null" in CHAT
    assert "model?.provider === 'ollama'" in CHAT
    assert "autoContinueCount < 2" in CHAT
    assert "continueResponse(autoContinueMsg" in CHAT


def test_truncated_and_unclosed_code_labels_are_plain():
    assert "Stopped at the length limit" in VIEW
    assert "Continue reply carries on from here" in VIEW
    assert "msg-code-incomplete" in VIEW
    assert "may not run" in VIEW
