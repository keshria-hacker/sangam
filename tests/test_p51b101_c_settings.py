"""P51B101-C: Settings search keyboard + Design honesty/typed words.

Measured at base dca1e77e6 (probe_p51b101_c_settings audit,
1280x900 + 390x844, all 12 categories + sub-groups): overflow 0,
unnamed 0, desktop targets >=40. Defects: live slider/picker
writes suppress the re-render, so Paper kept reading Current after
text size 14->17 and Reset colours stayed disabled after the first
custom colour; a typed saved-theme name was wiped and a half-typed
rename reverted by any design change, an invalid accent colour was
wiped leaving its error orphaned; search ArrowDown/Enter did
nothing; 121 segment buttons were 121 Tab stops (Appearance 300);
phone switch labels were 40x44, fieldset radio labels 43px.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
TOKENS = (FE / "js/features/settings/theme_tokens.js").read_text(encoding="utf-8")
PAGE = (FE / "js/features/settings/settings_page.js").read_text(encoding="utf-8")
SURFACES = (FE / "css/surfaces.css").read_text(encoding="utf-8")


def test_live_writes_refresh_current_marks():
    assert "function refreshCurrentMarks()" in TOKENS
    body = TOKENS.split("function refreshCurrentMarks()")[1].split(
        "function renderPresetGallery")[0]
    # Preset + saved Current and every reset disabled state refresh
    # in place, without rebuilding the control being dragged.
    assert "presetIsCurrent(preset)" in body
    assert "savedThemeIsCurrent(theme)" in body
    assert "data-tokens-reset-all" in body
    assert "data-token-reset" in body and "data-group-reset" in body
    # Every suppress-render live write calls it (accent picker,
    # tab-bar strength, token picker/range, three design sliders).
    assert TOKENS.count("refreshCurrentMarks();") == 7


def test_typed_words_survive_design_rerender():
    # Saved-theme name + half-typed rename captured before rebuild,
    # restored after; only a successful save clears the name.
    assert "const prevName = clearSavedNameOnce ? ''" in TOKENS
    assert "clearSavedNameOnce = true;" in TOKENS
    assert "if (prevName) savedEl.querySelector('[data-saved-name]').value = prevName;" in TOKENS
    assert "renameField.value = prevRename;" in TOKENS
    # Invalid accent/token values being fixed are the user's words.
    assert "accentInput.getAttribute('aria-invalid') !== 'true'" in TOKENS
    assert "const invalidTyped = new Map(" in TOKENS


def test_search_keyboard_reaches_first_result():
    body = PAGE.split("searchInput.addEventListener('keydown'")[1][:1200]
    assert "event.key !== 'ArrowDown' && event.key !== 'Enter'" in body
    assert "event.isComposing" in body
    # Enter moves focus only — it must never toggle a live switch.
    assert "first.focus();" in body
    assert "first.click()" not in body


def test_roving_tab_stops():
    # Segment groups, preset gallery, accent swatches, tab-bar
    # styles and section chips: one stop each, arrows inside.
    assert "syncRovingTabStops(group, '.sg-segment'," in TOKENS
    assert "syncRovingTabStops(host, '[data-theme-preset]'," in TOKENS
    assert "syncRovingTabStops(wrap.querySelector('.studio-accent-swatches')," in TOKENS
    assert "syncRovingTabStops(nav, '.sp-subnav-chip'," in PAGE
    assert "syncRovingTabStops" in PAGE.split("from '../../shared/utils.js'")[0]


def test_phone_tap_floor_44():
    # Switch label width too, not only height; specificity beats
    # the .tool-tab-body label{min-width:0} overflow guard.
    assert ".tool-tab-body label.switch{min-width:44px;justify-content:center;}" in SURFACES
    coarse = SURFACES.split("P51B101-C: on touch")[1][:500]
    assert 'input[type="radio"]){min-height:44px;}' in coarse
