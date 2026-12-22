"""P51B119-C pins: code toolbar Run/copy, snake, Analyze plain.

Copy carries a visible word, Run names the Python code without
sandbox jargon and its result is a labelled status, Analyze is
described in plain words in Mode, slash and the chat palette.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MD = (ROOT / "mainfiles/frontend/js/shared/markdown.js").read_text(encoding="utf-8")
VIEW = (ROOT / "mainfiles/frontend/js/features/chat/message_view.js").read_text(encoding="utf-8")
POP = (ROOT / "mainfiles/frontend/js/features/composer/popovers.js").read_text(encoding="utf-8")
SLASH = (ROOT / "mainfiles/frontend/js/features/composer/slash.js").read_text(encoding="utf-8")
CHAT = (ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(encoding="utf-8")


def test_copy_button_carries_visible_word():
    assert "'<i class=\"fa-regular fa-copy\" aria-hidden=\"true\"></i><span>Copy</span>'" in MD
    assert "<span>Copied</span>" in MD
    assert "<span>Copy failed</span>" in MD
    assert "copyBtn.setAttribute('aria-label', 'Copy code');" in MD
    assert "copy-code-word-btn" in MD
    css = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
    assert ".code-block-controls > .copy-code-btn.copy-code-word-btn{width:auto;min-width:64px;" in css


def test_run_names_python_plainly_and_result_is_status():
    assert "run.setAttribute('aria-label', 'Run this Python code');" in VIEW
    assert "sandbox" not in VIEW.split("run.title")[1].split("\n")[0]
    assert "cannot open your files or use the internet" in VIEW
    assert "output.setAttribute('role', 'status');" in VIEW
    assert "output.setAttribute('aria-label', 'Code run result');" in VIEW


def test_analyze_plain_everywhere_offered():
    plain = "Look closely at the facts, the reasons, and what is still unsure"
    assert plain in POP and plain in SLASH
    assert "Look closely at the facts and reasons in this chat" in CHAT
    for src in (POP, SLASH, CHAT):
        assert "Examine evidence" not in src
        assert "assumptions and uncertainty" not in src


def test_snake_surfaces_stand():
    # Complete/incomplete truth and the More menu stay wired.
    assert "This code looks incomplete" in VIEW
    assert "More code actions" in MD
    assert "'Line numbers'" in MD and "'Expand code'" in MD
    assert "['python', 'py', 'python3', 'py3']" in VIEW
