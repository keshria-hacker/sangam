"""P51B84-SETTINGS pins: Settings duplicates removed, one deliberate
place per setting (owner 2026-12-21: "Settings has many duplicates,
user confused where to go for particular thing").

Before (a18ea9619): 154 schema rows, of which ~60 repeated a friendlier
editor on the same or another page (Design your Sangam vs Appearance/
Chat/General rows; Voice in three places; Personalization repeating
Research/Voice/Models; raw-JSON routing rows beside the Routes editor;
tab-bar twice on one page); a 7-item "Most used" nav repeating
sections already in the categories; Telling you things browse-
unreachable; default/pinned models inside Profile; notification
switches in four categories; the same section under two or three
different names (Appearance/Design your Sangam, Doctor/Connection
diagnostics/Connection check, ...); search returning a section and
its own control as two results.

After: 83 schema rows + 98 friendly-editor-only keys; one nav list;
every section and visible key has a browse home; search dedupes.
"""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
PAGE = (FE / "js/features/settings/settings_page.js").read_text(encoding="utf-8")
SCHEMA = (FE / "js/shared/settings_schema.js").read_text(encoding="utf-8")
STUDIO = (FE / "js/features/settings/theme_tokens.js").read_text(encoding="utf-8")
PERS = (FE / "js/features/settings/personalization_section.js").read_text(encoding="utf-8")
PREFS = (FE / "js/features/settings/preferences_section.js").read_text(encoding="utf-8")


def _node(expr):
    out = subprocess.run(
        ["node", "--input-type=module", "-e", expr],
        cwd=ROOT, capture_output=True, text=True, timeout=60, check=False)
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


def test_one_editor_per_key_counts():
    assert _node(
        "import {SETTINGS_SCHEMA as S,FRIENDLY_EDITOR_ONLY_KEYS as F} "
        "from './mainfiles/frontend/js/shared/settings_schema.js';"
        "console.log(S.length, F.size, S.filter(s=>!F.has(s.key)).length)"
    ) == "183 106 77"  # +1 friendly: colourVision (defect 14)


def test_design_keys_have_no_schema_row_and_no_second_editor():
    groups = STUDIO[STUDIO.index("const DESIGN_GROUPS"):
                    STUDIO.index("function renderDesignGroups")]
    design_keys = re.findall(r"\['(\w+)', '[^']+', \[", groups)
    assert len(design_keys) >= 40, design_keys
    friendly = SCHEMA.rsplit("FRIENDLY_EDITOR_ONLY_KEYS = new Set",1)[1]
    for key in design_keys:
        assert f"'{key}'" in friendly, f"{key} still has a schema row"
    # Tab bar: one editor (the block with strength + preview).
    assert "'tabBarStyle'" not in groups
    assert "data-tabbar-style" in STUDIO and "data-tabbar-strength" in STUDIO
    # Whole-look customization preserved.
    for marker in ("data-saved-name", "data-theme-preset",
                   "data-appearance-reset-all", "Reset design to Sangam default"):
        assert marker in STUDIO, marker


def test_no_most_used_duplicate_nav():
    assert "QUICK_LINKS" not in PAGE and "sp-quick-link" not in PAGE
    assert "CATEGORY_HINTS" in PAGE and "spCatHint" in PAGE


def test_every_section_and_visible_key_has_browse_home():
    sections = re.findall(
        r"\{ id: '([^']+)', category: '([^']+)', label: '([^']+)'", PAGE)
    assert len(sections) == 37, sections  # +folder-grants, +computer-control (legit new sections)
    grouped = PAGE[PAGE.index("const CATEGORY_GROUPS"):
                   PAGE.index("const ROW_GROUPS")]
    for sid, cat, _label in sections:
        if cat in ("general", "models"):
            assert f"'{sid}'" in grouped, f"{sid} browse-unreachable"
    grouped_keys = set()
    for block in re.findall(r"schemaKeys: \[([^\]]+)\]", grouped):
        grouped_keys.update(re.findall(r"'([A-Za-z_]+)'", block))
    out = _node(
        "import {SETTINGS_SCHEMA as S,FRIENDLY_EDITOR_ONLY_KEYS as F} "
        "from './mainfiles/frontend/js/shared/settings_schema.js';"
        "console.log(S.filter(s=>!F.has(s.key)&&"
        "['general','models'].includes(s.category)).map(s=>s.key).join(' '))")
    assert [k for k in out.split() if k not in grouped_keys] == []


def test_row_groups_cover_visible_chat_appearance_only():
    groups = PAGE[PAGE.index("const ROW_GROUPS"):PAGE.index("P51B84-SETTINGS: no")]
    out = _node(
        "import {SETTINGS_SCHEMA as S,FRIENDLY_EDITOR_ONLY_KEYS as F} "
        "from './mainfiles/frontend/js/shared/settings_schema.js';"
        "console.log(S.filter(s=>['chat','appearance'].includes(s.category))"
        ".map(s=>s.key+':'+(F.has(s.key)?'F':'V')).join(' '))")
    for item in out.split():
        key, kind = item.split(":")
        if kind == "V":
            assert f"'{key}'" in groups, f"{key} ungrouped"
        else:
            assert f"'{key}'" not in groups, f"{key} friendly but grouped as row"


def test_personalization_no_longer_repeats_other_categories():
    for marker in ("data-p-search", "data-p-stt", "data-p-tts",
                   "data-p-image-model", "data-p-voice-engine"):
        assert marker not in PERS, marker
    # Surviving paths named in place.
    assert "Research &amp; Web" in PERS and "Voice &amp; Output" in PERS


def test_default_models_live_with_models_not_profile():
    assert "renderDefaultModelsSection" in PREFS
    profile = PREFS.split("export function renderDefaultModelsSection")[0]
    assert "data-default-model" not in profile
    assert "id: 'default-models', category: 'models'" in PAGE


def test_search_finds_one_place():
    # Control match suppresses the duplicate section result.
    assert "controlSections" in PAGE
    # Friendly keys are findable through section terms.
    for term in ("dark mode", "saved themes", "wallpaper",
                 "default model", "password"):
        assert term in PAGE, term
    # No raw-JSON duplicate editor for routing.
    assert "Advanced: edit as JSON" not in PAGE
