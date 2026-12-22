"""P51B3-A chat depth: regenerate in place, fence-aware incomplete
code, Hindi suggestion chips, voice segment joining + language
codes, rupees/Devanagari analyze amounts, honest file Thinking step.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

CHAT = (ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(encoding="utf-8")
VIEW = (ROOT / "mainfiles/frontend/js/features/chat/message_view.js").read_text(encoding="utf-8")
CTRL = (ROOT / "mainfiles/frontend/js/features/voice/controller.js").read_text(encoding="utf-8")
STREAM = (ROOT / "mainfiles/backend/api_routes/chat_stream_routes.py").read_text(encoding="utf-8")


def test_regenerate_streams_in_place_not_below_old_reply():
    # Old reply hides for Continue AND Regenerate; every removal
    # path restores it, clarification and finalisation errors too.
    assert "previousReplyNode && (resumeResponse || replaceResponse)" in CHAT
    assert "if (previousReplyNode) previousReplyNode.hidden = false;" in CHAT
    assert "askedForClarification && !aborted) {\n        restorePreviousReply();" in CHAT
    assert "typingNode.remove(); restorePreviousReply();" in CHAT
    # Seed paint stays Continue-only (regenerate starts fresh).
    assert "if (resumeResponse) {\n        const seedEl" in CHAT


def test_incomplete_code_is_fence_aware():
    # ```` example wrapping ``` is complete; counting fence lines
    # called it incomplete (Continue + no chips for finished code).
    assert "export function hasUnclosedCodeFence" in CHAT
    assert "hasUnclosedCodeFence(last.content)" in CHAT
    assert "hasUnclosedCodeFence(response.content)" in CHAT
    assert "fenceCount" not in VIEW
    assert "_openFence" in VIEW
    from backend.chat_depth import heuristic_followups

    done = "````markdown\n```python\nx = 1\n```\n````\nDone."
    assert heuristic_followups("md example do", done)
    assert heuristic_followups("snake banao", "```python\nprint(1)\n") == []
    # ~~~ code earns the same chips as ``` code.
    # P51B7-B: Hinglish ask earns Hinglish code chips.
    assert heuristic_followups(
        "snake banao", "~~~python\nprint(1)\n~~~\nDone") == [
        "Code samjhao", "Run karke dikhao", "Example do"]
    assert heuristic_followups("snake banao", "~~~python\nprint(1)\n") == []


def test_hindi_reply_earns_hindi_suggestion_chips():
    from backend.chat_depth import (clean_followups, heuristic_followups,
                                    plain_followup_chip)

    reply = "गुरुत्वाकर्षण वह बल है जो वस्तुओं को पृथ्वी की ओर खींचता है। " * 10
    assert heuristic_followups("गुरुत्वाकर्षण समझाओ", reply) == [
        "एक आसान उदाहरण दो", "और आसान शब्दों में समझाओ"]
    # Model Hindi chips pass relevance + plain gates now.
    assert clean_followups(
        ["गुरुत्वाकर्षण का उदाहरण दो"], "गुरुत्वाकर्षण क्या है", reply) == [
        "गुरुत्वाकर्षण का उदाहरण दो"]
    assert plain_followup_chip("गुरुत्वाकर्षण का उदाहरण दो")
    # Hindi code ask gets Hindi code chips; English stays English.
    assert heuristic_followups(
        "साँप का खेल बनाओ", "```python\nprint(1)\n```\nहो गया")[0] == \
        "इस कोड को आसान शब्दों में समझाओ"
    # Off-topic Hindi chip still dropped (no topic word, not plain set).
    assert clean_followups(
        ["क्रिकेट का स्कोर बताओ"], "गुरुत्वाकर्षण क्या है", reply) == []


def test_browser_dictation_segments_join_with_space():
    assert "joinSeg(finalText, result[0].transcript)" in CTRL
    assert "finalText += result[0].transcript" not in CTRL


def test_voice_language_codes_normalise():
    from backend.voice.service import _normalize_language

    assert _normalize_language("hindi") == "hi"
    assert _normalize_language("en-US") == "en"
    assert _normalize_language("en_IN") == "en"
    assert _normalize_language("hi-IN") == "hi"
    assert _normalize_language("english") == "en"
    # Unknown words are never invented into a code.
    assert _normalize_language("klingon") == "klingon"
    assert _normalize_language(None) is None


def test_analyze_rupees_word_and_devanagari_digits():
    from backend.data_analysis import compute_stats, parse_csv

    d = parse_csv('item,amount\nA,500 rupees\nB,12.5 lakh rupees\n'
                  'C,500 rs\nD,"१,०००"\n')
    assert d.column_kind("amount") == "numeric"
    assert compute_stats(d)["columns"]["amount"]["sum"] == \
        500 + 1_250_000 + 500 + 1000
    # P51B12-B: dollars/euros/pounds are numeric like rupees.
    d = parse_csv("item,x\nA,500 dollars\nB,600 dollars\n")
    assert d.column_kind("x") == "numeric"
    # Ambiguous forms stay unguessed; percent stays explicit.
    d = parse_csv("item,x\nA,500 points\nB,600 points\n")
    assert d.column_kind("x") == "text"
    d = parse_csv("item,x\nA,15%\nB,20%\n")
    assert d.column_kind("x") == "text"


def test_thinking_file_step_says_what_really_happened():
    assert "_files_read = len({c.get" in STREAM
    assert "_files_no_evidence = True" in STREAM
    assert "no \"\n                            \"passage answered" in STREAM \
        or "passage answered this question" in STREAM
    assert "Attached files could not be read for" in STREAM
    # The id-count claim is gone.
    assert "_n = len(effective_file_ids)" not in STREAM
