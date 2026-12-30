"""P51B120-I cosmetic fixes: measured defects, CSS pins.

Probe: tests/e2e/probe_p51b120_i_cosmetic.py (42/42, both sizes).
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
SURF = (ROOT / "mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8")
INDEX = (ROOT / "mainfiles/frontend/index.html").read_text(encoding="utf-8")


def test_document_title_not_squeezed_in_split_panel():
    # Was flex:1 (basis 0): 44px wide in the desktop split panel,
    # long title showed as "Cc". Basis wraps it to its own row.
    assert ".create-ed-title{flex:1 1 12rem; min-width:0;" in SURF


def test_doc_tools_labels_never_shrink_under_select():
    # Page-size select painted 23px over the "Margins" label on
    # phones; labels keep max-content and selects are word-sized.
    assert "flex:none; min-width:max-content;" in SURF
    assert ".create-ed-tools select{width:6rem;min-width:0}" in SURF


def test_model_name_ellipsizes_instead_of_painting_over():
    assert ".model-selector{position:relative; min-width:0;}" in CSS
    assert "overflow:hidden; text-overflow:ellipsis; white-space:nowrap;" in CSS
    # The 9.5rem reserve is capped to its slot in split view.
    assert ("@media (min-width:641px){\n"
            ".composer-controls .model-selector-btn"
            "{min-width:min(9.5rem,100%)}}") in CSS


def test_two_tabs_only_label_stays_whole_on_phones():
    # Chat is pinned outside .tab-list, so one list child = two
    # tabs total and free strip space: "Documents", not "Docu...".
    assert ".tab-list:has(>:only-child) .tab{max-width:44vw;}" in CSS
    # The many-tabs cap stays.
    assert ".tab{max-width:34vw;" in CSS


def test_no_ai_slop_and_current_logo_only():
    lowered = CSS.lower()
    assert "purple" not in lowered
    assert "backdrop-filter" not in lowered
    assert 'href="assets/logo.png"' in INDEX
    assert INDEX.count('src="assets/logo.png"') >= 4
    assert (ROOT / "mainfiles/frontend/assets/logo.png").is_file()
