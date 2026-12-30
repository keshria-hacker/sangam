"""FIX30-A pins: assistant long-token wrap, Send corner at
401-480px, aligned 36px controls at 401-640px fine pointer, chip
focus preserved across upload re-renders, chip arrow walk.

Geometry proven by tests/e2e/probe_fix30_chat.py +
probe_fix30b_chat.py + probe_fix30c_chat.py (before) and
probe_fix30d_chat.py (after) — real backend + Chromium, internal
shots only. Measured before: assistant reply with a 180-char token
scrollWidth 1620 in a 788px column (clipped); at 412/430px coarse
and 420-480px fine Format sat right of Send, Send out of its
corner; at 481-640px fine controls were 32/32/28/34px with tops
off by 1-3px; a focused chip Remove button lost focus to <body>
when its upload finished; chip buttons ignored arrows. Phone 390
composer 374x134 and desktop 788x100 before and after.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
STYLE = (FE / "css/style.css").read_text(encoding="utf-8")
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")


def test_brace_balanced():
    clean = re.sub(r"/\*.*?\*/", "", STYLE, flags=re.S)
    assert clean.count("{") == clean.count("}")


def test_assistant_response_wraps_long_tokens():
    block = STYLE[STYLE.index(".assistant-response {"):]
    block = block[:block.index("}")]
    assert "overflow-wrap: break-word;" in block


def test_send_corner_401_to_480():
    block = STYLE[STYLE.index("@media (min-width:401px) and (max-width:480px){"):]
    block = block[:block.index("\n}\n")]
    assert ".composer-controls>[data-format-toggle]{order:6;}" in block
    assert ".composer-meta{order:7;margin-inline-start:auto;}" in block
    assert ":is(#stopBtn,.chat-stop-btn){order:8;}" in block
    # <=400px phone layout is not touched by this block.
    assert "max-width:400px" not in block


def test_aligned_36px_controls_401_to_640_fine_pointer():
    block = STYLE[STYLE.index(
        "@media (min-width:401px) and (max-width:640px) and (pointer:fine){"):]
    block = block[:block.index("\n}\n")]
    assert ".composer-controls .icon-btn{width:36px;height:36px;}" in block
    assert ".composer-controls .model-selector-btn{height:36px;}" in block
    assert ".composer-controls .pill-control{min-height:36px;}" in block
    assert ("body .composer-controls>[data-format-toggle].pill-control"
            "{min-height:36px;}") in block
    assert ":is(#stopBtn,.chat-stop-btn){width:36px;height:36px;}" in block


def test_chip_focus_preserved_across_rerender():
    block = CHAT[CHAT.index("function renderFileChips()"):]
    block = block[:block.index("notebook source picker")]
    assert "container.contains(document.activeElement)" in block
    assert "focusedChip?.dataset.fileDraftId" in block
    assert 'CSS.escape(focusedChipId)' in block
    # Gone chip (failed upload) lands in the message box, not body.
    assert "(target || elements.messageInput)?.focus();" in block


def test_chip_strip_arrow_walk():
    block = CHAT[CHAT.index("container.dataset.arrowWalk"):]
    block = block[:block.index("notebook source picker")]
    assert "['ArrowRight', 'ArrowLeft', 'Home', 'End'].includes(event.key)" in block
    assert ".filter((el) => el.offsetParent)" in block
    assert "buttons[next].focus();" in block
