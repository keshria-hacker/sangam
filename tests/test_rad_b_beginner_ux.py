"""RAD-B: beginner UX deep journeys (first-run/login/chat/settings).

Reproduced in real Chromium (390px + desktop 1280) before the fix:
- Opening a saved chat (or tapping New chat) pushed no history,
  so phone Back left Sangam entirely instead of returning to the
  previous chat / new-chat home; the typed draft survived only
  by reopening the chat from the list.
- First-run key test: phone Back during the check was silently
  refused for the whole check (~45s unreachable provider), and
  tapping "I'll configure later" mid-test still saved the key
  when the test finished, overriding the newer tap.
- The setup name was saved only on leaving the field; a reload
  while still in it threw the typed name away.
- Settings change-password / delete-account password boxes had
  no Show/Hide (sign-in got it in RAC-B) and the new-password
  note never stated the rules, so the first lesson was an error.

Invariants pinned here (behaviour proved in Chromium):
- openChat/New chat arm one Back to the previous place; Back
  reopens it without arming again, a refused move stays armed,
  and signed-out Back never reopens a chat.
- Busy setup Back says why; skipping mid-test says nothing will
  be saved and the save is skipped when the panel is gone.
- The setup name saves as it is typed.
- Every Settings password box gets Show/Hide; rules up front.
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
SIDEBAR = (_JS / "features/sidebar/sidebar.js").read_text(encoding="utf-8")
SETUP = (_JS / "features/setup/setup.js").read_text(encoding="utf-8")
PREFS = (_JS / "features/settings/preferences_section.js").read_text(encoding="utf-8")


def test_chat_open_and_new_chat_arm_back_to_previous_place():
    # RAD judge: chat moves are history places naming the chat,
    # not overlay closers (a tab switch replaced the overlay
    # entry and Back skipped the current chat).
    assert "function pushChatPlace(chatId" in SIDEBAR
    assert "sangamChat" in SIDEBAR
    # Back reopens the previous chat, or the new-chat home.
    assert "await openChat(chatId, true)" in SIDEBAR
    assert "await callChatModule('startNewChat')" in SIDEBAR
    # A refused move (reply streaming) re-pushes the current
    # place so the next Back retries, not dead.
    assert "if (ok === false)" in SIDEBAR
    # Signed out, Back never reopens a chat behind the sign-in.
    assert "if (!getSettingsAccount()) return;" in SIDEBAR
    # Only a person's own move records a place: not Back itself,
    # not a refused/superseded open, not reopening the same chat.
    assert "if (!fromBack && opened !== false && prevId !== chatId" in SIDEBAR
    # New chat from a saved chat records the new-chat place.
    # RAE-B: prevId also re-names the entry being left.
    assert "if (prevId) pushChatPlace(null, !wasMain, prevId);" in SIDEBAR


def test_setup_busy_back_says_why_and_skip_never_saves():
    assert "'Still checking'" in SETUP
    assert "then Back works" in SETUP
    # Skipping mid-test says plainly that nothing will be saved.
    assert "nothing from it will be saved" in SETUP
    # And the key save really is skipped once the panel is gone.
    assert "if (setupSkipped || !panel.isConnected) return;" in SETUP


def test_setup_name_saves_as_typed():
    assert ("nameInput.addEventListener('input', () => {\n"
            "    setSetting('displayName', nameInput.value.trim().slice(0, 80));"
            in SETUP)


def test_settings_password_show_hide_and_rules_up_front():
    # All four boxes (current/new/again/delete) get the toggle,
    # reusing the sign-in classes so first load does not grow.
    assert "container.querySelectorAll('input[type=\"password\"]')" in PREFS
    assert "addPasswordShowHide(input)" in PREFS
    helper = (_JS / "shared/password_toggle.js").read_text(encoding="utf-8")
    assert "'auth-pw-wrap'" in helper and "'auth-pw-toggle'" in helper
    assert "Show ${noun}" in helper and "Hide" in helper
    assert "aria-pressed" in helper
    # Rules stated before typing, not only in the error after.
    assert "10+ characters, with uppercase, lowercase, and a digit." in PREFS
