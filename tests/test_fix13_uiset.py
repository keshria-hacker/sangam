"""FIX13-UISET pins: Settings/Profile placement, grouping, search, save.

Reference standard studied (patterns, no branding copied): settings
pages in the Claude/ChatGPT class and published settings-UX specs —
nav rail 220-260px, content column <=720px, rows 56-64px with 16px
vertical padding, label 14px/20px, helper 13-14px muted, controls
right-aligned >=24px from the text block, one control column edge,
group by user intent (not storage), search matching synonyms
("dark mode" -> Theme), destructive actions isolated, explicit
save state (Saving/Saved/Not saved + Retry), no duplicated editors.

Before (measured at d51b414f): 181 settings, 170 schema rows;
Chat 63 + Appearance 36 rows in one ungrouped scroll each; 21
visible settings browse-unreachable (General/Models sub-nav groups
listed almost no schema keys — search-only); 16 settings edited in
two places (language/reply, profile fields, default/pinned models
incl. a raw-JSON pinned row, 9 retrieval rows beside Search
tuning); control widths ragged by type (select >=160 auto, text
>=200, number 100, switch 40 — no shared edge); label 13px,
helper 12px tertiary, text->control gap 16px, content ~826px;
save-status row collapsed when empty (layout shift on every
save); empty/out-of-range numbers and broken JSON saved silently;
search in schema order, no synonyms ("dark mode" missed Theme,
"wifi" hit "language" by substring); profile had no avatar
preview, no password confirm, up to 40 pinned checkboxes unbounded.

After: 154 schema rows + 27 friendly-editor-only keys (one control
per setting). P51B84-SETTINGS (owner: duplicates confuse) extended
this to 83 rows + 98 friendly-editor-only keys — Design your
Sangam, Voice, Make Sangam yours and Automatic model choice are
the one editors for their keys; every visible key has a browse home; Chat 62 rows in
7 named groups, Appearance 36 in 6; fixed 264px control column +
reserved Reset slot (desktop; mobile untouched); label 14/20,
helper 13px secondary, gap 24px, page max 1000px (content ~720);
save row reserves 36px; refused values toast + aria-invalid;
ranked synonym search; profile identity header with live avatar
preview, password typed twice, pinned models bounded + counted.
"""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
SCHEMA = (FE / "js/shared/settings_schema.js").read_text(encoding="utf-8")
PAGE = (FE / "js/features/settings/settings_page.js").read_text(encoding="utf-8")
PREFS = (FE / "js/features/settings/preferences_section.js").read_text(encoding="utf-8")
LANG = (FE / "js/features/settings/language_section.js").read_text(encoding="utf-8")
# FIX13 seam: surface styles ship in css/surfaces.css (async);
# read shipped CSS in cascade order.
CSS = ((FE / "css/style.css").read_text(encoding="utf-8")
       + (FE / "css/surfaces.css").read_text(encoding="utf-8"))


def _node(expr):
    out = subprocess.run(
        ["node", "--input-type=module", "-e", expr],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
        check=False)
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


def test_one_control_per_setting_no_duplicate_rows():
    for key in ("language", "replyLanguage", "displayName", "profileBio",
                "profileAvatar", "defaultModel", "pinnedModels",
                "retrievalTopK", "ragTemplate", "chunkSize"):
        assert f"'{key}'" in SCHEMA.split(
            "export const FRIENDLY_EDITOR_ONLY_KEYS")[1]
    assert _node(
        "import {SETTINGS_SCHEMA as S,FRIENDLY_EDITOR_ONLY_KEYS as F} "
        "from './mainfiles/frontend/js/shared/settings_schema.js';"
        "console.log(S.length, F.size, S.filter(s=>!F.has(s.key)).length)"
    ) == "182 105 77"  # Suite X re-pin: one setting added since  # P51B85-C: +7 friendly (artwork address/blur, context efficiency)


def test_every_visible_setting_has_a_browse_home():
    # General/Models render only their groups' schemaKeys; the rest
    # render every visible row. Union must cover all visible keys
    # in the grouped categories.
    grouped_keys = set()
    for block in re.findall(r"schemaKeys: \[([^\]]+)\]", PAGE):
        grouped_keys.update(re.findall(r"'([A-Za-z_]+)'", block))
    out = _node(
        "import {SETTINGS_SCHEMA as S,FRIENDLY_EDITOR_ONLY_KEYS as F} "
        "from './mainfiles/frontend/js/shared/settings_schema.js';"
        "console.log(S.filter(s=>!F.has(s.key)&&"
        "['general','models'].includes(s.category)).map(s=>s.key).join(' '))")
    missing = [k for k in out.split() if k not in grouped_keys]
    assert missing == [], f"browse-unreachable settings: {missing}"


def test_long_categories_grouped_every_key_placed():
    groups = PAGE.split("const ROW_GROUPS")[1].split("REF-5")[0]
    out = _node(
        "import {SETTINGS_SCHEMA as S,FRIENDLY_EDITOR_ONLY_KEYS as F} "
        "from './mainfiles/frontend/js/shared/settings_schema.js';"
        "console.log(S.filter(s=>!F.has(s.key)&&"
        "['chat','appearance'].includes(s.category)).map(s=>s.key).join(' '))")
    ungrouped = [k for k in out.split() if f"'{k}'" not in groups]
    assert ungrouped == [], f"ungrouped rows: {ungrouped}"
    assert "sp-row-group" in PAGE and ".sp-row-group{" in CSS


def test_search_synonyms_ranked_word_boundary():
    out = _node(
        "import {searchSettings} from "
        "'./mainfiles/frontend/js/shared/settings_schema.js';"
        "for (const q of ['dark mode','wifi','bigger text','theme']) "
        "console.log(q, searchSettings(q)[0]?.key)")
    assert "dark mode theme" in out
    assert "wifi LAN_ENABLED" in out
    assert "bigger text fontSize" in out
    assert "theme theme" in out


def test_refused_values_are_loud_not_silent():
    assert "rejectValue" in PAGE
    assert "aria-invalid" in PAGE
    assert "Enter a number from" in PAGE
    assert "not valid JSON" in PAGE
    # empty number must not become 0
    assert "el.value.trim() === ''" in PAGE


def test_control_column_one_edge_desktop_mobile_untouched():
    assert "grid-template-columns:264px auto" in CSS
    assert "@media (min-width:761px)" in CSS
    assert ".sp-setting-right>.switch{width:auto;}" in CSS
    # typography/rhythm specs
    assert "max-width:1000px" in CSS
    assert "gap:var(--space-6) var(--space-12)" in CSS  # 24px text->control
    # P51B88-C: 20px tokenised to --space-10 in P51B87-C (computed 20px, probe-verified).
    assert "font-size:var(--text-body); line-height:var(--space-10)" in CSS
    assert "max-width:56ch" in CSS


def test_save_status_no_layout_shift_and_danger_isolated():
    assert ".sp-save-row{" in CSS and "min-height:36px" in CSS
    assert ".sp-save-row p:empty{visibility:hidden;}" in CSS
    assert ".sp-danger{color:var(--danger);margin-left:var(--space-8);}" in CSS
    assert "spSearchClear" in PAGE  # clear-search affordance


def test_profile_hierarchy_preview_confirm_bounded_pins():
    assert "sp-profile-head" in PREFS and "data-avatar-preview" in PREFS
    assert "data-pw-confirm" in PREFS
    assert "do not match" in PREFS
    assert "sp-pinned-models" in PREFS and "data-pinned-count" in PREFS
    assert ".sp-pinned-models{" in CSS and "max-height:264px" in CSS
    assert "sp-subhead" in PREFS


def test_language_reply_editor_carries_every_choice():
    assert "SETTINGS_SCHEMA.find" in LANG
    assert "replyLanguage" in LANG
    # the old two-option select that misdisplayed a specific language
    assert "['auto', 'follow'].includes(currentReply)" not in LANG


def test_plain_language_labels():
    for jargon in ("label: 'Default max tokens'", 'label: "Retrieval TopK"',
                   'label: "UI scale"', "description: 'TTS voice.'",
                   "description: 'UI spacing density.'"):
        assert jargon not in SCHEMA, jargon
    assert "Reply length limit" in SCHEMA
    assert "Passages fetched" in SCHEMA
    assert "Search tuning" in PREFS
