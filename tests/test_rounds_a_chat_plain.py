"""Round S lane A — chat plain words + user bubble line breaks.

Reproduced in real Chromium (desktop 1280 + phone 390, mock model):
- Sending with Auto showed, under the reply and in Thinking:
  "Routed to mock::smoke-test — Auto picked Mock (smoke test) (mock)
  — best balance of cost, speed and quota headroom: matches 1/1
  needed capabilities (tools); runs locally, so it costs nothing.."
  Raw model id, duplicated pick, jargon and a double full stop.
- A multi-line user message (Shift+Enter) rendered as one line:
  the bubble collapsed the line breaks the person typed.

These tests pin plain customer words for every routing reason the
chat can show, and the bubble keeping typed line breaks.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.auto_routing import rank_auto_candidates  # noqa: E402
from backend.quota_routing import apply_routing_rules  # noqa: E402

JARGON = (
    "::", "quota headroom", "needed capabilities", "eligible",
    "cooled down", "quota window", "remaining fraction",
    "recorded avg", "per run", "run(s)", "fallback step",
    "Routing rule matched", "capability_matches",
)


def _cand(model_id, provider, *, cost=None, caps=None, name=None):
    return {
        "id": model_id, "name": name or model_id.split("::")[-1],
        "provider_id": provider, "litellm_id": model_id.split("::")[-1],
        "context_window": None,
        "input_price_per_token_usd": (cost / 1500.0) if cost is not None else None,
        "output_price_per_token_usd": (cost / 1500.0) if cost is not None else None,
        "capabilities": caps or {},
    }


LOCAL = _cand("mock::smoke-test", "mock", caps={"tools": True},
              name="Mock (smoke test)")
CHEAP = _cand("groq::small", "groq", cost=0.0015,
              caps={"tools": True, "reasoning": False}, name="Small")
PRICEY = _cand("openai::big", "openai", cost=0.03,
               caps={"tools": True, "reasoning": True}, name="Big")
STATS = {"groq::small": {"avg_duration_ms": 900.0, "runs": 5},
         "openai::big": {"avg_duration_ms": 4000.0, "runs": 5}}


def _assert_plain(text: str) -> None:
    for word in JARGON:
        assert word not in text, (word, text)
    assert ".." not in text, text


def test_auto_reason_plain_words_local_model():
    ranked = rank_auto_candidates([LOCAL], "auto", extra_needs=["tools"])
    reason = ranked["reason"]
    _assert_plain(reason)
    assert reason.startswith("Auto picked Mock (smoke test)")
    assert "runs on this computer, so it costs nothing" in reason
    assert "using tools" in reason
    assert reason.endswith(".") and not reason.endswith("..")


def test_auto_reason_plain_words_cost_speed_allowance():
    quota = {"openai": {"known": True, "stale": False,
                        "remaining_fraction": 0.9, "reset_at": None}}
    ranked = rank_auto_candidates([CHEAP, PRICEY], "auto/coding",
                                  stats=STATS, quota=quota)
    reason = ranked["reason"]
    _assert_plain(reason)
    assert "allowance" in reason
    assert "90%" in reason


def test_auto_fast_reason_plain_words():
    ranked = rank_auto_candidates([CHEAP, PRICEY], "auto/fast", stats=STATS)
    reason = ranked["reason"]
    _assert_plain(reason)
    assert "0.9s" in reason
    assert "5 replies" in reason


def test_auto_refused_and_excluded_reasons_plain():
    ranked = rank_auto_candidates([CHEAP], "auto/thrifty")
    assert ranked["refused"] is True
    _assert_plain(ranked["reason"])
    assert "free" in ranked["reason"]

    ranked = rank_auto_candidates(
        [CHEAP, PRICEY], "auto", stats=STATS,
        cooled_down_providers={"groq"},
        quota={"openai": {"known": True, "stale": False,
                          "remaining_fraction": 0.0, "reset_at": None}})
    assert ranked["refused"] is True
    _assert_plain(ranked["reason"])
    for excluded in ranked["excluded"]:
        _assert_plain(excluded["excluded_reason"])


def test_routing_rule_reason_plain_words():
    result = apply_routing_rules(
        "write code for me",
        [{"keywords": "code", "model_id": "groq::small", "enabled": True}],
        available_model_ids={"groq::small"})
    assert result is not None
    _assert_plain(result["reason"])
    assert "code" in result["reason"]


def test_chat_routing_note_has_no_raw_id_or_double_period():
    chat = (_ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(
        encoding="utf-8")
    # The note shows the plain reason only — never "Routed to <raw id>".
    assert "Routed to ${to}" not in chat
    # Thinking does not repeat the whole reason after a raw slug.
    assert "Auto chose ${String(parsed.model)" not in chat


def test_user_bubble_keeps_typed_line_breaks():
    css = (_ROOT / "mainfiles/frontend/css/style.css").read_text(
        encoding="utf-8")
    blocks = re.findall(r"\.msg\.user \.msg-content\{([^}]*)\}", css)
    assert blocks, "user bubble rule missing"
    assert any("white-space:pre-wrap" in block.replace(" ", "")
               for block in blocks), blocks
