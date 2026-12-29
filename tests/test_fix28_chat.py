"""FIX28-A pins: slash/trigger active row visible, menu arrows,
conditional fades, Alt+Enter newline, format-bar Escape.

Geometry proven by tests/e2e/probe_fix28_chat.py +
probe_fix28b_chat.py (before) and probe_fix28c_chat.py (after) —
real backend + Chromium, 1440/1280x480/390, internal shots only.
Measured before at 1440x900: 12 ArrowDowns in the slash menu left
the active row at y1042-1089 under a menu ending at 783
(scrollTop 0); Home/End/Page* moved the caret, not the highlight;
arrows on the composer More pill, the message More trigger and
the model pill were dead (Tab reached More rows only after
Format and Send); model-list / Mode / Tune / follow-up fades were
unconditional (last row/chip faded at scroll end, "No models
match" faded in a 300/300 list); the More sheet scrolled in
short windows (336 of 391px at 1280x480) with no cue; Alt+Enter
sent the half-written message; Escape inside the format toolbar
left it open. Phone composer 374x134 before and after.
"""
import gzip
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
STYLE = (FE / "css/style.css").read_text(encoding="utf-8")
CHAT = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
MSG = (FE / "js/features/chat/message_view.js").read_text(encoding="utf-8")
SLASH = (FE / "js/features/composer/slash.js").read_text(encoding="utf-8")
TRIG = (FE / "js/features/composer/triggers.js").read_text(encoding="utf-8")
POP = (FE / "js/features/composer/popovers.js").read_text(encoding="utf-8")
FMT = (FE / "js/features/composer/format_toolbar.js").read_text(encoding="utf-8")
MODELS = (FE / "js/features/models/models.js").read_text(encoding="utf-8")


def test_brace_balanced():
    clean = re.sub(r"/\*.*?\*/", "", STYLE, flags=re.S)
    assert clean.count("{") == clean.count("}")


def test_slash_trigger_active_row_scrolls_into_view():
    assert "menu.querySelector('.slash-item.active')?.scrollIntoView({ block: 'nearest' });" in TRIG
    assert "if (scroll) next?.scrollIntoView({ block: 'nearest' });" in SLASH
    for src in (SLASH, TRIG):
        # Alt+Enter is a newline, never a menu pick.
        # FIX39-A strengthened it: only plain keys drive menus.
        assert "if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;" in src
    assert "['Home', 'End', 'PageDown', 'PageUp'].includes(e.key)" in SLASH


def test_more_and_message_menu_arrows_enter_and_walk():
    assert "const walkMore = (event, fromTrigger) => {" in CHAT
    assert "if (more.hidden) setMoreOpen(true);" in CHAT
    # Drill-in sheets keep their own keys.
    assert "more.querySelector('.composer-popover:not(.hidden)')" in CHAT
    block = MSG[MSG.index("trigger.addEventListener('keydown'"):]
    block = block[:block.index("menu.addEventListener('click', dismiss);")]
    assert "if (menu.classList.contains('hidden')) setOpen(true);" in block
    assert "(event.key === 'ArrowDown' ? items[0] : items.at(-1))?.focus();" \
        in block


def test_model_pill_arrows_open_menu():
    block = MODELS[MODELS.index("elements.modelSelectorBtn?.addEventListener('keydown'"):]
    assert "openModelDropdown()" in block[:300]


def test_fades_only_while_more_beyond_edge():
    # Model list, Mode/Tune sheets, More sheet, follow-up row.
    assert "const syncListFade = (list) =>" in MODELS
    assert "const syncFade = (pop) =>" in POP
    assert "const syncMoreFade = () =>" in CHAT
    assert "box.classList.toggle('menu-more-right'," in CHAT
    for src in (MODELS, POP, CHAT):
        assert "syncScrollFade(" in src or "scrollWidth - " in src
    # RAU-E re-pin: the fade block's comment was renamed
    # "FIX28-A/PPT10" when the PPT10 top-fade fix landed;
    # the rules below are unchanged in eager style.css.
    tail = STYLE[STYLE.index("/* FIX28-A/PPT10:"):]
    assert ".menu-more-below{mask-image" in tail
    assert ".chat-followups.menu-more-right{" in tail


def test_alt_enter_inserts_newline_never_sends():
    assert "if (e.altKey && !e.ctrlKey && !e.metaKey) {" in CHAT
    # FIX36-A: same newline, now an undoable edit (setRangeText
    # recorded no undo step).
    assert "replaceTextareaRange(e.target, e.target.selectionStart," in CHAT
    assert "const sends = !e.altKey && (e.ctrlKey || e.metaKey" in CHAT


def test_format_toolbar_escape_closes_and_refocuses():
    block = FMT[FMT.index("bar.addEventListener('keydown'"):]
    block = block[:block.index("composer.addEventListener('sangam:toggle-format-bar'")]
    assert "event.key !== 'Escape' || bar.hidden" in block
    assert "setOpen(false);" in block
    assert "textarea.focus();" in block


def test_first_load_measured_for_seam():
    # Budget 455,000 unchanged; merged FIX27 seam pin 454,505 left
    # 495 B headroom, less than this round's keyboard/fade fixes
    # (+~1.5 KB gz). Measured here so the seam can raise the pin
    # or offset it — not silently claimed under budget.
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    assert source_gz < 456_500, source_gz
