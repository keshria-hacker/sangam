"""FIX29-A pins: Sources/Format/drill-in arrow entry, message
action + follow-up arrow walk, edit Alt+Enter newline + save
focus, Thinking toggle target.

Geometry proven by tests/e2e/probe_fix29_chat.py +
probe_fix29b_chat.py + probe_fix29c_chat.py (before) and
probe_fix29e_chat.py (after) — real backend + Chromium,
1440/720/390, internal shots only. Measured before at 1440x900:
ArrowDown on Sources and Format did nothing (Sources panel sits
before the textarea in the DOM, so forward Tab from Sources went
More -> Format -> Send -> page wrap, never into the open panel;
its Done button hid the panel under its own focus, focus fell to
<body>); ArrowRight on Mode/Tools/Tune drill-in rows was dead;
message action row and follow-up chips ignored arrows/Home/End;
Alt+Enter in the message editor SAVED the edit (composer treats
it as a newline since FIX28-A) and a saved edit left focus on
<body>; the Thinking summary toggle measured 120x27. Phone
composer 374x134 and desktop 788x100 before and after.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
STYLE = (FE / "css/style.css").read_text(encoding="utf-8")
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
MSG = (FE / "js/features/chat/message_view.js").read_text(encoding="utf-8")
POP = (FE / "js/features/composer/popovers.js").read_text(encoding="utf-8")
FMT = (FE / "js/features/composer/format_toolbar.js").read_text(encoding="utf-8")


def test_brace_balanced():
    clean = re.sub(r"/\*.*?\*/", "", STYLE, flags=re.S)
    assert clean.count("{") == clean.count("}")


def test_sources_arrows_enter_and_done_returns_focus():
    block = CHAT[CHAT.index("elements.sourcesBtn?.addEventListener('keydown'"):]
    block = block[:block.index("updateSourcesButton();", 200)]
    assert "void openNotebookSourcePicker();" in block
    assert "panel.querySelector('#nbPickerSelect')" in block
    assert "panel.querySelector('#nbPickerDone')" in block
    done = CHAT[CHAT.index("panel.querySelector('#nbPickerDone')"):]
    done = done[:done.index("});") + 3]
    assert "closeNotebookSourcePicker();" in done
    assert "elements.sourcesBtn?.focus();" in done


def test_format_toggle_arrows_enter_toolbar():
    block = FMT[FMT.index("toggle.addEventListener('keydown'"):]
    block = block[:block.index("bar.addEventListener('keydown'")]
    assert "if (bar.hidden) setOpen(true);" in block
    assert "(event.key === 'ArrowDown' ? buttons[0] : buttons.at(-1))?.focus();" in block


def test_drill_in_arrow_right_opens_arrow_left_returns():
    block = POP[POP.index("for (const [btn, pop] of [[modeBtn, modePop]"):]
    block = block[:block.index("document.addEventListener('keydown', (e) => {")]
    assert "if (e.key !== 'ArrowRight') return;" in block
    # Synthetic click takes the detail-0 keyboard entry path.
    assert "if (pop.classList.contains('hidden')) btn.click();" in block
    # Selects/inputs keep native ArrowLeft.
    assert "e.target.tagName !== 'BUTTON'" in block
    assert "closeAllPopovers();" in block and "btn.focus();" in block


def test_message_actions_and_followups_walk_with_arrows():
    block = MSG[MSG.index("node.querySelector('.msg-actions').addEventListener('keydown'"):]
    block = block[:block.index("return trigger;")]
    assert "['ArrowRight', 'ArrowLeft', 'Home', 'End'].includes(event.key)" in block
    # Menu items keep their own walk; hidden buttons are skipped.
    assert "event.target.closest?.('.msg-more-menu')" in block
    assert ".filter((el) => el.offsetParent)" in block
    follow = CHAT[CHAT.index("box.addEventListener('keydown'"):]
    follow = follow[:follow.index("box.scrollLeft = 0;")]
    assert "chips[next].focus();" in follow
    assert "scrollIntoView({ block: 'nearest', inline: 'nearest' })" in follow


def test_edit_alt_enter_newline_and_save_focus():
    block = MSG[MSG.index('ta.addEventListener("keydown"'):]
    block = block[:block.index("});", block.index("Escape"))]
    assert "e.key === \"Enter\" && e.altKey && !e.ctrlKey && !e.metaKey" in block
    assert "ta.setRangeText('\\n'" in block
    assert 'e.key === "Enter" && !e.shiftKey && !e.altKey' in block
    save = MSG[MSG.index("if (saved && editDraftKey)"):]
    save = save[:save.index("if (saved) doCancel();")]
    # FIX35-A: scoped to this chat's composer, handed over before
    # the Save controls disable (was the pinned global id, after).
    assert "composerInput?.focus({ preventScroll: true });" in save


def test_thinking_toggle_target_32px():
    block = STYLE[STYLE.index(".msg-thinking summary.msg-phase-status{"):]
    block = block[:block.index("}")]
    assert "min-height:32px;" in block
