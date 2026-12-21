"""FIX16-UI — desktop premium placement, nothing random.

Static pins for the measured repairs (geometry proven by
tests/e2e/probe_fix16_ui.py, before/after in
docs/planning/fix16/FIX16-UI.md). Headline: switching tool subtabs
moved the content left edge 315 -> 320 -> 335 -> 355px; Calendar
alone had 48 controls at the 13.3333px browser default; plain
buttons rendered 34px beside 40px fields; the composer More menu
opened ~290px from its trigger.
"""
import gzip
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")
SURF = (FE / "css" / "surfaces.css").read_text(encoding="utf-8")
BLOCK = CSS[CSS.index("FIX16-UI: chat chrome"):]
SBLOCK = SURF[SURF.index("FIX16-UI: one desktop grid"):]
CHAT = (FE / "js" / "features" / "chat" / "chat.js").read_text(
    encoding="utf-8")


def _depth_at(sheet: str, marker: str) -> int:
    head = re.sub(r"/\*.*?\*/", "", sheet[: sheet.index(marker)],
                  flags=re.S)
    return head.count("{") - head.count("}")


def test_sheets_brace_balanced_and_fix16_at_top_level():
    for sheet in (CSS, SURF):
        clean = re.sub(r"/\*.*?\*/", "", sheet, flags=re.S)
        assert clean.count("{") == clean.count("}")
    assert _depth_at(CSS, "FIX16-UI: chat chrome") == 0
    assert _depth_at(SURF, "FIX16-UI: one desktop grid") == 0


def test_one_desktop_content_edge_across_tool_tabs():
    # Page containers padded 20px inside the tool body's own 20px;
    # the agent hub centred a second 1000px measure inside 1080px.
    assert "@media (min-width:641px)" in SBLOCK
    assert ".tool-tab-body .agent-hub{max-width:none;padding-inline:0;}" \
        in SBLOCK
    assert ".tool-tab-body .library{padding-inline:0;}" in SBLOCK
    assert ".tool-tab-body .library:has(> .library-tabs)" \
        "{padding-inline:0;}" in SBLOCK


def test_no_browser_default_field_type_in_tool_surfaces():
    # 13.3333px fields beside 13px buttons; :where() = zero
    # specificity so deliberate class sizes still win.
    assert ":where(.tool-tab-body) :where(input,select,textarea," \
        "button){" in SBLOCK


def test_plain_buttons_share_the_40px_row():
    assert ":where(.tool-tab-body) :where(.btn,.btn-secondary," \
        ".btn-primary){" in SBLOCK
    assert "min-height:40px;}" in SBLOCK
    assert "min-height:44px;}" in SBLOCK  # coarse floor


def test_hint_never_overlaps_the_control_above():
    # .settings-hint's -6px top margin overlapped standalone hints
    # over the previous control in tool surfaces.
    assert ".tool-tab-body .settings-hint{margin-top:0;}" in SBLOCK
    # Mid-sentence fields stack label-over-field on the panel edge.
    assert "[data-le-ids]" in SBLOCK
    assert "[data-draft-search]" in SBLOCK


def test_more_menu_anchors_to_its_trigger_on_desktop():
    assert "FIX16-UI: anchor to the trigger on desktop" in CHAT  # P51B89-C
    assert "window.innerWidth >= 641" in CHAT
    assert "btnRect.left - hostRect.left" in CHAT
    # Phones keep the right-edge sheet: inline offsets cleared.
    assert "more.style.left = '';" in CHAT


def test_palette_and_message_chrome_quiet():
    assert ".palette-list:empty{display:none;}" in BLOCK
    assert ".palette-hint{font-size:var(--text-meta);}" in BLOCK
    assert ".msg-response-time{margin-left:0;}" in BLOCK
    assert ".chat-compare-bar .chat-tool-btn{min-height:36px;" in BLOCK


def test_first_load_budget():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    assert source_gz <= 455_000, source_gz
