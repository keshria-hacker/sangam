"""FIX41-F pins: feature-working audit (owner 2026-12-19 18:36).

Defects: tiny local model silently capped at 512 tokens (snake
game cut mid-code); suggestion chips copied the assistant's own
questions / jargon generics / unfiltered small-model text;
Analyze was one vague sentence (looked like Chat); code asks got
no complete-runnable guidance; Run rejected python3 and explained
input()/pygame in jargon. Matrix: docs/planning/fix41/FIX41-F.md.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def test_chips_never_copy_assistant_questions():
    from backend.chat_depth import heuristic_followups

    assert heuristic_followups(
        "hi", "Hello! How can I help you today?") == []
    chips = heuristic_followups(
        "analyze shop profit",
        "## Profit\nProfit is 1800 rupees from 120 items sold at "
        "50 rupees each. Want the breakdown? Here is more detail "
        "about the shop and its costs for the month.")
    assert chips and all("?" not in c or c.startswith("What should")
                         for c in chips)
    assert not any("Want" in c or "trade-off" in c for c in chips)
    assert len(chips) <= 3


def test_chips_code_and_short_replies():
    from backend.chat_depth import heuristic_followups

    assert heuristic_followups(
        "write snake game code",
        "Here:\n```python\nimport pygame\n```\nDo you want score?"
    ) == ["Explain this code simply", "How do I run this code?",
          "Give a small example to test it"]
    assert heuristic_followups("ok", "Done.") == []


def test_model_chips_filtered_for_relevance_and_plain_words():
    from backend.chat_depth import clean_followups, parse_followups

    parsed = parse_followups(
        '["Do you want more details?", '
        '"As an AI language model I suggest history", '
        '"Explain photosynthesis simply"]')
    assert parsed == ["Explain photosynthesis simply"]
    kept = clean_followups(
        ["Explain photosynthesis simply",
         "Tell me about cricket scores",
         "what is photosynthesis"],
        "what is photosynthesis",
        "Plants make food using sunlight and give oxygen.")
    assert kept == ["Explain photosynthesis simply"]


def test_tiny_ollama_reply_cap_allows_complete_code():
    src = (ROOT / "mainfiles/backend/providers/ollama.py").read_text(
        encoding="utf-8")
    # Seam union with FIX41-B: code-aware budget constant = 2048.
    assert 'TINY_CODE_REPLY_TOKENS = 2048' in src
    assert 'options["num_predict"] = 512' not in src


def test_analyze_and_code_guidance_wired():
    src = (ROOT / "mainfiles/backend/api_routes"
           / "chat_stream_routes.py").read_text(encoding="utf-8")
    for marker in ("What we know", "Missing or unsure",
                   "ONE complete, runnable program",
                   "never stop in the middle of the code"):
        assert marker in src


def test_truncated_reply_gets_no_duplicate_chip():
    src = (ROOT / "mainfiles/backend/api_routes"
           / "chat_depth_routes.py").read_text(encoding="utf-8")
    # Seam union with FIX41-A: notice carries Continue button; no duplicate chip.
    assert '"suggestions": [], "source": "truncated"' in src
    assert "clean_followups(" in src


def test_code_run_python3_and_plain_errors():
    src = (ROOT / "mainfiles/backend/api_routes"
           / "chat_perfection_routes.py").read_text(encoding="utf-8")
    # P51B6-B widened the label grammar to a regex ("Python 3",
    # "python3.11", "py3.12"); behaviour pinned in test_p51b6_b_features.
    assert r"python\s*3" in src and "py3?" in src
    import asyncio

    from backend.programmatic_tools import (
        ProgrammaticError, run_programmatic, validate_code)

    out = asyncio.run(run_programmatic(
        "print(2+3)", [], owner_id="1", timeout=5))
    assert out["ok"] and out["output"] == "5\n"
    for code, plain in (("n = input('name?')", "typed input"),
                        ("import pygame", "'pygame' library")):
        try:
            validate_code(code)
        except ProgrammaticError as exc:
            assert plain in str(exc)
        else:  # pragma: no cover
            raise AssertionError(code)
