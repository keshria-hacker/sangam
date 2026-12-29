"""Q2 quality/access/usability refinement pins.

Verification findings fixed here: (1) ~87 console.log module-load lines
on every load, (2) Documents/Automations not visible names in the "+"
picker, (3) mobile composer wrapping to 4 control rows with the model
name hidden down to dots, (4) h2 -> h4 heading skips on Work/Create/
Library surfaces. Behaviour (console counts, picker clicks, composer
px, focus trap/return, icon-button sweep) is proven by the Chromium
probe in the batch record; these pins stop the fixes regressing.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
JS = FE / "js"


def _read(rel):
    return (JS / rel).read_text(encoding="utf-8")


def test_no_console_log_noise_genuine_warnings_kept():
    offenders = []
    for path in JS.rglob("*.js"):
        if "vendor" in path.parts:
            continue
        for lineno, line in enumerate(
                path.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"console\.(log|debug|info)\s*\(", line):
                offenders.append(
                    f"{path.relative_to(JS).as_posix()}:{lineno}")
    assert offenders == [], offenders
    # Genuine warnings/errors stay: the gate is noise, not silence.
    assert "console.warn" in _read("shared/settings_store.js")
    assert "console.warn" in _read("features/chat/chat.js")


def test_picker_start_here_plain_names_visible():
    tabs = _read("features/tabs/tabs.js")
    # Everyday jobs named in plain words at the top of the "+" menu:
    # open "+" (1 click), then the name (2nd click) — no search, no
    # guessing which group holds Documents/Automations.
    assert "Start here" in tabs
    for fid in ("create.documents", "work.automations", "work.email",
                "work.calendar", "create.image", "knowledge.files"):
        assert f"'{fid}'" in tabs, fid
    # Shortcuts use a distinct attribute so the grouped map keeps
    # exactly one [data-tab-tool] per feature.
    assert "data-picker-start=" in tabs
    assert "button.dataset.pickerStart" in tabs
    # Pages rows name the plain features inside them (was tooltip-only).
    assert "pageNames(tool)" in tabs
    assert "tab-picker-page-text" in tabs
    # Searching steps the shortcuts aside so each name appears once.
    assert "browse.hidden = true" in tabs
    assert "data-picker-search" not in tabs.split("const startBtn =")[1].split("const pageNames")[0]
    # Grouped IA + All features expander unchanged.
    assert "data-picker-all" in tabs and "All features" in tabs
    assert "featuresByGroup()" in tabs


def test_mobile_composer_calm_model_name_readable():
    css = (FE / "css" / "style.css").read_text(encoding="utf-8")
    # Model name is never hidden down to dots; it truncates instead.
    assert ".model-name{display:none" not in css
    assert ".model-name{display:block; max-width:34vw;" in css
    assert "text-overflow:ellipsis" in css
    # Narrow screens: decorative pill icons/chevrons step aside, the
    # plain labels stay and no control is hidden (wrap decision stands).
    mobile = css[css.index("@media (max-width:640px){"):]
    assert ".composer-controls .pill-control > i{display:none;}" in mobile
    assert ".composer-controls{flex-wrap:wrap; overflow-x:visible;}" in css
    # Desktop composer unchanged (131px compact shell, Phase 23).
    assert "padding:var(--space-3) var(--space-5) var(--space-2)" in css
    # The model button names the model for assistive tech too.
    models = _read("features/models/models.js")
    assert "setModelButtonName" in models
    assert "Model: ${name}. Click to switch" in models


def test_heading_order_no_h2_to_h4_skip():
    # Tab title is an sr-only h2; top-level section titles are h3.
    agents = _read("features/agents/hub.js")
    assert '<h3 class="sg-panel-title">My agents</h3>' in agents
    assert '<h4 class="sg-panel-title">' not in agents
    create = _read("features/create/hub.js")
    assert '<h3 class="hub-section-title create-hub-title">Start from a template</h3>' in create
    voice = _read("features/voice/studio.js")
    assert "<h3>Read text aloud</h3>" in voice
    poster = _read("features/design/poster-canvas.js")
    assert '<h3 class="poster-tools-title">Add to your poster</h3>' in poster
    assert '<h4 class="poster-tools-title">' not in poster
    library = _read("features/library/library.js")
    assert "Extracted skill proposals</h3>" in library
    assert "<h3>Tool catalog</h3>" in library
    assert "<h3>Document templates</h3>" in library
    # Nested library titles sit one level below, not two.
    assert "<h4>Suggested skills for this workspace</h4>" in library  # FIX7-SCREENS plain words
    assert "<h5>" not in library
