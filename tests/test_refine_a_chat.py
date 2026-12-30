"""Refine lane A: composer mic in every chat tab, Continue
reliability, kept suggestion chips, Thinking chevron.

Reproduced before fixing (2026-12-26):
- the workspace (second/split chat tab) composer had no mic at
  all, breaking "mic visible beside Send", and dictation/send
  guard only knew the main composer;
- Continue glued common preambles ("Sure! Here is…") inside the
  code, duplicated a CRLF or whitespace-drifted restarted file,
  and kept a bare reopened fence as a third fence;
- kept follow-up chips stayed visible but permanently disabled
  after insert/queue;
- the Thinking collapse chevron pulsed with the phase icon.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

from backend.continuation import join_continuation  # noqa: E402

HTML = (FE / "index.html").read_text(encoding="utf-8")
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
APP = (FE / "js/app.js").read_text(encoding="utf-8")
CSS = (FE / "css/style.css").read_text(encoding="utf-8")
CONTROLLER = (FE / "js/features/voice/controller.js").read_text(
    encoding="utf-8")


def test_workspace_composer_has_mic_beside_send():
    template = HTML[HTML.index("chatWorkspaceTemplate"):]
    mic = template.index('data-chat-field="micBtn"')
    send = template.index('data-chat-field="sendBtn"')
    assert mic < send  # mic immediately before Send, like main
    assert 'aria-label="Dictate message"' in template
    # Mounted workspace wires its mic into its own box (lazy chunk).
    assert "wirePushToTalk(\n    root.querySelector(" \
        "'[data-chat-field=\"micBtn\"]')" in CHAT
    assert "root.querySelector('[data-chat-field=\"messageInput\"]')" in CHAT
    # Controller retargets only on a fresh start, updates every
    # mic's recording state, and names the dictation target.
    assert "export function wirePushToTalk(micBtn, target = null)" \
        in CONTROLLER
    assert "dictTarget = target;" in CONTROLLER
    assert "'#micBtn, [data-chat-field=\"micBtn\"]'" in CONTROLLER
    assert "window.__sangamDictTarget = dictTarget;" in CONTROLLER
    # Send guard follows the target; voice shortcut picks the
    # visible composer's mic.
    assert "window.__sangamDictTarget === elements.messageInput" in CHAT
    assert "el.checkVisibility" in APP


CASES = [
    # Greeting/apology preambles are not code.
    ("```html\n<body>\n<h1>Hi",
     "Sure! Here is the completed code:\n```html\n</h1>\n</body>\n```",
     "```html\n<body>\n<h1>Hi</h1>\n</body>\n```"),
    ("```python\nx=1\nprint(",
     "Of course — continuing from where it stopped:\n"
     "```python\nx)\n```",
     "```python\nx=1\nprint(x)\n```"),
    ("```python\nx=1\nprint(",
     "Sorry about that, here is the rest:\n```python\nx)\n```",
     "```python\nx=1\nprint(x)\n```"),
    # Colon-less / Hindi preamble before a reopened fence.
    ("```python\nx=1\nprint(",
     "Here is the rest of the code\n```python\nx)\n```",
     "```python\nx=1\nprint(x)\n```"),
    ("```python\nx=1\nprint(",
     "यह रहा बाकी कोड:\n```python\nx)\n```",
     "```python\nx=1\nprint(x)\n```"),
    # CRLF restart/remainder joins as LF, file not duplicated.
    ("```html\n<body>\n<h1>Hi",
     "```html\r\n<body>\r\n<h1>Hi</h1>\r\n</body>\r\n```",
     "```html\n<body>\n<h1>Hi</h1>\n</body>\n```"),
    ("```python\nx=1\nprint(", "x)\r\n```",
     "```python\nx=1\nprint(x)\n```"),
    # Whitespace-drifted restart drops to the remainder.
    ("```python\nx = 1  \nprint(",
     "```python\nx = 1\nprint(x)\n```",
     "```python\nx = 1  \nprint(x)\n```"),
    ("```python\ndef f():\n    return 1\nprint(",
     "```python\ndef f():\n  return 1\nprint(f())\n```",
     "```python\ndef f():\n    return 1\nprint(f())\n```"),
    # Drifted restart still streaming holds the prefix.
    ("```python\nx = 1  \nprint(x)",
     "```python\nx = 1\npri",
     "```python\nx = 1  \nprint(x)"),
    # Bare reopened fence is a reopen, not a third fence.
    ("```python\nx=1\nprint(", "```\nx)\n```",
     "```python\nx=1\nprint(x)\n```"),
    # Guards: close-then-prose and a comment before the real
    # closing fence are genuine text, never eaten.
    ("```python\nx=1\nprint(", "x)\n```\nThis prints x.",
     "```python\nx=1\nprint(x)\n```\nThis prints x."),
    ("```python\nx=1\n", "# done:\n```",
     "```python\nx=1\n# done:\n```"),
    # A changed line is not a restart: nothing is dropped.
    ("```python\nx=1\nprint(",
     "```python\nx=2\nprint(x)\n```",
     "```python\nx=1\nprint(x=2\nprint(x)\n```"),
]


@pytest.mark.parametrize("prefix,cont,expected", CASES)
def test_continue_join_refine_a(prefix, cont, expected):
    assert join_continuation(prefix, cont) == expected


def test_continue_join_js_mirror_matches_backend():
    node = shutil.which("node")
    if not node:
        pytest.skip("node not available")
    module = (FE / "js/features/chat/continuation_join.js").as_uri()
    cases = [[a, b] for a, b, _ in CASES]
    script = (f"const m = await import({json.dumps(module)});"
              f"const cases = {json.dumps(cases)};"
              "console.log(JSON.stringify("
              "cases.map(c => m.joinContinuation(c[0], c[1]))))")
    out = subprocess.run([node, "--input-type=module", "-e", script],
                         capture_output=True, text=True, timeout=30,
                         check=False)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == [expected for _, _, expected in CASES]


def test_kept_followup_chips_stay_usable():
    chip = CHAT[CHAT.index("chip.addEventListener"):]
    chip = chip[:chip.index("return chip;")]
    # Insert and queue-success revive kept chips; send still
    # disables/hides exactly as before.
    assert "const reviveChips" in chip
    assert chip.count("reviveChips()") == 2
    assert "if (!keepChips) box.hidden = true;" in chip


def test_thinking_chevron_never_pulses():
    assert ".msg-phase-status.connecting i:not(.thinking-chevron)" in CSS
    assert ".msg-phase-status.thinking i:not(.thinking-chevron)" in CSS
