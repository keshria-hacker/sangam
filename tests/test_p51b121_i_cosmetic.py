"""P51B121-I cosmetic round 2 fixes: measured defects, CSS pins.

Probe: tests/e2e/probe_p51b121_i_cosmetic.py (both sizes; sheets,
document editor, automations, workflow builder, calendar, notes,
files, image/media, code, dialog/toast/menu).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
SURF = (ROOT / "mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8")
INDEX = (ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")


def test_required_mark_stays_on_label_line():
    # Flex-column labels made the required "*" its own row under
    # Title/Starts/Ends in the calendar form (label 84/88px tall).
    assert (".calendar-editor label,.email-editor label,.spec-form label,\n"
            ".lib-form label{flex-direction:row;flex-wrap:wrap;"
            "align-items:center;}") in SURF
    assert '):not([type="checkbox"]):not([type="color"]){flex:1 1 100%;' in SURF


def test_sheet_more_tools_label_not_squeezed():
    # Summary flex squeezed "More tools" word-by-word beside its hint.
    assert ".sheet-more-tools > summary{display:block;}" in SURF
    assert ".sheet-more-tools > summary .settings-hint{margin-left:var(--space-3);}" in SURF


def test_sheet_undo_not_alone_at_phone_right_edge():
    assert "@media (max-width:760px){.sheet-undo{margin-left:0;}}" in SURF
    # Desktop right-aligned Undo stays.
    assert ".sheet-undo{margin-left:auto;}" in SURF


def test_workflow_node_heading_hint_has_gap():
    assert ".wf-canvas-editor h4 .settings-hint{margin-left:var(--space-3);}" in SURF


def test_no_ai_slop_and_current_logo_only():
    lowered = (CSS + SURF).lower()
    assert "purple" not in lowered
    assert "backdrop-filter" not in lowered
    assert 'href="assets/logo.png"' in INDEX
    assert (ROOT / "mainfiles/frontend/assets/logo.png").is_file()
