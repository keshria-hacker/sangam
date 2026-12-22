"""P51B126-C: artifacts panel resize/close focus + code plain words.

Measured at base 5ae14d9fd (1280x900 + 390x844): pointercancel
mid-drag jumped the panel 57% -> 70% and saved it, shrinking past
the wide breakpoint with the divider focused dropped focus to
<body> (Tab stayed there), divider PageUp/PageDown did nothing,
Copy failed named no next step, and a silent Run said "(no output)".
Analyze slash words, Copy exact, Run error plain, panel/tab truth
and the 70%-panel code toolbar were clean.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TABS = (ROOT / "mainfiles/frontend/js/features/tabs/tabs.js").read_text(
    encoding="utf-8")
MD = (ROOT / "mainfiles/frontend/js/shared/markdown.js").read_text(
    encoding="utf-8")
MV = (ROOT / "mainfiles/frontend/js/features/chat/message_view.js").read_text(
    encoding="utf-8")
DESIGN = (ROOT / "DESIGN.md").read_text(encoding="utf-8")
PROBE = (ROOT / "tests/e2e/probe_p51b126_c_artifacts.py").read_text(
    encoding="utf-8")


def test_pointercancel_reverts_to_drag_start_never_saves():
    assert "const startShare = panelShare();" in TABS
    assert "const cancel = () => { end(); apply(startShare, false); };" in TABS
    assert "document.addEventListener('pointercancel', cancel);" in TABS
    assert "document.removeEventListener('pointercancel', cancel);" in TABS
    assert "document.addEventListener('pointercancel', up);" not in TABS


def test_sheet_rescues_divider_focus_into_panel():
    assert "document.activeElement === divider" in TABS
    assert "panelFor(besideTabId)?.focus()" in TABS


def test_divider_page_keys_resize_by_ten():
    assert "event.key === 'PageUp') apply(panelShare() + 10, true)" in TABS
    assert "event.key === 'PageDown') apply(panelShare() - 10, true)" in TABS


def test_copy_failed_names_next_step_and_restores():
    assert "'Copy failed — select the code and copy it manually'" in MD
    assert "copyBtn.title = 'Copy code';" in MD


def test_silent_run_says_it_plainly():
    assert "'It ran, but printed nothing.'" in MV
    assert "'(no output)'" not in MV


def test_analyze_plain_words_stay():
    slash = (ROOT / "mainfiles/frontend/js/features/composer/slash.js").read_text(
        encoding="utf-8")
    assert "Look closely at the facts, the reasons, and what is still unsure" in slash
    assert "evidence" not in slash.split("analyze")[1].split("\n")[0]


def test_design_and_probe_record_lane():
    assert "P51B126-C" in DESIGN
    assert "pointercancel reverts" in PROBE
    assert "390" in PROBE and "1280" in PROBE
