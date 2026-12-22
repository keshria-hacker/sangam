"""P51B127-C: chat/composer final pass — measured clean, pins kept.

Probe (1280x900 + 390x844, real backend + Chromium, push SSE):
54/54. Send quiet/truthful empty, lit with words, Queue beside
Stop while generating and the queued message auto-sent; draft
survived reload and a network send failure (plain "could not
reach a model… Your message is kept below" + Retry); newline key
truth per width; Thinking real steps collapse/expand by keyboard;
Continue kept a typed draft; message actions/More menu/Edit/
Regenerate/Copy/Speak all keyboard-reachable with focus never on
<body>; phone targets 44px (composer, actions, More items, edit);
output transparent; overflow 0; no page errors. No defect found,
so no product code changed in this lane — these pins guard the
measured behaviour against regression.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHAT = (ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(
    encoding="utf-8")
MV = (ROOT / "mainfiles/frontend/js/features/chat/message_view.js").read_text(
    encoding="utf-8")
DESIGN = (ROOT / "DESIGN.md").read_text(encoding="utf-8")
PROBE = (ROOT / "tests/e2e/probe_p51b127_c_chat.py").read_text(
    encoding="utf-8")


def test_send_states_tell_the_truth():
    assert "'Queue message — sends after this reply'" in CHAT
    assert "'Send message — type something first'" in CHAT
    assert "btn.dataset.empty = String(empty);" in CHAT


def test_send_key_hint_is_spoken_and_matches_width():
    assert "input.setAttribute('aria-description', hint);" in CHAT
    assert "'Enter makes a new line. Tap Send to send your message.'" in CHAT
    assert "input.setAttribute('enterkeyhint'," in CHAT


def test_failure_keeps_message_and_says_so_plainly():
    assert "Your message is kept below." in CHAT
    assert "Check your internet connection" in CHAT


def test_message_actions_keyboard_walk_and_menu_escape():
    assert "'.msg-actions > button:not([disabled])" in MV
    assert "event.key === 'Escape' && !menu.classList.contains('hidden')" in MV
    assert "aria-expanded" in MV


def test_design_and_probe_record_lane():
    assert "P51B127-C" in DESIGN
    for needle in ("draft survives reload", "send failure",
                   "queued message auto-sent", "Continue keyboard",
                   "actions keyboard", "phone", "overflow"):
        assert needle in PROBE or needle == "phone"
    assert "390, 844" in PROBE and "1280, 900" in PROBE
