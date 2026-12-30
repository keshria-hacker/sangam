"""P51B85-C pins: Settings self-organized + remaining duplicates.

After P51B84 (one editor per key), a full crawl of every category/
group on desktop+phone still found: Voice hint blank (hint key
'voice' vs category 'voice_output'); declared group/section/row
order ignored on screen (About before Shortcuts, catalogue before
Default & pinned, Search tuning before Memories, landing choice
buried, notification sound last); Context efficiency toggles
repeating four schema rows on the same page under different words;
own-image address/blur rows far from the artwork choice; Analytics
meaning three switches; presets polluting search by description;
wifi/phone synonyms matching haptic feedback; old inner headings
(Rules/combos..., Cookbook, Model Fit); nav in build order.
"""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
PAGE = (FE / "js/features/settings/settings_page.js").read_text(encoding="utf-8")
SCHEMA = (FE / "js/shared/settings_schema.js").read_text(encoding="utf-8")
ART = (FE / "js/features/settings/artwork_section.js").read_text(encoding="utf-8")
ROUTES = (FE / "js/features/routing/routes.js").read_text(encoding="utf-8")
SECTIONS = (FE / "js/features/settings/sections.js").read_text(encoding="utf-8")
FIT = (FE / "js/features/create/fit.js").read_text(encoding="utf-8")


def _node(expr):
    out = subprocess.run(
        ["node", "--input-type=module", "-e", expr],
        cwd=ROOT, capture_output=True, text=True, timeout=60, check=False)
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


def test_counts_and_nav_order():
    assert _node(
        "import {SETTINGS_SCHEMA as S,FRIENDLY_EDITOR_ONLY_KEYS as F,"
        "SETTING_CATEGORIES as C} "
        "from './mainfiles/frontend/js/shared/settings_schema.js';"
        "console.log(S.length, F.size, S.filter(s=>!F.has(s.key)).length,"
        "C.map(c=>c.id).join(','))"
    ) == ("183 106 77 general,appearance,chat,writing,voice_output,"  # +1 friendly: colourVision
          "knowledge,research,models,agents,usage,privacy,devices")


def test_every_category_has_a_hint():
    hints = PAGE[PAGE.index("const CATEGORY_HINTS"):PAGE.index("function catLabel")]
    for cat in ("general", "appearance", "chat", "writing", "voice_output",
                "knowledge", "research", "models", "agents", "usage",
                "privacy", "devices"):
        assert re.search(rf"\b{cat}:", hints), f"{cat} hint missing"
    assert "\n  voice:" not in hints  # the blank-Voice-hint bug


def test_declared_order_is_screen_order():
    # Grouped rows sorted by schemaKeys; sections by group order;
    # Knowledge puts Memories before developer-depth Search tuning.
    assert "keyOrder.indexOf(a.key) - keyOrder.indexOf(b.key)" in PAGE
    assert "order.indexOf(a.id)" in PAGE
    assert "['memory', 'retrieval-tuning']" in PAGE
    assert "schemaKeys: ['landingMode'" in PAGE


def test_context_efficiency_one_editor():
    friendly = SCHEMA.rsplit("FRIENDLY_EDITOR_ONLY_KEYS = new Set", 1)[1]
    for key in ("contextCompression", "responseCache",
                "responseCacheTtlMinutes", "promptCacheAffinity",
                "contextRelay", "chatBackgroundImage", "chatBackgroundBlur"):
        assert f"'{key}'" in friendly, key
    # The surviving editors: efficiency toggles + TTL, artwork inputs.
    assert "data-efficiency" in ROUTES and "efficiencyCacheTtl" in ROUTES
    assert "data-artwork-image-url" in ART and "data-artwork-blur" in ART
    assert "chatBackgroundImage" not in PAGE.split("const ROW_GROUPS")[1].split("};")[0]


def test_no_old_inner_names():
    assert "Rules, combos, aliases" not in ROUTES
    assert "<h4>Usage summary</h4>" in ROUTES
    assert "Cookbook —" not in FIT and "Recommended for this computer" in FIT
    assert "Model Fit use case" not in PAGE


def test_analytics_three_switches_distinguished():
    assert "Show the Usage screen" in SECTIONS
    assert "separate Usage analytics switch in Privacy & Data" in SECTIONS
    assert "recording switch" in SCHEMA
    # Voice dead end offers the switch in place.
    assert "data-voice-enable" in SECTIONS


def test_search_no_preset_or_synonym_pollution():
    assert "labelOnly" in PAGE
    assert "wifi: ['lan', 'wi-fi']" in SCHEMA
    assert "phone: ['pairing', 'lan']" in SCHEMA
    # Label matches rank first (P51B89-B: unified match-place
    # ranking across controls/sections/schema rows; P51B115-C adds
    # the result's category for category-word ranking).
    assert "score(control[0], control[3], control[1], section.category)" in PAGE
    assert "'Context efficiency'" in PAGE
