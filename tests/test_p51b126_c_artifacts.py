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

from tests.workspace_browser import mount, shell

ROOT = Path(__file__).resolve().parents[1]
TABS = (ROOT / "mainfiles/frontend/js/features/tabs/tabs.js").read_text(
    encoding="utf-8")
MD = (ROOT / "mainfiles/frontend/js/shared/markdown.js").read_text(
    encoding="utf-8")
MV = (ROOT / "mainfiles/frontend/js/features/chat/message_view.js").read_text(
    encoding="utf-8")
DESIGN = (ROOT / "DESIGN.md").read_text(encoding="utf-8")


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


def test_pointercancel_reverts_and_sheet_recovers_focus():
    assert "cancelled drag reverts" in DESIGN
    assert "PageUp/PageDown resize by 10" in DESIGN
    assert "shrinking to the phone sheet lands focus" in DESIGN
    with shell(1280, 900) as page:
        mount(page)
        page.evaluate("""async () => {
            const tabs = await import('/js/features/tabs/tabs.js');
            tabs.openArtifactBesideChat('art-123456789abc');
        }""")
        divider = page.locator('#panelDivider')
        assert divider.is_visible()
        divider.press('Enter')
        divider.press('PageUp')
        assert divider.get_attribute('aria-valuenow') == '60'
        divider.dispatch_event('pointerdown', {'pointerId': 1})
        divider.dispatch_event('pointermove', {'clientX': 0})
        assert divider.get_attribute('aria-valuenow') != '60'
        divider.dispatch_event('pointercancel')
        assert divider.get_attribute('aria-valuenow') == '60'
        divider.press('PageDown')
        assert divider.get_attribute('aria-valuenow') == '50'
        # CSS can run before the matchMedia listener. Repeated crossings
        # exercise both orderings while the keyboard is on the divider.
        for _ in range(5):
            divider.focus()
            page.set_viewport_size({'width': 390, 'height': 844})
            divider.wait_for(state='hidden')
            page.wait_for_function("document.activeElement.closest('.tool-tab-body')")
            page.set_viewport_size({'width': 1280, 'height': 900})
            divider.wait_for(state='visible')
