"""FIX22-UI pins: chat-tool dialogs premium placement, nothing random.

Geometry proven by tests/e2e/probe_fix22_ui.py (real backend +
Chromium, 1440/1024/768/390, internal shots only). Measured
before at 1440px: Chat instructions textarea 76px wide, fieldsets
as 198/109px columns, Cancel 82x147, Save 111x155 (the shared
.file-preview-dialog button-row form rule squeezed every
field-bearing dialog); history-filter fields in a 310px column at
the right edge with 192px empty on the left; Find in chat label +
214x30 UA-type input + stray "Show" on one ragged line; compare
select 42x31; branch row 25px/12px. After: one deliberate column,
fields 502px on the title edge, 40px fields/buttons, Cancel
82x40 + Save 145x40 in one row. Phone composer 374x134 unchanged
(dialogs were broken on phones too, so the fix is not
desktop-guarded; no composer rule touched).
"""
import re
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
STYLE = (ROOT / "mainfiles/frontend/css/style.css").read_text(
    encoding="utf-8")
BLOCK = STYLE


def test_brace_balanced():
    clean = re.sub(r"/\*.*?\*/", "", STYLE, flags=re.S)
    assert clean.count("{") == clean.count("}")


def test_field_dialogs_one_deliberate_column():
    # The button-row form rule no longer squeezes field dialogs.
    assert ".file-preview-dialog:is(.chat-history-filter-dialog," \
        ".chat-instructions-dialog) form:not([hidden]){display:grid; " \
        "justify-content:stretch;" in SURFACES
    # Labels above fields; checkbox label stays inline.
    assert ".chat-instructions-dialog " \
        "label:not(:has(>input[type=\"checkbox\"]))," in SURFACES
    assert ".chat-find-dialog label{display:grid;" in SURFACES
    assert ".chat-instructions-dialog [data-chat-memory] label{" \
        "display:flex;" in SURFACES


def test_fields_full_width_chosen_type_40px():
    assert ".chat-instructions-dialog " \
        ":is(textarea,select,input[type=\"number\"])," in BLOCK
    assert ".chat-find-dialog :is(input[type=\"search\"],select)," in BLOCK
    assert "width:100%; box-sizing:border-box; min-height:40px;" in SURFACES
    assert "font-size:var(--text-sm);" in BLOCK
    assert ".chat-instructions-dialog textarea{min-height:112px;" in SURFACES
    assert "fieldset{min-inline-size:0;margin-inline:0;" in SURFACES


def test_find_dialog_grid_and_result_rows():
    # [open] guard: a bare display:grid would defeat the UA
    # dialog:not([open]){display:none} rule.
    assert ".chat-find-dialog[open]{display:grid;" in SURFACES
    assert "padding-inline-start:0; list-style:none;" in SURFACES
    assert ".chat-find-dialog li button{width:100%; min-height:40px;" \
        in SURFACES


def test_branch_and_compare_rows():
    assert ".chat-branch-row{min-height:40px;" in BLOCK
    assert ".chat-compare-controls select{width:min(320px,70vw); " \
        "min-height:40px;" in SURFACES
