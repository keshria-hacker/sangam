"""P51B8-A chat depth: Thinking label premium form (0.0s/10.0s/
65m/NaN), dictation URL/drive-path + maths/currency/curly/Hinglish
spoken marks, browser-lane dictation cleanup parity, mic insert
currency/markdown hugging, transform chips in three languages,
Hindi generic headings + heading markdown, Continue abbreviation
dots. Transparent output and mic beside Send verified in place.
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
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
HTML = (ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")


def test_thinking_label_one_premium_form():
    # "Thought for 0.0s" / "10.0s" / "65m 0s" / "NaNs" reached the
    # headline depending on lane; one form, plain label if unusable.
    assert "P51B8-A" in VIEW
    assert "secs < 10 ? `${secs.toFixed(1)}s`" in VIEW
    assert "whole < 3600" in VIEW
    assert "phase === 'done' && usable" in VIEW
    assert "Thought for ${took}" in VIEW
    # Hour form in step times, reasoning elapsed and live counter.
    assert VIEW.count("3600") >= 4
    assert "elapsed >= 3600" in CHAT
    # Mic beside Send + transparent output (owner law) untouched.
    assert HTML.index('id="micBtn"') < HTML.index('id="sendBtn"')
    assert ".msg.assistant,.msg.assistant .msg-body," \
        ".assistant-response{\n  background:transparent" in CSS


def test_dictation_url_drive_maths_currency():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    assert text("http colon slash slash example dot com kholo") == \
        "http://example.com kholo"  # P51B11-A: scheme lowercase
    assert text("c colon back slash users back slash abhishek") == \
        "C:\\users\\abhishek"
    assert text("2 plus 2 equal to 4") == "2+2 = 4"
    assert text("10 minus 3 times 2 divided by 7") == "10-3×2÷7"
    assert text("50 percent discount dollar sign 100") == \
        "50% discount $100"
    assert text("rupee sign 500 mein milega") == "₹500 mein milega"
    assert text("x greater than y and a less than b equals c") == \
        "X > y and a < b = c"
    assert text("open curly bracket x colon 1 close curly bracket") == \
        "{x: 1}"
    # Hinglish spoken marks + danda sentence capital.
    assert text("theek hai purn viram phir batao prashn chinh") == \
        "Theek hai। Phir batao?"
    assert text("mera code chal nahi raha alp viram madad karo") == \
        "Mera code chal nahi raha, madad karo"
    assert text("ठीक है। phir batao") == "ठीक है। Phir batao"
    # Content phrases stay words.
    assert text("plus points batao percentile kya hai") == \
        "Plus points batao percentile kya hai"


def test_browser_dictation_lane_cleans_like_server():
    # The browser lane delivered raw fillers/"full stop" into the
    # editable prompt; only its two deliveries clean, server text
    # (already cleaned, your-words applied) is never re-cleaned.
    assert "function cleanBrowserDictation" in CTRL
    assert CTRL.count("const heard = cleanBrowserDictation(finalText); noteBrowserWordsAsHeard(heard); deliverTranscript(heard);") == 2
    assert "deliverTranscript(text);" in CTRL  # server lane as-is
    # Mic insert: currency/markdown/closing marks hug, both lanes.
    assert CTRL.count("$₹£€*`~^=+<>|") >= 2


def test_transform_chips_and_hindi_generic_headings():
    from backend.chat_depth import clean_followups, heuristic_followups, parse_followups

    for chip in ("Translate this to Hindi", "Make flashcards",
                 "Shorten this", "Rewrite politely",
                 "Correct my English", "Give me a checklist",
                 "Flashcards banao", "Grammar check karo",
                 "एक लाइन में सारांश दो", "और उदाहरण दो",
                 "इसे छोटा करो"):
        assert clean_followups(
            [chip], "gravity samjhao",
            "Gravity is a force. " * 20) == [chip], chip
        assert parse_followups(chip) == [chip], chip
    # Hindi "Conclusion" earned a chip; inline markdown leaked in.
    assert heuristic_followups(
        "gravity samjhao",
        "# निष्कर्ष\n" + "गुरुत्वाकर्षण बल है। " * 30) == \
        ["Example do", "Simple me samjhao"]
    assert heuristic_followups(
        "explain gravity",
        "# **Gravity** and `Force`\n" + "text " * 60) == \
        ["Tell me more about Gravity and Force"]


def test_continue_abbreviation_dot_not_sentence_end():
    from backend.continuation import join_continuation

    assert join_continuation("Dr.", "Sharma said hello") == \
        "Dr. Sharma said hello"
    assert join_continuation("U.S.", "A. is big") == "U.S.A. is big"
    assert join_continuation("U.S.", "Army base") == "U.S. Army base"
    assert join_continuation("J.", "R. R. Tolkien") == \
        "J. R. R. Tolkien"
    # A real sentence end still keeps its paragraph break.
    assert join_continuation("First.", "Second sentence.") == \
        "First.\n\nSecond sentence."
    # JS mirror: same rule + Hindi continuation not glued.
    assert "P51B8-A" in CHAT
    assert "\\p{L}\\p{N}" in CHAT
