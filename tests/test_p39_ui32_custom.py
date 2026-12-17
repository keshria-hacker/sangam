"""P39-UI32-CUSTOM pins: Email/Calendar honesty + customization depth.

UI round 32 carries Email and Calendar deep (rounds 17-31 did not):
typed words silently discarded by opening/cancelling an editor, words
typed while saving wiped by the success close, a stale saved draft
sent while newer unsaved edits sat in the editor, failed list loads
wiping or silently keeping stale lists, unsequenced draft/subscription
loads, and sibling actions racing. Behaviour is proven by the Chromium
probe in the batch record; these pins stop regression. Both modules
are lazy, so first-load holds.

Customization closes recorded remaining-fixed gaps from the Phase 38
audit where sensible: the "+" picker Start-here order/choice and
per-user hidden features (deferred in P38-CUSTOMIZE), saved themes
capturing the tab-bar look (P38-TABBAR leftover), letter spacing, and
exact chat column width. Literal 100% customizable is still not
claimed; the batch record carries the honest remaining-fixed list.
Failing-first: none of these keys/strings exist on the base.
"""
from __future__ import annotations

import json
import re
import subprocess
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (FE / rel).read_text(encoding="utf-8")


SCHEMA_JS = _read("js/shared/settings_schema.js")
DEFAULT_START = ["create.documents", "work.automations", "work.email",
                 "work.calendar", "create.image", "knowledge.files"]


def _schema_entry(key: str) -> str:
    m = re.search(r"\{ key: '" + key + r"'.*?\},\n", SCHEMA_JS, re.S)
    assert m, f"setting {key} missing from settings_schema.js"
    return m.group(0)


# ------------------------------------------------------------------ Email

def test_email_typed_words_never_silently_discarded():
    s = _read("js/features/email/email.js")
    # Opening Compose/Edit/Reply/Copy or cancelling replaced whatever
    # was typed in the draft editor (and the connect form) silently.
    assert "Discard your unsaved draft changes" in s
    assert "confirmDiscardEditor" in s
    assert "Discard the account details you typed" in s
    # Words typed while a save was in flight were wiped by the
    # success close; they now stay, named as unsaved.
    assert "typed while saving" in s
    # Sending from the list while the editor held newer unsaved edits
    # sent the older saved words without a word.
    assert "older saved words" in s


def test_email_loads_tell_the_truth():
    s = _read("js/features/email/email.js")
    # A failed message/draft load after the first paint was an
    # unhandled rejection or wiped the list; the shown list now
    # stays, labelled, with a retry in place.
    assert "data-email-list-status" in s
    assert "data-email-drafts-status" in s
    assert "may be out of date" in s
    # Draft loads were unsequenced: a slow earlier search could
    # overwrite a newer one; show-more could double-fire.
    assert "draftSeq" in s
    assert "loadingDrafts" in s
    # Server search wiped the typed query (and anything typed while
    # it ran); account/folder switches left the old message in the
    # reader, still reply-able.
    assert "state.selected = null" in s
    assert "$('[data-email-q]').value = ''" not in s


# --------------------------------------------------------------- Calendar

def test_calendar_typed_words_never_silently_discarded():
    s = _read("js/features/calendar/calendar.js")
    assert "Discard your unsaved event changes" in s
    assert "confirmDiscardEditor" in s
    assert "typed while saving" in s
    # Save/skip/duplicate/delete each guarded only themselves.
    assert "setEditorBusy" in s


def test_calendar_loads_tell_the_truth():
    s = _read("js/features/calendar/calendar.js")
    # Window loads were unsequenced (slow earlier month overwrote the
    # newer one) and a failure wiped the grid to a dead end.
    assert "loadSeq" in s
    assert "data-cal-status" in s
    assert "may be out of date" in s
    # Clearing search did not stop an in-flight search landing after
    # the clear; a failed search wiped the previous results.
    assert "searchSeq += 1" in s
    assert "data-cal-search-status" in s
    # Subscribe reset wiped words typed while it ran; import could
    # double-fire; subscription failure wiped the list.
    assert "typed while subscribing" in s
    assert "importing" in s
    assert "data-cal-sub-status" in s
    # Chip opens raced: a slow earlier event could replace the
    # editor for the event clicked last.
    assert "chipSeq" in s


# ----------------------------------------------------------- customization

def test_picker_settings_in_schema_with_defaults():
    start = _schema_entry("pickerStartHere")
    assert "type: 'string'" in start
    for fid in DEFAULT_START:
        assert fid in start
    hidden = _schema_entry("pickerHiddenFeatures")
    assert "type: 'string'" in hidden and "default: '[]'" in hidden
    # Friendly editor only: no raw-JSON schema row for either key.
    friendly = SCHEMA_JS.split("FRIENDLY_EDITOR_ONLY_KEYS")[1]
    assert "'pickerStartHere'" in friendly
    assert "'pickerHiddenFeatures'" in friendly
    letter = _schema_entry("letterSpacing")
    assert "type: 'select'" in letter
    for opt in ("normal", "wide", "wider"):
        assert f"v: '{opt}'" in letter
    width = _schema_entry("chatColumnWidth")
    assert "type: 'number'" in width and "default: 0" in width
    assert "min: 0, max: 1600" in width


def test_backend_mirrors_picker_and_plain_settings():
    from backend.schema_migration import migrate_settings, validate_setting_value

    assert validate_setting_value("pickerStartHere", json.dumps(DEFAULT_START))
    assert validate_setting_value("pickerStartHere", "[]")
    assert not validate_setting_value("pickerStartHere", "not json")
    assert not validate_setting_value("pickerStartHere", '["work.email", 3]')
    assert not validate_setting_value(
        "pickerStartHere", '["work.email", "work.email"]')
    assert not validate_setting_value("pickerHiddenFeatures", '["BAD ID!"]')
    assert validate_setting_value("letterSpacing", "wide")
    assert not validate_setting_value("letterSpacing", "huge")
    assert validate_setting_value("chatColumnWidth", 900)
    assert not validate_setting_value("chatColumnWidth", 2000)
    migrated, report = migrate_settings(
        {"pickerStartHere": "junk", "letterSpacing": "huge"})
    assert json.loads(migrated["pickerStartHere"]) == DEFAULT_START
    assert migrated["letterSpacing"] == "normal"
    assert set(report["reset_keys"]) == {"pickerStartHere", "letterSpacing"}


def test_picker_honours_start_here_and_hidden():
    s = _read("js/features/tabs/tabs.js")
    assert "pickerStartHere" in s and "pickerHiddenFeatures" in s
    # Hidden features leave the picker (groups, Start here, page
    # names) but stay reachable elsewhere; the menu says where to
    # change it instead of leaving a dead end.
    assert "data-picker-customise" in s
    assert "showToolSection('settings', 'personalization')" in s
    personal = _read("js/features/settings/personalization_section.js")
    assert "Your + menu" in personal
    assert "data-p-picker" in personal
    assert "Ctrl+P" in personal


def test_letter_spacing_and_exact_chat_width_apply_live():
    appearance = _read("js/features/settings/appearance.js")
    assert "chatColumnWidth" in appearance
    assert "--chat-column-width" in appearance
    css = _read("css/style.css")
    assert 'body[data-pref-letter-spacing="wide"]' in css
    assert 'body[data-pref-letter-spacing="wider"]' in css


def test_saved_themes_capture_tab_bar_look():
    saved = _read("js/shared/saved_themes.js")
    assert "tabBar" in saved and "TAB_BAR_STYLES" in saved
    studio = _read("js/features/settings/theme_tokens.js")
    # Capture on save, restore on apply, carry on duplicate; a theme
    # without the field leaves the current tab bar untouched.
    assert studio.count("tabBar") >= 3
    assert "theme.tabBar !== undefined" in studio
    from backend.schema_migration import validate_saved_themes

    base = {"version": 1, "themes": [{
        "id": "t1", "name": "Mine", "theme": "light", "tokens": {},
        "tabBar": {"style": "tint", "opacity": 0.5}}]}
    assert validate_saved_themes(json.dumps(base))
    bad = json.loads(json.dumps(base))
    bad["themes"][0]["tabBar"] = {"style": "glow", "opacity": 0.5}
    assert not validate_saved_themes(json.dumps(bad))
    bad2 = json.loads(json.dumps(base))
    bad2["themes"][0]["tabBar"] = {"style": "solid", "opacity": 2}
    assert not validate_saved_themes(json.dumps(bad2))
    # Old themes without the field stay valid.
    del base["themes"][0]["tabBar"]
    assert validate_saved_themes(json.dumps(base))


def test_saved_theme_tab_bar_js_round_trip():
    script = textwrap.dedent("""
        import { validateSavedThemes, themeExportObject, parseThemeImport }
          from './mainfiles/frontend/js/shared/saved_themes.js';
        const store = { version: 1, themes: [{ id: 't1', name: 'Mine',
          theme: 'light', tokens: {},
          tabBar: { style: 'tint', opacity: 0.5 } }] };
        const checked = validateSavedThemes(store);
        if (!checked.ok) throw new Error(checked.error);
        const exported = themeExportObject(checked.store.themes[0]);
        const back = parseThemeImport(JSON.stringify(exported));
        if (!back.ok) throw new Error(back.error);
        if (back.theme.tabBar.style !== 'tint'
            || back.theme.tabBar.opacity !== 0.5) {
          throw new Error('tabBar lost in export/import');
        }
        const bad = validateSavedThemes({ version: 1, themes: [{
          id: 't2', name: 'Bad', theme: 'light', tokens: {},
          tabBar: { style: 'solid', opacity: 7 } }] });
        if (bad.ok) throw new Error('out-of-range opacity accepted');
        console.log('ok');
    """)
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        check=False, cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert "ok" in proc.stdout
