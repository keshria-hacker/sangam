"""FIX48-E: customer E2E journeys re-run + extended.

Defect (FIX47 honest remaining, reproduced in probe K26):
after ~60 instant asks in a minute the instant-command door
429s; the composer fell through to "Connect a model first"
for a no-model user (misleading — the ask needed no model)
or to the model send otherwise (a note/reminder ask could
be re-done by the model). Fix: tryInstantCommand signals
rateLimited distinctly, the composer names the wait plainly
and keeps the draft, the backend 429 carries Retry-After,
and CORS exposes it cross-origin.

Journeys: tests/e2e/probe_fix48_e2e.py (K01-K27; K25 Design
your Sangam preset applies+persist, K26 rate-limit wording,
K27 reload restores active chat without history click;
browser session token reused for API legs).
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTANT_JS = (ROOT / "mainfiles/frontend/js/features/chat"
              / "instant_commands.js").read_text(encoding="utf-8")
CHAT_JS = (ROOT / "mainfiles/frontend/js/features/chat"
           / "chat.js").read_text(encoding="utf-8")
RATELIMIT = (ROOT / "mainfiles/backend/ratelimit.py").read_text(encoding="utf-8")
MAIN = (ROOT / "mainfiles/backend/main.py").read_text(encoding="utf-8")


def test_instant_429_signalled_distinctly():
    assert "res.status === 429" in INSTANT_JS
    assert "rateLimited: true" in INSTANT_JS
    assert "Retry-After" in INSTANT_JS
    # The 429 branch must come before the generic !ok fallthrough.
    assert (INSTANT_JS.index("res.status === 429")
            < INSTANT_JS.index("if (!res.ok) return null;"))


def test_composer_names_wait_and_keeps_draft():
    assert "done?.rateLimited" in CHAT_JS
    assert "Too many quick commands" in CHAT_JS
    assert "Your words are kept" in CHAT_JS
    # Handled before the handled-exchange branch, and returns
    # without clearing the draft or reaching the model check.
    branch = CHAT_JS[CHAT_JS.index("done?.rateLimited"):]
    branch = branch[:branch.index("if (done) {")]
    assert "return;" in branch
    assert "clearSentDraft" not in branch


def test_backend_429_carries_retry_after():
    assert 'all_headers["Retry-After"]' in RATELIMIT
    assert "X-RateLimit-Reset" in RATELIMIT


def test_cors_exposes_rate_headers():
    assert '"Retry-After"' in MAIN
    assert '"X-RateLimit-Reset"' in MAIN


def test_probe_covers_new_journeys_and_reuses_session():
    PROBE = (ROOT / "tests/e2e/probe_fix48_e2e.py").read_text(encoding="utf-8")
    for needle in ("K25 customization", "K26 instant rate limit",
                   "K27 reload restores",
                   "sangam-access-token",
                   "data-theme-preset",
                   "too many quick commands"):
        assert needle in PROBE, needle
    # Never a fresh API login after the browser signs in for
    # the real-model leg (supersedes the UI session, FIX46-A).
    real_leg = PROBE[PROBE.index("ollama_up = False"):]
    assert "/api/auth/login" not in real_leg
