"""P51B98-C: chat surface defects.

Measured at base 756aa264e (probe_p51b98_c_chat, 1280x900 +
390x844): composer one row mic beside Send, Speak once per reply,
suggestions/chips clean, single fit user bubble, transparent
assistant, code toolbar/language, Thinking real steps and the
length-limit Continue all worked; overflow 0, unnamed 0.

Three defects: (1) phone code-incomplete Continue 36px and the
"Open in Code Agent" suggestion 32px, under the 44px touch floor
(a later CSS block re-set the Continue height after the coarse
rule; the suggestion sits outside .msg-actions); (2) keyboard
Continue dropped focus to <body> because generation hides the
button; (3) long code lines scrolled inside the code element,
whose scrollbar sat below the pre's fold on tall blocks, while
the labelled focusable pre could not scroll sideways at all.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
CSS = (FE / "css/style.css").read_text(encoding="utf-8")
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")


def test_phone_continue_and_suggestion_keep_touch_floor():
    # The coarse rule must land after the 36px notice rule it beats.
    notice = CSS.index(".msg-code-incomplete-notice .continue-reply-btn{")
    coarse = CSS.index(".msg-code-incomplete-notice .continue-reply-btn,\n"
                       "  .chat-suggestion-btn{min-height:44px;}")
    assert coarse > notice
    assert "@media (pointer:coarse){" in CSS[notice:coarse]


def test_generation_hands_focus_from_hidden_continue_to_composer():
    body = CHAT.split("function setSendButtonState(generating) {")[1] \
        .split("function updateSendAvailability")[0]
    # Focus is captured and moved before data-generating hides the
    # Continue/Regenerate buttons; touch keeps its keyboard closed.
    assert body.index("active.matches('.continue-reply-btn, .regenerate-btn')") \
        < body.index("toggleAttribute('data-generating'")
    assert "elements.messages?.contains(active)" in body
    assert "(pointer: fine)" in body
    assert "elements.messageInput?.focus({ preventScroll: true })" in body


def test_code_scroller_is_the_labelled_pre():
    # Code sized to its longest line: the pre owns both scrollbars.
    assert ".code-block pre code{display:block; width:max-content; min-width:100%;" in CSS
    # Wrapped mode (toggle or setting) returns to the block width.
    assert '.code-block.code-wrapped pre code,\nbody[data-pref-code-lines-wrap="true"] .code-block pre code{width:auto;}' in CSS
    assert ".code-block pre{margin:0; overflow-x:auto;}" in CSS
