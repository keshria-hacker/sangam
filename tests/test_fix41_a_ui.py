"""FIX41-A pins: transparent reply, single user bubble, quiet menus.

Owner laptop photos 2026-12-19 (round 40): user message was a huge
brown box with an inner white bubble; assistant reply sat in a
white/black card; code toolbar showed 8 buttons; four chat links
sat permanently on top; follow-up chips were generic/confusing.
Measured before (probe_fix41_a.py, 1440px, bubble preference on):
user outer 646x233 rgb(116,64,15) around a 431x152 inner bubble,
assistant 788x515 rgb(252,249,241) card, 4 top links, 7-8 code
buttons, generic chips. Geometry after is proven by the same probe.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")
BLOCK = CSS[CSS.index("FIX41-A: chat premium"):]
HTML = (FE / "index.html").read_text(encoding="utf-8")
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
VIEW = (FE / "js/features/chat/message_view.js").read_text(encoding="utf-8")
MD = (FE / "js/shared/markdown.js").read_text(encoding="utf-8")


def test_css_brace_balanced():
    clean = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
    assert clean.count("{") == clean.count("}")


def test_no_brown_box_or_assistant_card():
    # The root defect: --accent-soft (a text colour) as a surface,
    # and the whole-row card paint, are gone for good.
    assert 'body[data-pref-chat-bubble="true"] .msg.user{' not in CSS
    assert "background:var(--accent-soft)" not in CSS.split(
        "data-pref-chat-bubble")[1].split("}")[0]
    assert ".msg.assistant,.msg.assistant .msg-body,.assistant-response{" \
        in BLOCK
    assert "background:transparent;border:none;box-shadow:none;" in BLOCK
    assert ".msg.user .msg-content{width:fit-content" in BLOCK
    assert "max-width:min(75%,40rem)" in BLOCK


def test_code_toolbar_overflow_keeps_every_action():
    for label in ("Copy code", "Wrap", "Line numbers", "Expand",
                  "Download code", "More code actions"):
        assert label in MD
    for label in ("Open code in Documents", "Run", "Edit code"):
        assert label in VIEW
    # Secondary actions go into the menu; Run stays visible.
    assert "moreMenu.append(wrap, numbers" in MD
    # FIX45-A: Expand joined the secondary menu.
    assert "moreMenu.append(wrap, numbers, expand," in MD
    assert "controls.insertBefore(run, moreWrap)" in VIEW
    assert "querySelector('.code-more-menu')" in VIEW
    # Keyboard/touch: Esc closes + focus returns, 44px coarse floor.
    assert "moreBtn.focus()" in MD
    assert ".code-more-menu .copy-code-btn" in BLOCK
    assert "min-height:44px" in BLOCK


def test_top_links_behind_one_chat_tools_button():
    assert HTML.count("chat-tools-btn") == 2  # main + workspace template
    assert HTML.count("chat-tools-menu") == 2
    for field in ("chatFindBtn", "chatInstructionsBtn",
                  "chatBranchesBtn", "chatCompareBtn"):
        assert field in HTML  # same buttons/handlers, just in the menu
    assert "setToolsOpen" in CHAT
    assert "elements.toolsBtn?.focus()" in CHAT
    # Dialogs return focus to the visible button, not a hidden item.
    assert "openChatFind(elements.toolsBtn" in CHAT


def test_chips_relevant_plain_or_hidden():
    from backend.chat_depth import heuristic_followups, parse_followups

    # Generic filler is gone: a plain reply earns no chips.
    assert heuristic_followups("hi", "Hello! How can I help?") == []
    # Seam union with FIX41-F: code replies get plain run/explain steps.
    assert heuristic_followups("show code", "```python\nprint(1)\n```") == [
        "Explain this code simply", "How do I run this code?",
        "Give a small example to test it"]
    chips = heuristic_followups(
        "budgets", "## Costs\nBudgets cap spend. Want an example?")
    assert chips and len(chips) <= 3
    assert all("concrete example" not in c for c in chips)
    # Model chips: vague/long/code-like dropped, clear ones kept.
    assert parse_followups(
        '["What should I do next?", "Show a monthly budget example",'
        ' "`code` chip", "' + "word " * 20 + '"]'
    ) == ["Show a monthly budget example"]
    # Frontend also drops cached generics and hides after short /
    # interrupted / length-limited replies; label says what chips do.
    assert "You could ask:" in CHAT
    assert "Tap to ask this" in CHAT
    assert "last.generation?.truncated === true" in CHAT
    assert "white-space:normal" in BLOCK  # words never ellipsised away


def test_length_limit_notice_plain_continue_obvious():
    assert "msg-truncated-notice" in VIEW
    assert "Stopped at the length limit." in VIEW
    assert "This reply is incomplete" in VIEW
    assert 'class="continue-reply-btn"' in VIEW
    assert ".msg-truncated-notice .continue-reply-btn" in BLOCK
    assert "background:var(--accent)" in BLOCK
