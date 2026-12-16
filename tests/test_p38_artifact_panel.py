"""P38-ARTIFACT-PANEL: side panel beside chat.

Pins: beside opens at any width (sheet on narrow, no full-tab
fallback), default-open-from-chat honours artifactOpenMode, panel
side/width settings exist on both sides of the wire and validate,
the divider is a keyboard separator writing panelWidth, Esc closes,
CSS carries share/side/sheet rules, first-load stays in budget.
Behaviour itself is proven by the Chromium probe (desktop + mobile).
"""
from __future__ import annotations

import gzip
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "mainfiles" / "frontend"
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))


def _read(rel: str) -> str:
    return (FRONTEND / rel).read_text(encoding="utf-8")


def test_panel_settings_exist_and_validate():
    from backend.schema_migration import SETTINGS_TABLE, validate_settings

    assert SETTINGS_TABLE["artifactOpenMode"] == {
        "type": "select", "default": "beside", "options": ["beside", "tab"]}
    assert SETTINGS_TABLE["panelSide"] == {
        "type": "select", "default": "right", "options": ["right", "left"]}
    assert SETTINGS_TABLE["panelWidth"] == {
        "type": "number", "default": 50, "min": 30, "max": 70}
    assert validate_settings(
        {"artifactOpenMode": "tab", "panelSide": "left", "panelWidth": 65}) == []
    assert validate_settings({"panelWidth": 90})
    assert validate_settings({"panelSide": "top"})
    schema = _read("js/shared/settings_schema.js")
    for label in ("Open artifacts and files", "Side panel position",
                  "Side panel width (%)"):
        assert label in schema


def test_beside_opens_at_any_width_no_tab_fallback():
    tabs = _read("js/features/tabs/tabs.js")
    beside = tabs.split("export function openArtifactBesideChat", 1)[1]
    beside = beside.split("export function openArtifactPreferred", 1)[0]
    assert "wideWorkspace" not in beside
    assert "openArtifactWorkspace" not in beside
    # Crossing the breakpoint must not kill the panel any more.
    assert "if (!event.matches) closeSplit()" not in tabs
    # Restore keeps a saved beside pane on narrow screens too.
    assert "supportsSplit(primary) && supportsSplit(beside)" in tabs


def test_default_open_from_chat_honours_setting():
    tabs = _read("js/features/tabs/tabs.js")
    assert "export function openArtifactPreferred" in tabs
    assert "getSetting('artifactOpenMode') !== 'tab'" in tabs
    message_view = _read("js/features/chat/message_view.js")
    # Artifact card + code document open through the preferred path.
    assert message_view.count("openArtifactPreferred") >= 3
    # Attachments from chat go beside by default in tabs.js itself.
    assert "panelByDefault() && activeTabId === 'main'" in tabs


def test_divider_is_keyboard_separator_persisting_width():
    tabs = _read("js/features/tabs/tabs.js")
    for needle in ("'panelDivider'", "'separator'", "aria-valuemin",
                   "aria-valuemax", "aria-valuenow",
                   "setSetting('panelWidth'", "ArrowLeft", "ArrowRight",
                   "'Home'", "'End'", "dblclick", "pointerdown"):
        assert needle in tabs, needle
    assert "event.key !== 'Escape'" in tabs  # Esc closes the panel


def test_css_share_side_and_sheet_rules():
    css = _read("css/style.css")
    assert "var(--panel-share,50%)" in css
    assert '[data-panel-side="left"][data-main-split]' in css
    assert ".panel-divider" in css
    sheet = css.split("@media (max-width:1119px)", 1)[1]
    assert "width:min(92vw,560px)" in sheet
    assert '[data-main-split="primary"] > .tool-view' in sheet


def test_first_load_budget_holds():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen: set[Path] = set()
    stack = [FRONTEND / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [FRONTEND / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    total_gz = sum(len(gzip.compress(p.read_bytes(), compresslevel=9,
                                     mtime=0)) for p in files)
    # 448,751 B on base; panel adds ~2.3 KB gz. Budget unchanged.
    # P38 merge seam: the five customization batches took merged
    # first-load to 458,064 B; reclaimed honestly (budget NOT
    # raised) by splitting the artifact id validators into light
    # shared/artifact_ids.js, so first-load chat/tabs no longer
    # drag artifact_preview.js + tweaks.js (~9.7 KB gz) in.
    # Merged measured: 448,315 B; milestone seam fixes 448,665 B.
    assert total_gz < 455_000, total_gz
