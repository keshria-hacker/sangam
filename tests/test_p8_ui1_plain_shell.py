"""P8-UI-1 plain-language shell + grouped navigation pins.

Static source pins (no browser): plain labels in shell/nav with internal
ids unchanged, old terms kept as search keywords, Work grouped behind
More, "+" picker current-workspace-first with All-features + search,
palette keyword matching, and the Show-details disclosure primitive.
Behaviour is proven by the Chromium probe in the batch evidence.
"""
import re
from pathlib import Path

from tests.ui_styles import SURFACES

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
JS = FE / "js"


def _read(rel):
    return (JS / rel).read_text(encoding="utf-8")


def test_plain_labels_ids_unchanged():
    features = _read("features/tabs/features.js")
    for fid, title in [
        ("work.activity", "Activity"),
        ("work.artifacts", "Saved outputs"),
        ("work.devqa", "Quality & checks"),
        ("create.media", "Video & audio"),  # P10-UI: renamed plainer since P8
        ("create.studio", "Multi-step media"),
        ("library.mcp", "Tool servers"),
    ]:
        assert re.search(rf"id: '{re.escape(fid)}'.*title: '{re.escape(title)}'", features), fid
    for jargon in ("title: 'Runs'", "title: 'Dev & QA'", "title: 'Artifacts'",
                   "title: 'MCP Servers'", "title: 'Media jobs'", "title: 'Pipeline'"):
        assert jargon not in features
    # Old terms stay findable as keywords (FIX43-D lazy catalogue).
    catalogue = _read("features/tabs/features_catalogue.js")
    for kw in ('"runs', '"dev qa', '"mcp', '"artifacts', '"pipeline'):
        assert kw in catalogue
    # Group headings are plain workspace names, no slogans.
    assert "bring to life" not in features and "plug things in" not in features


def test_work_grouped_primary_and_more():
    work = _read("features/work/work.js")
    assert "wireMoreGroup" in work and "data-work-more" in work
    assert "label: 'Activity'" in work and "label: 'Quality & checks'" in work
    assert "label: 'Saved outputs'" in work
    assert "label: 'Runs'" not in work and "Dev & QA" not in work
    for sid in ("agents", "code", "workflows", "activity", "calendar", "email"):
        assert re.search(rf"id: '{sid}',\s+group: 'primary'", work), sid
    for sid in ("artifacts", "security", "engineering", "devqa"):
        assert re.search(rf"id: '{sid}',\s+group: 'more'", work), sid
    assert "moreGroup.sync(section.id)" in work


def test_knowledge_library_plain_labels():
    knowledge = _read("features/knowledge/knowledge.js")
    assert "label: 'Folder pack'" in knowledge
    assert "label: 'Import a website'" in knowledge
    assert "label: 'Workspace pack'" not in knowledge
    assert "label: 'Crawl'" not in knowledge
    assert "Open Tool servers in Library" in knowledge
    library = _read("features/library/library.js")
    assert "{ id: 'mcp', label: 'Tool servers'" in library


def test_settings_section_plain_labels():
    page = _read("features/settings/settings_page.js")
    assert "label: 'Design your Sangam'" in page and "label: 'Theme Studio'" not in page  # P51B89-C: Appearance category, Design section
    assert "label: 'Search tuning'" in page
    assert "label: 'Models for this computer'" in page
    assert "label: 'Model gateway (optional)'" in page  # P51B89-C: renamed plain
    assert "label: 'Automatic model choice'" in page
    assert "label: 'Connection check'" in page
    assert "label: 'Model score checks'" in page
    schema = _read("shared/settings_schema.js")
    assert "Theme Studio below" not in schema
    assert "Appearance section below" in schema or "in Appearance below" in schema  # P51B89-C


def test_picker_current_workspace_all_features_search():
    tabs = _read("features/tabs/tabs.js")
    assert "data-picker-search-input" in tabs
    assert "Search all features" in tabs
    assert "data-picker-all" in tabs and "All features" in tabs
    assert "currentDest" in tabs and "In ${GROUP_LABELS[current.dest]" in tabs
    assert "data-picker-others" in tabs
    # Search matches label + desc + old-term keywords across all groups.
    assert "f.keywords" in tabs and "text: button.dataset.pickerSearch" in tabs
    assert "words.every((word) => text.includes(word))" in tabs
    # No destination removed: Pages + every feature group still rendered.
    assert "data-tab-page" in tabs and "data-tab-tool" in tabs
    assert "featuresByGroup()" in tabs


def test_palette_plain_and_keyword_search():
    palette = _read("features/palette/palette.js")
    assert "label: 'Open Activity'" in palette and "label: 'Open Runs'" not in palette
    assert "action.keywords" in palette
    assert "hint: GROUP_LABELS[f.dest]" in palette
    assert "Search features and commands" in palette
    assert ">All features</button>" in palette
    assert ">Search everything</button>" in palette


def test_disclosure_primitive_and_comfort_css():
    disclosure = _read("shared/disclosure.js")
    assert "export function disclosureHtml" in disclosure
    assert "Show details:" in disclosure and "escapeHtml(label)" in disclosure
    theme = _read("features/settings/theme_tokens.js")
    assert "disclosureHtml" in theme
    assert "Show details: fine-tune every colour" in theme
    assert "> Theme</h3>" not in theme
    css = (FE / "css" / "style.css").read_text(encoding="utf-8")
    assert ".sg-disclosure" in SURFACES
    assert ".library-tab{min-height:40px;}" in SURFACES
    assert "@media (pointer: coarse)" in css
    assert "min-height:44px" in css


def test_shell_activity_label_sites():
    index = (FE / "index.html").read_text(encoding="utf-8")
    assert '>Activity</span>' in index  # span carries data-i18n since P9 and "<span>Runs</span>" not in index
    assert 'aria-label="Open Activity"' in index
    assert "Open Activity" in _read("features/composer/slash.js")
    assert "Open Activity" in _read("features/inspector/inspector.js")
    assert "Work › Saved outputs" in _read("features/create/hub.js")
    assert "See saved outputs" in _read("features/create/hub.js")
