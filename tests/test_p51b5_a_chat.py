"""P51B5-A chat depth: Thinking elapsed format, Continue
contraction/emphasis restarts, Hindi question chips, browser
dictation timer/cap + mic state, contentEditable dictation
spacing, voice-disabled mic lane. Transparent output and the
mic beside Send stay as verified in earlier batches.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

CHAT = (ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(encoding="utf-8") + (ROOT / "mainfiles/frontend/js/features/chat/continuation_join.js").read_text(encoding="utf-8")  # Suite Y1: join logic moved here
VIEW = (ROOT / "mainfiles/frontend/js/features/chat/message_view.js").read_text(encoding="utf-8")
CTRL = (ROOT / "mainfiles/frontend/js/features/voice/controller.js").read_text(encoding="utf-8")
VOICE = (ROOT / "mainfiles/frontend/js/features/voice/voice.js").read_text(encoding="utf-8")
INDEX = (ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")


def test_thinking_elapsed_never_reads_1m_60s():
    # Stopped/Temporary lanes pass one decimal: 119.6s settled as
    # "1m 60s" (floor minutes + rounded remainder).
    assert "Math.round(secs)" in VIEW
    assert "whole % 60" in VIEW
    assert "Math.round(secs % 60)" not in VIEW
    # Live counter uses the same minutes form, not "· 125s".
    assert "Math.floor(elapsed / 60)" in CHAT
    assert "Math.floor(secs / 60)" in VIEW


def test_continue_contraction_and_emphasis_restarts():
    from backend.continuation import join_continuation

    assert join_continuation("I don", "don't know.") == "I don't know."
    assert join_continuation("we", "we're ready") == "we're ready"
    assert join_continuation(
        "The answer is **bo", "bold** text") == "The answer is **bold** text"
    assert join_continuation(
        "The answer is __bo", "bold__ text") == "The answer is __bold__ text"
    # A complete short word is never eaten without proof of a cut.
    assert join_continuation("Hello wor", "world again") == "Hello world again"
    # JS mirror carries the same rules (display == saved).
    # P51B87-B: comment markers were trimmed for first-load;
    # pin the contraction/emphasis stem rule itself (JS parity
    # executed in test_p51b87_b_chat.py).
    assert "['’][A-Za-z]" in CHAT and "\\*\\*|__" in CHAT
    assert "identifierTail" in CHAT


def test_hindi_question_chip_is_plain():
    from backend.chat_depth import clean_followups, parse_followups, plain_followup_chip

    # No Latin words + no request verb: dropped while the English
    # twin passed on its "?".
    assert plain_followup_chip("गुरुत्वाकर्षण क्या है?")
    assert plain_followup_chip("यह कैसे काम करता है?")
    assert not plain_followup_chip("पुणे")
    chips = parse_followups("गुरुत्वाकर्षण क्या है?\nएक आसान उदाहरण दो")
    assert chips[0] == "गुरुत्वाकर्षण क्या है?"
    assert clean_followups(
        ["गुरुत्वाकर्षण क्या है?"], "गुरुत्वाकर्षण समझाओ",
        "गुरुत्वाकर्षण एक बल है। " * 10) == ["गुरुत्वाकर्षण क्या है?"]


def test_browser_dictation_timer_ticks_and_cap_enforced():
    # The browser lane showed the timer frozen at "0s" and never
    # enforced the 5-minute cap while recognition stayed open.
    browser = CTRL.split("function startBrowserDictation()")[1]
    browser = browser.split("export async function toggleRecording")[0]
    assert "recordTimer = setInterval" in browser
    assert "secs >= MAX_RECORD_SECONDS" in browser
    assert browser.count("clearInterval(recordTimer)") >= 2


def test_mic_announces_recording_state():
    assert "aria-pressed" in CTRL
    assert "Stop dictation and keep the words" in CTRL
    # Mic still always visible beside Send in the composer.
    assert 'id="micBtn"' in INDEX
    assert 'class="icon-btn hidden" id="micBtn"' not in INDEX


def test_contenteditable_dictation_spaces_and_hugs():
    lane = CTRL.split("if (el.isContentEditable)")[1].split("if ('value' in el)")[0]
    assert "lead" in lane
    # P51B8-A: closing-brace/quote marks added — superset pin.
    assert "[.,!?;:।%)\\]}”’]" in lane


def test_voice_disabled_mic_uses_browser_lane_with_cancel():
    # Voice feature off: the mic recorded, posted to the disabled
    # lane and failed; cancel/global stops were never wired.
    disabled = VOICE.split("if (!voiceEnabled)")[1].split("try {")[0]
    assert "window.__sangamServerStt = false" in disabled
    assert "wireDictCancel()" in disabled
    assert "wireGlobalStops()" in disabled
    assert "function wireDictCancel()" in VOICE
