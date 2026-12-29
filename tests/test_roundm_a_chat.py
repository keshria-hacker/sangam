"""Round M lane A: chat journeys (code answers, Analyze, chips,
Thinking, attachments, Continue, plain errors, honest labels).

Reproduced in real Chromium (desktop + 390px, mock provider)
before fixing:

- ````c++`` / ````c#`` / ````f#`` code blocks were labelled just
  "code" and downloaded as ``code.txt`` (the language pattern
  excluded ``+``/``#``); several common languages also had no
  download extension (html, java, rust, ... -> ``.txt``).
- A fast reply settled as "Thought for 0.0s".
- Attaching an unreadable file said only "Unsupported file type
  — 1 file was skipped" (which file? what works?); attaching a
  picture to a text-only model said "Choose a model that
  accepts Chat images" (jargon, no next step, file unnamed).
- "analyze 42" / "analyze jan 100" fell through to a model (or
  a no-model dead end) instead of plain instant guidance;
  "median/mode/range of 42" likewise.
- The Thinking panel step read "Read 1 attached/source file".
- The "Summarize a document" suggestion card, with the file
  picker cancelled, left a prompt about "the attached document"
  with nothing attached and no hint.

Verified working in the same journeys (no change): code
Copy/Run/More (Wrap, Line numbers, Download, Open in
Documents, Edit code) desktop + phone, Run plain errors
(syntax/input/divide-by-zero), suggestion chips + draft
protection, Thinking expand/collapse with real steps,
attachment preview/remove/re-add/send-while-uploading queue,
Continue on incomplete code and length-truncated replies,
plain stream error with draft kept + Retry.
"""
import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
FE = ROOT / "mainfiles" / "frontend"
MARKDOWN = (FE / "js/shared/markdown.js").read_text(encoding="utf-8")
VIEW = (FE / "js/features/chat/message_view.js").read_text(encoding="utf-8")
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
STREAM = (ROOT / "mainfiles/backend/api_routes"
          / "chat_stream_routes.py").read_text(encoding="utf-8")


def _run(text):
    from backend.instant_commands import run_instant_command
    return asyncio.run(run_instant_command(
        None, user_id="1", text=text))


def test_code_language_label_and_download_extension():
    # c++/c#/f# keep their real label; download gets a real suffix.
    assert "language-([a-zA-Z0-9+#.-]+)" in MARKDOWN
    assert "language-([a-z0-9_+#.-]{1,32})" in VIEW
    for pair in ("'c++': 'cpp'", "'c#': 'cs'", "'f#': 'fs'",
                 "html: 'html'", "java: 'java'", "rust: 'rs'",
                 "go: 'go'", "ruby: 'rb'", "php: 'php'",
                 "markdown: 'md'", "jsx: 'jsx'", "tsx: 'tsx'"):
        assert pair in MARKDOWN, pair


def test_thought_label_never_zero_seconds():
    assert "under a second" in VIEW
    assert "secs < 0.1" in VIEW


def test_attachment_toasts_name_file_and_next_step():
    assert "That file type cannot be read here" in CHAT
    assert "rejectedName" in CHAT and "blockedName" in CHAT
    assert "Sangam can read PDF, Word (.docx)" in CHAT
    assert "This model cannot look at pictures" in CHAT
    assert "accepts Chat images" not in CHAT
    assert "Unsupported file type" not in CHAT


def test_needs_file_card_says_attach_first():
    assert "Attach the document first" in CHAT


def test_thinking_step_plain_file_words():
    assert "attached/source" not in STREAM
    assert "for this reply" in STREAM
    assert "nothing in them answered this question" in STREAM


def test_analyze_one_number_plain_guidance_no_model():
    from backend.instant_commands import parse_instant_command
    for ask in ("analyze 42", "analyze jan 100",
                "analyze marks 80", "summary of 42"):
        plan = parse_instant_command(ask)
        assert plan and plan["command"] == "analyze_numbers", ask
        result = _run(ask)
        assert result["handled"] and result["model_used"] is False
        assert "One number" in result["message"]
        assert "at least two numbers" in result["message"]
        assert "analyze 10, 20, 30" in result["message"]
    # The stated number/label is named back, not dropped.
    assert "jan (100)" in _run("analyze jan 100")["message"]
    assert "for marks" in _run("analyze marks 80")["message"]


def test_analyze_lookalikes_still_fall_through():
    from backend.instant_commands import parse_instant_command
    for ask in ("analyze my life story",
                "analyze sales report essay",
                "analyze chapter 5", "analyze the chapter 5",
                "analyze page 10", "analyze question 3"):
        assert parse_instant_command(ask) is None, ask
    # Two or more numbers still get the full analysis.
    result = _run("analyze 10, 20, 30")
    assert "total = 60" in result["message"]


def test_stats_of_one_number_answers_instantly():
    assert _run("median of 42")["message"] == \
        "The median of 42 is 42."
    assert _run("range of 42")["message"] == \
        "The range of 42 is 0."
    assert _run("mode of 42")["message"] == \
        "The mode of 42 is 42 (appears 1 time)."
    # Controls: multi-value stats unchanged, look-alike falls through.
    assert _run("median of 10, 20")["message"] == \
        "The median of 10, 20 is 15."
    from backend.instant_commands import parse_instant_command
    assert parse_instant_command(
        "mode of transport in india history") is None
