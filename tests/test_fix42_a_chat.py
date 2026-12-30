"""FIX42-A pins: deeper transparent/premium chat.

Round 41 made the reply itself transparent; probe_fix42_a.py
(real backend + Chromium, 1440/1024/390/320) then measured the
boxes still living inside it: blockquote fill 788x51, tool-call
box-in-box 788x151, citation pill, clarification card,
warning-filled length notice, zebra/uppercase table, anonymous
code block (no language, icon row only), "Done — 0.1s" above
every plain reply, assistant meta wrapping to 370x44 on phones,
action row wrapping to 300x92 at 320px, code-incomplete warning
inside the actions row (68px desktop / 139px phone), and
suggestion chips like "Tell me more about Conclusion".
"""
import re
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")
BLOCK = CSS[CSS.index("FIX42-A: deeper transparent"):]
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
VIEW = (FE / "js/features/chat/message_view.js").read_text(encoding="utf-8")
MD = (FE / "js/shared/markdown.js").read_text(encoding="utf-8")


def test_css_brace_balanced():
    clean = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
    assert clean.count("{") == clean.count("}")


def test_inner_surfaces_transparent():
    for sel in (".assistant-response blockquote{",
                ".tool-call{", ".citation-item{",
                ".msg-truncated-notice{"):
        rule = BLOCK[BLOCK.index(sel):].split("}")[0]
        assert "background:transparent" in rule, sel
    assert ".clarification-card{background:transparent;" in SURFACES
    assert ".assistant-response .table-scroll{border:none" in BLOCK
    assert "text-transform:none" in BLOCK  # table header, not shouting
    assert ".tool-call-args code,.tool-call-result code{" in BLOCK
    # Fake heading anchor + random external glyph gone; links underline.
    assert ":is(h1,h2,h3,h4,h5,h6)::before{content:none;}" in BLOCK
    assert ':not([href*="127.0.0.1"]):after{content:none;}' in BLOCK
    assert "text-decoration:underline" in BLOCK
    # Citation hover tooltip box gone (preview disclosure remains).
    assert ".citation-item::after,.citation-item::before{display:none;}" in SURFACES


def test_code_block_names_its_language():
    assert "langLabel.className = 'code-lang'" in MD
    assert "language || 'Code'" in MD
    assert "controls.prepend(langLabel)" in MD
    assert "copyBtn.title = 'Copy code'" in MD
    assert ".code-lang{margin-inline-end:auto" in BLOCK
    # Run still inserts before the More wrap, after the label.
    assert "controls.insertBefore(run, moreWrap)" in VIEW


def test_thinking_settled_generic_panel_leaves():
    # P51-B owner order supersedes FIX42-A: settled panel stays as
    # a reopenable "Thought for Xs" line, never vanishes.
    assert "Thought for" in VIEW
    assert "section.hidden = false" in VIEW
    assert ".msg-thinking[hidden]{display:none;}" in BLOCK
    # User toggle / expand pref keep it open after done.
    assert "userToggled" in VIEW and "thinkingDisplay !== 'expand'" in VIEW
    # Remaining toggle keeps the 44px touch floor; reasoning upright.
    assert ".msg-thinking summary.msg-phase-status{min-height:44px;}" in BLOCK
    assert ".msg-reasoning-content{font-style:normal;}" in BLOCK


def test_meta_and_actions_one_deliberate_row():
    assert ".msg-meta{flex-wrap:nowrap" in BLOCK
    assert ".msg-response-time,.msg-provider-tag{display:none;}" in BLOCK
    assert ".msg-actions{flex-wrap:nowrap;}" in BLOCK
    # 320px: icons (title/aria kept), words return where they fit.
    assert "@media (max-width:400px)" in BLOCK
    assert ".msg-action-label{display:none;}" in BLOCK
    # Visible assistant row is Copy / Regenerate / More; Save moved
    # into More with full words, handler class unchanged.
    visible = VIEW.split('class="msg-more-menu')[0].rsplit(
        'class="msg-actions', 1)[1]
    assert "save-msg-btn" not in visible
    assert "Save as Markdown file" in VIEW
    for title in ('title="Copy message"', 'title="Regenerate response"',
                  'title="More message actions"', 'title="Edit message"'):
        assert title in VIEW
    # Code-incomplete warning is its own line, not in the actions row.
    assert "msg-code-incomplete-notice" in VIEW
    notice = VIEW.index("${truncatedHtml}")
    assert VIEW.index('<div class="msg-actions', notice) > notice


def test_suggestion_chips_plain_or_hidden():
    from backend.chat_depth import heuristic_followups, parse_followups

    long = "word " * 30
    # Document-section headings earn no chip.
    assert heuristic_followups("plan", f"## Conclusion\nDone. {long}") == []
    assert heuristic_followups("plan", f"## Summary\nDone. {long}") == []
    # Numbering/markdown stripped; real topics still earn plain chips.
    assert heuristic_followups(
        "plan", f"## 1. Costs\nRent.\n## **Risks**\nLoss. {long}"
    ) == ["Tell me more about Costs", "Tell me more about Risks"]
    # Near-duplicates differing only in case/punctuation collapse.
    assert parse_followups(
        '["Tell me more about Costs", "Tell me more about costs?"]'
    ) == ["Tell me more about Costs"]
    # Cached generic heading chips are dropped client-side too.
    assert "tell me more about conclusion" in CHAT


def test_composer_and_welcome_quiet_geometry_kept():
    # More/Format match their quiet neighbours (direct children
    # only, so the More menu's active toggles keep their state).
    assert ".composer-controls > .pill-control{" in BLOCK
    assert ".suggestion-card{background:transparent;" in BLOCK
    assert ".suggestion-card i{background:transparent;" in BLOCK
