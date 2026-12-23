"""P51B110-C pins: settings typed words kept, row label truth,
profile save actually saves."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / "mainfiles/frontend/js/features/settings/settings_page.js").read_text(encoding="utf-8")
PREF = (ROOT / "mainfiles/frontend/js/features/settings/preferences_section.js").read_text(encoding="utf-8")
TOAST = (ROOT / "mainfiles/frontend/js/shared/toast.js").read_text(encoding="utf-8")


def test_custom_section_typed_words_retained():
    assert "function wireHostDraft(host)" in PAGE
    assert "hostUnsaved(host)" in PAGE
    assert "wireHostDraft(host);" in PAGE
    assert "snapshotHost(host)" in PAGE
    assert "sangam:toast" in PAGE and "sangam:toast" in TOAST


def test_row_label_is_real_label_with_changed_note():
    assert "document.createElement('label')" in PAGE
    assert "label.htmlFor = `sp-field-${def.key}`" in PAGE
    assert "(changed from default)" in PAGE
    assert "el.setAttribute('role', 'group')" in PAGE


def test_profile_save_sends_json_and_captures_button():
    assert "apiPut('/user/profile'" in PREF
    assert "apiFetch('/user/profile', {\n        method: 'PUT'" not in PREF
    # ev.currentTarget is null after the first await; async handlers
    # capture the button first (only the sync retry may use it raw).
    assert PREF.count("const btn = ev.currentTarget;") >= 4
    assert "finally { ev.currentTarget.disabled" not in PREF
