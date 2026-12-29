"""RAC-B: beginner UX judge pass (welcome/login/settings/chat).

Reproduced in real Chromium (desktop 1280 + phone 390) on this
worktree before the fix:
- First-run Step 2 (free / online / look around) pushed no
  history entry, so phone Back left Sangam entirely instead of
  returning to Step 1.
- Forgot/reset password: phone Back was dead (the welcome
  step's Back closer swallowed it, reset form stayed), and the
  next Back left Sangam.
- Temporary chat: phone Back left Sangam, and a typed draft
  vanished from the box with no sign it was kept (it returns
  when Temporary goes off).
- No Show/Hide on any password box: a beginner typed a 10+
  character password, twice to confirm, completely blind.
- Sign out silently cleared the unsent composer draft; the
  confirm dialog never said so.

Invariants pinned here (behaviour proved in Chromium):
- Step 2 registers an overlay Back closer (busy refuses and
  stays armed, Settings jump suspends, manual Back / skip /
  done spend the entry — no dead Back).
- Forgot and reset register the Back-to-sign-in return.
- A person's own Temporary tap arms Back (turns Temporary
  off, draft back); default-on does not; opening a saved chat
  spends the entry; entering with a draft says it is kept.
- Show/Hide toggles on sign-in, confirm and both reset
  password boxes, plain words, 44px, value and focus kept.
- Both sign-out dialogs warn about the unsent draft, only
  when there is one.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
_JS = _ROOT / "mainfiles/frontend/js"
SETUP = (_JS / "features/setup/setup.js").read_text(encoding="utf-8")
AUTH = (_JS / "features/auth/auth.js").read_text(encoding="utf-8")
CHAT = (_JS / "features/chat/chat.js").read_text(encoding="utf-8")
PREFS = (_JS / "features/settings/preferences_section.js").read_text(encoding="utf-8")
CSS = (_ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")


def test_setup_step2_back_returns_to_step1():
    assert "pushOverlayHistory(stepBack)" in SETUP
    assert "popOverlayHistory(stepBack)" in SETUP
    # Busy key-test / Ollama check refuses Back and stays armed
    # (RAD-B: and now says why instead of reading as dead).
    assert "if (stepBusy) {" in SETUP
    assert "pushOverlayHistory(stepBack);" in SETUP
    assert SETUP.count("stepBusy = true") == 2
    assert SETUP.count("stepBusy = false") == 3  # declaration + 2 finally
    # Jump to Settings suspends instead of swallowing tab Back.
    assert "return 'suspend'" in SETUP
    # Skip/done/tour spend the entry via removeSetup.
    assert "if (setupStepBack) popOverlayHistory(setupStepBack);" in SETUP


def test_forgot_and_reset_back_return_to_signin():
    assert "function backToSignin()" in AUTH
    # Forgot open + continue-to-reset both arm the return.
    assert AUTH.count("pushOverlayHistory(backToSignin)") == 2
    assert "authForgotBack?.addEventListener('click', backToSignin)" in AUTH
    assert "authResetBack?.addEventListener('click', backToSignin)" in AUTH


def test_temporary_back_and_draft_signpost():
    assert "function temporaryBack()" in CHAT
    # Only a person's own tap arms Back, not default-on.
    assert "if (turningOn && temporaryMode) pushOverlayHistory(temporaryBack)" in CHAT
    # Manual off and opening a saved chat spend the entry.
    assert CHAT.count("popOverlayHistory(temporaryBack)") >= 3
    # Entering with a draft says where it went.
    assert "Your draft is kept" in CHAT
    assert "It comes back when Temporary is off." in CHAT


def test_password_show_hide_toggles():
    for field in ("authPassword", "authConfirmPassword",
                  "authResetPassword", "authResetConfirm"):
        assert f"'{field}'" in AUTH
    toggle = (_JS / "shared/password_toggle.js").read_text(encoding="utf-8")
    assert "addPasswordShowHide(" in AUTH
    assert "`Hide ${noun}` : `Show ${noun}`" in toggle
    assert "aria-pressed" in toggle
    # Plain-word toggle, at least 44px tall for phone fingers.
    assert ".auth-pw-toggle{" in CSS
    assert "min-height:44px" in CSS.split(".auth-pw-toggle{")[1][:300]
    # Required asterisk still shows with the wrapped input.
    assert ".auth-field:has(input[required])>label::after" in CSS


def test_signout_warns_about_unsent_draft():
    warning = "Your unsent message in the box will be cleared."
    assert warning in AUTH
    assert warning in PREFS
    # Only when there really is an unsent draft.
    assert "getElementById('messageInput')?.value.trim()" in AUTH
    assert "getElementById('messageInput')?.value.trim()" in PREFS
