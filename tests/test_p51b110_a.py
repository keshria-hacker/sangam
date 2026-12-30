"""P51B110-A — other not-founds plain + p3_36 recipe seed.

At base, artifact 404s went plain in P51B109-A but every other
resource still answered a bare "<thing> not found" (310 raise
sites, 142 distinct wordings: chat/run/project/message/…), in
both ``detail`` (what the web UI shows) and ``error.message``.
One central transform in ``http_error_body`` now answers the
plain sentence for every bare site; authored sentences and
qualified variants ("Message not found in this chat") are
preserved exactly, and status/sameness are unchanged.

Also: ``scrub_replay_value`` treated the bare ``seed`` key as a
crypto seed phrase and redacted every image recipe's numeric
seed in rerun/vary answers (test_p3_36 failing at base with
``'***REDACTED***' == 42``). A numeric generation seed stays;
a seed phrase (string) and a numeric pin still scrub.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def test_bare_not_founds_go_plain_in_detail_and_envelope():
    from backend.contracts import http_error_body

    cases = {
        "Chat not found":
            "That chat could not be found. It may have been deleted.",
        "Run not found":
            "That run could not be found. It may have been deleted.",
        "Project not found.":
            "That project could not be found. It may have been deleted.",
        "Uploaded file not found":
            "That uploaded file could not be found. "
            "It may have been deleted.",
        "Chat-generated media not found":
            "That chat-generated media could not be found. "
            "It may have been deleted.",
        "CalDAV account not found":
            "That CalDAV account could not be found. "
            "It may have been deleted.",
        "One or more agents not found":
            "One or more of those agents could not be found. "
            "They may have been deleted.",
        "Image bytes not found":
            "That image could not be found. It may have been deleted.",
        "User not found":
            "That account could not be found. It may have been deleted.",
        "ffmpeg binary not found":
            "The ffmpeg tool Sangam needs for this is not "
            "installed, so this cannot be done yet.",
    }
    for bare, plain in cases.items():
        body = http_error_body(404, bare, correlation_id="c")
        assert body["detail"] == plain, bare
        assert body["error"]["message"] == plain, bare
        assert body["error"]["code"] == "not_found", bare


def test_authored_and_qualified_messages_preserved_exactly():
    from backend.contracts import http_error_body

    for detail in (
            "That media item was not found — it may have been "
            "deleted. Check your media history.",
            "That document could not be found. "
            "It may have been deleted.",
            "Message not found in this chat",
            "Approval not found or expired",
            "File not found or not owned by you",
            "Ollama model not found: llama3",
            "Name is required."):
        body = http_error_body(404, detail, correlation_id="c")
        assert body["detail"] == detail, detail
        assert body["error"]["message"] == detail, detail


def test_dict_detail_message_goes_plain_structure_kept():
    from backend.contracts import http_error_body

    body = http_error_body(
        404, {"code": "gone", "message": "Chat not found"},
        correlation_id="c")
    assert body["error"]["message"] == (
        "That chat could not be found. It may have been deleted.")
    assert body["detail"]["code"] == "gone"


def test_numeric_recipe_seed_survives_scrub_phrase_and_pin_do_not():
    from backend.run_history import scrub_replay_value

    out = scrub_replay_value({"images": [{"recipe": {
        "seed": 42, "wildcard_seed": 7,
        "prompt": "a red barn at dusk"}}]})
    recipe = out["images"][0]["recipe"]
    assert recipe["seed"] == 42
    assert recipe["wildcard_seed"] == 7
    assert recipe["prompt"] == "a red barn at dusk"
    # A seed phrase is words, not a number: still scrubbed.
    phrase = " ".join(["alpha"] * 12)
    assert scrub_replay_value({"seed": phrase})["seed"] == \
        "***REDACTED***"
    assert scrub_replay_value({"seed": "42"})["seed"] == \
        "***REDACTED***"
    # Other numeric secrets still scrub.
    assert scrub_replay_value({"pin": 1234})["pin"] == \
        "***REDACTED***"
    assert scrub_replay_value({"cvv": 123})["cvv"] == \
        "***REDACTED***"


def test_record_pin():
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
    assert nums == list(range(1, 126))  # 125 given entries (#123-#125 added 2026-12-27)
    for rel in ("README.md", "ARCHITECTURE.md",
                "docs/planning/HANDOVER.md"):
        assert "Sangam" in read(rel), rel
