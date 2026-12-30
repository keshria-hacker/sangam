"""P51B9-A chat depth: dictation comparisons half-converted
("x < or equal to y"), decimal/into/squared/degrees/variable
maths, spoken quote/backtick pairs, Devanagari marks, code
variable i; transform chips dropped in three languages;
Continue abbreviation-before-number/URL/percent-operator glue;
Thinking step-time 60s/60m rounding. Mic beside Send and
transparent output verified in place, untouched.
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


def test_dictation_comparisons_decimal_degrees_variable_maths():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    # Half-converted comparisons were worse than words.
    assert text("x less than or equal to y") == "X ≤ y"
    assert text("x greater than or equal to 5") == "X ≥ 5"
    assert text("a is not equal to b") == "A ≠ b"
    assert text("pi is equal to 3 point 14") == "Pi = 3.14"
    assert text("version 3 point 12 kholo") == "Version 3.12 kholo"
    assert text("5 into 4 equals 20") == "5×4 = 20"
    assert text("2 squared plus 3 cubed minus 1") == "2²+3³-1"
    assert text("temperature 30 degrees celsius hai") == \
        "Temperature 30°C hai"
    assert text("angle 90 degrees") == "Angle 90°"
    assert text("return x plus y minus z") == "Return x + y - z"
    # Content phrases stay words.
    assert text("plus points batao a plus grade mila") == \
        "Plus points batao a plus grade mila"
    assert text("point 5 mein batao degrees of freedom") == \
        "Point 5 mein batao degrees of freedom"
    # Code variable i is not the pronoun.
    assert text("for i in range open bracket 10 close bracket colon") == \
        "For i in range (10):"
    assert text("i am happy") == "I am happy"


def test_dictation_quote_pairs_symbols_hindi_marks():
    from backend.voice.dictation_cleanup import clean_dictation

    text = lambda t: clean_dictation(t)["text"]  # noqa: E731
    assert text("single quote hello single quote double quote "
                "world double quote") == "‘hello’ “world”"
    assert text("back tick print x back tick chalao") == \
        "`print x` chalao"
    assert text("bullet point first point new line bullet point "
                "second point") == "- First point\n- Second point"
    assert text("wait ellipsis what happened") == "Wait… what happened"
    assert text("ठीक है अल्प विराम आगे बढ़ो अर्ध विराम रुको "
                "विस्मयादिबोधक चिह्न") == "ठीक है, आगे बढ़ो; रुको!"
    # Browser mirror carries the same forms (exercised in node).
    assert "P51B9-A" in CTRL
    assert "greater than or equal to" in CTRL
    assert "single quote" in CTRL and "bullet point" in CTRL
    assert "अल्प विराम" in CTRL


def test_transform_chips_three_languages_offtopic_still_dropped():
    from backend.chat_depth import clean_followups, parse_followups

    answer = "Gravity is a force that pulls objects. " * 20
    for chip in ("Explain like I'm five", "ELI5 me samjhao",
                 "Mujhe quiz karo", "Is par quiz banao",
                 "मुझे प्रश्न पूछो", "Give an example in Hindi",
                 "Hindi mein example do", "Convert this to a table",
                 "Table banao iska", "Make a mind map",
                 "Summarize in bullet points",
                 "Bullet points mein summary do",
                 "What are the pros and cons",
                 "Fayde aur nuksan batao", "Compare both options",
                 "Dono ko compare karo", "Explain step by step",
                 "Daily life se example do",
                 "Exam ke liye important points batao",
                 "Important points for exam", "Detail mein batao",
                 "Draw a diagram", "Mnemonic banao yaad karne ke liye",
                 "Common mistakes batao", "Galtiyan kahan hoti hain",
                 "Previous year questions do", "Short notes banao",
                 "English mein translate karo", "Pronunciation batao",
                 "Meaning batao is shabd ka", "Synonym batao",
                 "Essay likho is par", "Leave application likho",
                 "Email draft karo", "Resume banao mera"):
        assert clean_followups(
            [chip], "gravity samjhao", answer) == [chip], chip
    for chip in ("Explain like I'm five", "मुझे प्रश्न पूछो",
                 "Convert this to a table",
                 "Meaning batao is shabd ka",
                 "Galtiyan kahan hoti hain"):
        assert parse_followups(chip) == [chip], chip
    # Off-topic asks and code chips after a prose reply still drop;
    # the code chip passes after a code reply.
    assert clean_followups(["Write a poem about cats"],
                           "gravity samjhao", answer) == []
    assert clean_followups(["Tell me about cricket"],
                           "gravity samjhao", answer) == []
    assert clean_followups(["Debug this code"],
                           "gravity samjhao", answer) == []
    assert clean_followups(
        ["Debug this code"], "snake banao",
        "```python\nx = 1\n```\n" + "word " * 30) == ["Debug this code"]


def test_generic_headings_faq_references_hindi():
    from backend.chat_depth import heuristic_followups

    for heading in ("# FAQ", "# References", "# भूमिका",
                    "# उपसंहार", "# प्रश्न"):
        assert heuristic_followups(
            "explain", heading + "\n" + "word " * 80) == [
            "Give me a simple example",
            "Explain this in simpler words"], heading


def test_continue_abbrev_number_url_operator_spacing():
    from backend.continuation import join_continuation

    assert join_continuation("approx.", "50 log") == "approx. 50 log"
    assert join_continuation("No.", "5 wala") == "No. 5 wala"
    assert join_continuation("Fig.", "2 dekho") == "Fig. 2 dekho"
    assert join_continuation("Jan.", "15 ko") == "Jan. 15 ko"
    assert join_continuation("Rs.", "500 hai") == "Rs. 500 hai"
    assert join_continuation("https://example.", "com kholo") == \
        "https://example.com kholo"
    assert join_continuation("mail a@gmail.", "com par bhejo") == \
        "mail a@gmail.com par bhejo"
    assert join_continuation("50%", "discount hai") == \
        "50% discount hai"
    assert join_continuation("x =", "5") == "x = 5"
    assert join_continuation("a +", "b = c") == "a + b = c"
    assert join_continuation("3.14", "is pi") == "3.14 is pi"
    assert join_continuation("price 100", "rupees hai") == \
        "price 100 rupees hai"
    assert join_continuation("(hello)", "world") == "(hello) world"
    # Glues that must stay glued.
    assert join_continuation("distance 100", "km hai") == \
        "distance 100km hai"
    assert join_continuation("Hello wor", "ld again") == \
        "Hello world again"
    assert join_continuation("Version 3.", "12 is out") == \
        "Version 3.12 is out"
    assert join_continuation("First.", "Second sentence.") == \
        "First.\n\nSecond sentence."
    assert "P51B9-A" in CHAT  # JS mirror


def test_thinking_step_time_rounding_and_owner_law():
    # 59.6s read "+60s" and 3599.6s "+60m 0s" in step times
    # while the headline already rounded whole-first.
    assert "P51B9-A" in VIEW
    assert "at < 9.95" in VIEW
    assert "Math.round(at) < 60" in VIEW
    assert "Math.round(at) < 3600" in VIEW
    # Mic beside Send + transparent output untouched.
    assert HTML.index('id="micBtn"') < HTML.index('id="sendBtn"')
    assert ".msg.assistant,.msg.assistant .msg-body," \
        ".assistant-response{\n  background:transparent" in CSS
