"""FIX17-UI pins: welcome group anchored to composer, composer pill
hover, More-menu chevron edge, message meta said once, model filter
chips, follow-up single row, message-action type.

Geometry proven by tests/e2e/probe_fix17_ui.py (real backend +
Chromium, 1440 + 390 phone guard, internal shots only): hints-to-
composer void 212px -> 36px, suggestion text 12.1px -> 14px,
More/Format hover transparent -> filled, menu rows 13px secondary
(+12px sources row) -> 14px primary with chevrons at the menu edge,
invisible 52px clock hole + duplicate duration gone, filter chips
22px/11px -> 28px/12px, phone composer identical 374x134.
"""
import gzip
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
CSS = (FE / "css" / "style.css").read_text(encoding="utf-8")
# P51B86-G: FIX17 marker comment was stripped in a later CSS
# consolidation; the rules survive in the @media block directly
# before FIX18, so anchor on that block.
BLOCK = CSS[CSS.index("@media (min-width:641px){\n  \n  .chat-scroll:has(.welcome-screen"):
            CSS.index("FIX18-UI: search-row focus")]


def test_block_desktop_only_and_brace_balanced():
    clean = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
    assert clean.count("{") == clean.count("}")
    head = re.sub(r"/\*.*?\*/", "",
                  CSS[:CSS.index("@media (min-width:641px){\n  \n  .chat-scroll:has(.welcome-screen")],
                  flags=re.S)
    assert head.count("{") - head.count("}") == 0
    # Phone (owner: okay) untouched: every rule sits in >=641px.
    assert BLOCK.count("@media (min-width:641px){") == 1
    assert "max-width:480px" not in BLOCK
    assert "max-width:640px" not in BLOCK


def test_welcome_group_anchored_to_composer():
    # P51B7-D superseded the bottom anchor: measured 386px void above
    # the logo at 1280x900 read as broken, not calm. Welcome +
    # composer now centre as one group (reference pattern); the
    # fix17 flex-end rule remains but the later block wins.
    assert "P51B7-D premium measured pass" in CSS
    assert ".chat-view:has(.welcome-screen:not(.hidden)) .chat-scroll{" \
        in CSS
    assert "margin-top:auto;" in CSS
    assert "margin-bottom:auto;" in CSS
    assert "font-size:calc(var(--text-base) * var(--font-scale));}" \
        in BLOCK
    assert ".welcome-keyhints{font-size:var(--text-meta);}" in BLOCK


def test_composer_pill_hover_and_status_dot_leads():
    assert ".model-selector-btn,.pill-control,.composer-attach):hover:not(:disabled" in CSS
    assert ".composer-controls .model-selector-btn .status-dot{" \
        in BLOCK
    assert "order:-1;margin-left:0;}" in BLOCK


def test_more_menu_chevron_at_edge_one_row_type():
    assert ".composer-more .pill-control>i:last-child" \
        ":not(:first-child){" in BLOCK
    assert "margin-left:auto;color:var(--text-tertiary);}" in BLOCK
    assert "font-size:var(--text-body);color:var(--text-primary);}" \
        in BLOCK
    # P51B86-G: rule moved out of the FIX17 block, still in style.css.
    assert ".composer-more-group{font-size:var(--text-meta);}" in CSS


def test_message_meta_says_duration_once_no_invisible_hole():
    assert ".msg:has(.msg-phase-status) .msg-response-time" \
        "{display:none;}" in BLOCK
    assert ".msg .msg-time{max-width:0;overflow:hidden;" in BLOCK
    assert ".msg:hover .msg-time,.msg:focus-within .msg-time" \
        "{max-width:7em;}" in BLOCK


def test_model_filters_and_followups_and_actions():
    assert ".model-provider-filters button{min-height:28px;" in BLOCK
    assert ".chat-followups{flex-wrap:nowrap;overflow-x:auto;" in BLOCK
    assert ".chat-followup-chip{flex:0 0 auto;" in BLOCK
    assert ".msg-action-btn{font-size:var(--text-sm);" \
        "color:var(--text-secondary);}" in BLOCK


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
