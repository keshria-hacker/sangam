"""Round L lane A: chat journeys (Continue join + suggestion chips).

Reproduced in real Chromium (desktop + 390px, mock provider)
before fixing:

- A complete ````markdown example wrapping a ``` block got no
  suggestion chips: the chips route counted fence lines (odd =
  "incomplete") while the screen and the chip heuristic are
  fence-aware. The route now uses the same fence-aware check,
  so a still-open ```` block with a ``` line inside is also
  caught (it counted even and passed before).
- Continue duplicated a short repeated last code line when the
  cut had no trailing newline ("x += 1" ran twice, a repeated
  "}" glued as "}}") — the FIX44-B short-line repeat only
  covered a prefix ending in a newline.
- Continue inside a ````/~~~ block ate the inner example's
  closing fence (a shorter/other-character fence was treated
  as a reopened block) and glued a starting fence line onto
  the cut code line ("x = 1```"), so the joined reply stayed
  broken. Only a fence that could reopen the open block is
  stripped now, and a starting fence is its own line.

Backend and the lazy JS mirror must join identically
(display == saved), so every case asserts both sides.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
sys.path.insert(0, str(ROOT / "tests"))
FE = ROOT / "mainfiles" / "frontend"

# (prefix, continuation, expected join) — asserted on both sides.
CASES = [
    # Short repeated last line, no trailing newline on the cut.
    ("```python\nx = 1\nx += 1", "x += 1\ny = 2\n```",
     "```python\nx = 1\nx += 1\ny = 2\n```"),
    ("```js\nif (x) {\n  go();\n}", "}\nelse { stop(); }\n```",
     "```js\nif (x) {\n  go();\n}\nelse { stop(); }\n```"),
    # Inner fence inside a longer/other fence is content.
    ("````markdown\n```python\nx = 1", "```\n````\nDone.",
     "````markdown\n```python\nx = 1\n```\n````\nDone."),
    ("~~~markdown\n```python\nx = 1", "```\n~~~\nDone.",
     "~~~markdown\n```python\nx = 1\n```\n~~~\nDone."),
    ("````markdown\nExample:", "```python\nx = 1\n```\n````",
     "````markdown\nExample:\n```python\nx = 1\n```\n````"),
    # Controls: a real reopen/restart still merges to one block,
    # a bare close before prose keeps its fence, Hindi repeats.
    ("```python\nx = 1\ny = 2",
     "```python\nx = 1\ny = 2\nz = 3\n```",
     "```python\nx = 1\ny = 2\nz = 3\n```"),
    ("```python\nx = 1", "```\nDone explaining.",
     "```python\nx = 1\n```\nDone explaining."),
    ("पहली पंक्ति\nदूसरी पंक्ति", "दूसरी पंक्ति\nतीसरी पंक्ति",
     "पहली पंक्ति\nदूसरी पंक्ति\nतीसरी पंक्ति"),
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
                         capture_output=True, text=True, timeout=30,
                         check=False)
    assert out.returncode == 0, out.stderr
    js = json.loads(out.stdout)
    for (prefix, continuation, expected), got in zip(
            CASES, js, strict=True):
        assert got == expected, (prefix, continuation, got)
        assert got == join_continuation(prefix, continuation)


def test_chips_for_complete_four_fence_example(tmp_path, monkeypatch):
    from test_p7_13_chat_depth import _api_client, _auth, _seed_chat

    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "roundla_chips")
    chat_id, _uid, _ids = _seed_chat("roundla_chips", model="",
                                     messages=[
        ("user", "Explain how to show code in markdown"),
        ("assistant",
         "Here is how to show code in markdown, with an example "
         "you can copy into your notes for later use:\n\n"
         "````markdown\n```python\nprint('hi')\n````\n\n"
         "That outer fence lets the inner example stay visible "
         "as text instead of running as code in the page.")])
    r = client.post(f"/api/chats/{chat_id}/follow-up-suggestions",
                    headers=h, json={})
    assert r.status_code == 200, r.text
    assert r.json()["source"] != "incomplete"
    assert r.json()["suggestions"]


def test_no_chips_for_still_open_four_fence_block(tmp_path, monkeypatch):
    from test_p7_13_chat_depth import _api_client, _auth, _seed_chat

    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client, "roundla_open")
    chat_id, _uid, _ids = _seed_chat("roundla_open", model="",
                                     messages=[
        ("user", "write the markdown example"),
        ("assistant",
         "Here is the example:\n\n````markdown\n```python\n"
         "print('hi')\n```\nand it continues")])
    r = client.post(f"/api/chats/{chat_id}/follow-up-suggestions",
                    headers=h, json={})
    assert r.status_code == 200, r.text
    assert r.json()["suggestions"] == []
    assert r.json()["source"] == "incomplete"
