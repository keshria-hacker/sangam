"""FIX23-UI pins: composer surfaces, one at a time, deliberate place.

Geometry proven by tests/e2e/probe_fix23_ui.py + probe_fix23b_ui.py
(real backend + Chromium, 1440/1024/768/390, internal shots only).
Measured before at 1440x900: Sources (462,483 786x300), More
(736,389 320x393) and the model menu (474,342 360x440) could all
be open stacked over the chat, and Escape closed only Sources,
stealing focus under the remaining menus; the Sources panel
appeared 141ms-3.2s after its click (three sequential fetches
before unhiding, aria-expanded still false, Escape lost, then it
popped open over later work); Mode rows ragged 54/71/88/105px;
the model menu shrank 440->196px on a no-match search, moving the
search field 244px while typing; search-clear 28x20, provider
filters 28px; budget-dialog h3 at UA 16.38px, list text 21px off
the title edge; sources/slash panels 1px inside the composer
edge. After: one surface at a time at every width, Escape focus
returns to the model button, Sources visible in 23-42ms with
loading lanes, Mode rows 54/71px, no-match menu 431px (search
moves 9px), panels on the composer edge 461/788. Phone composer
374x134 unchanged (all CSS >=641px; the JS exclusion/opening
behaviour is width-independent and geometry-neutral).
"""
import re
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
STYLE = (ROOT / "mainfiles/frontend/css/style.css").read_text(
    encoding="utf-8")
CHAT = (ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(
    encoding="utf-8")
MODELS = (ROOT / "mainfiles/frontend/js/features/models/models.js"
          ).read_text(encoding="utf-8")


def test_brace_balanced():
    clean = re.sub(r"/\*.*?\*/", "", STYLE, flags=re.S)
    assert clean.count("{") == clean.count("}")


def test_one_composer_surface_at_a_time():
    # Opening More closes Sources + model; opening Sources closes
    # More + model; opening the model menu announces so chat.js
    # closes More + Sources (models.js cannot import chat.js).
    assert "if (open) { closeNotebookSourcePicker(); " \
        "closeModelDropdown(); }" in CHAT
    assert "closeComposerMore();\n    closeModelDropdown();" in CHAT
    assert "'sangam:composer-surface-open'" in MODELS
    assert "event.detail?.surface === 'model'" in CHAT
    assert "closeModelDropdown, getModelCatalogState, modelSupportsChatTools" in CHAT  # P51B89-C


def test_sources_opens_on_click_not_after_fetches():
    # Panel unhides and aria-expanded flips before any await; the
    # three lanes load in parallel behind loading hints; closing
    # during the load bumps the sequence so a late answer cannot
    # reopen it.
    body = CHAT.split("async function openNotebookSourcePicker()")[1]
    assert body.index("panel.hidden = false;") < \
        body.index("await Promise.all")
    assert "Loading sources…" in body
    assert "notebookPickerSeq += 1;" in CHAT
    assert "if (!panel.hidden) { closeNotebookSourcePicker(); " \
        "return; }" in body


def test_popover_descriptions_two_line_rhythm():
    assert "-webkit-line-clamp:2;line-clamp:2;overflow:hidden;" \
        in STYLE


def test_model_menu_holds_height_while_searching():
    assert ".model-list{min-height:0;}" in STYLE  # refine E: menu holds height, list flexes
    assert ".model-dropdown-search .search-clear{min-width:32px;" \
        "min-height:32px;" in STYLE
    assert ".model-provider-filters button{min-height:32px;}" in STYLE


def test_budget_dialog_chosen_type_one_edge():
    assert ".chat-budget-dialog h3{font-size:var(--text-body);" in SURFACES
    assert ".chat-budget-dialog ul{margin:0;" \
        "padding-inline-start:var(--space-9);}" in SURFACES


def test_panels_share_composer_edge_and_tune_rhythm():
    assert ".nb-source-picker{left:-1px;right:-1px;" in SURFACES
    assert ".slash-menu,.trigger-menu{left:-1px;}" in SURFACES
    assert ".composer-more .composer-popover select{" \
        "min-height:36px;}" in STYLE
