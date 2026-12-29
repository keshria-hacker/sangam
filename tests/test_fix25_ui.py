"""FIX25-UI pins: model selected visible, rename/search fields,
scroll-bottom axis, hover preview manners.

Geometry proven by tests/e2e/probe_fix25_ui.py + probe_fix25b/c/d
(before) and probe_fix25e_ui.py (after) — real backend + Chromium,
1440/1024/768/720/390, internal shots only. Measured before at
1440x900: model menu opened with the selected model clipped to a
sliver below the fold (row 764-810, menu ends 782); rename field
173x21 at 12px in a 36px row; Search-chats input 28px inside its
40px field, model search 29px; scroll-to-latest centred x860 vs
composer axis x855; hover preview fired instantly on every row,
repeated fitting titles with a raw model id, and stayed over the
context menu. After: selected row 729-775 inside the menu (list
scrolled 38px; 1024: 597-643, scrolled 132px); rename 32px/13px,
row still 36px; search input 34px in the 40px field, model search
36px; scroll button centre 855 = composer centre; preview only
after 600ms, only for cut-off titles/tags, plain model name,
never over menu/rename. Contrast audit clean light+dark; phone
composer 374x134 unchanged (CSS >=641px; JS width-independent
and geometry-neutral on phones).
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


def test_model_menu_opens_with_selected_visible():
    # The check on the current model was below the fold on open.
    assert "querySelector('.model-option.selected')" in MODELS
    assert "list.scrollTop += row.bottom - lane.bottom + 6;" in MODELS
    assert "list.scrollTop -= lane.top - row.top + 6;" in MODELS


def test_rename_field_on_row_rhythm():
    assert ".chat-item:has(.chat-rename-input){padding-block:var(--space-1);}" in STYLE  # P51B89-C: 2px tokenised
    assert ".chat-item .chat-rename-input{flex:none;width:100%;height:32px;" in STYLE  # P51B89-C


def test_search_inputs_fill_their_field():
    assert ".sidebar-search input{align-self:stretch;}" in STYLE
    assert ".model-dropdown-search input{min-height:36px;}" in STYLE


def test_scroll_bottom_on_composer_axis():
    assert ".scroll-bottom-btn{left:calc(50% - 5px);}" in SURFACES


def test_hover_preview_manners():
    # Delayed, only when the title is cut off or tagged, plain
    # model name, never over the context menu or rename field.
    assert "hoverPreviewTimer = setTimeout(" in CHAT
    assert "titleEl.scrollWidth > titleEl.clientWidth + 1" in CHAT
    assert "if (!truncated && !chat.key_topics?.length) return;" in CHAT
    assert "getModels().find((m) => m.id === chat.model)?.name" in CHAT
    assert "document.querySelector('.chat-context-menu.show')" in CHAT
    assert "Model: ${chat.model}" not in CHAT
