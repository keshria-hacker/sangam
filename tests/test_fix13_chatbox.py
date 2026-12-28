"""FIX13-CHATBOX pins: reference-standard rebuild.

Measured before/after in docs/planning/fix13/FIX13-CHATBOX.md and
REFERENCE-SPECS.md (real backend + Chromium, internal shots only).
"""
import gzip
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
CSS = (FE / "css/style.css").read_text(encoding="utf-8")
CHAT_JS = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
SECTION = CSS[CSS.index("/* FIX13-CHATBOX"):]


def test_one_alignment_grid():
    # Message text x381-1169 vs composer x370-1190 vs compare bar
    # ending x1268: three grids. Composer outer edge now equals the
    # message content edge; compare bar joins it, full-size buttons.
    assert ("max-width:calc(var(--chat-max-w) - var(--space-8) * 2);"
            in SECTION)
    assert "width:min(calc(var(--chat-max-w) - var(--space-8) * 2)," \
        in SECTION
    assert ".chat-compare-bar .chat-tool-btn{min-height:32px;opacity:1;" \
        in SECTION
    # Phone layout the owner called okay stays out of the grid rules.
    assert "@media (min-width:641px){" in SECTION


def test_send_alone_and_model_name_capped():
    # Plain "Sends to X" duplicated the model button in the same row;
    # warnings/mode (.has-warning) still show at every width.
    assert ".composer-provider:not(.has-warning){display:none;}" \
        in SECTION
    # A long model name stretched its button to 339px.
    assert ".composer-controls .model-name{display:inline-block;" \
        "max-width:190px;" in SECTION


def test_menus_single_column_and_never_clip():
    # Model menu clipped off the top at 1024x480 (y=-25).
    assert ".model-dropdown{max-height:min(500px," \
        "calc(100dvh - 120px));" in SECTION
    # More was a ragged two-column grid on desktop; phones keep two
    # columns (fix4 pin in test_fix4_chat_voice).
    assert ".composer-more{grid-template-columns:minmax(0,1fr);" \
        in SECTION
    assert "width:min(320px,calc(100vw - var(--space-16)));" in SECTION
    assert "min-height:38px;" in SECTION


def test_sources_panel_escapes_and_scrolls_inside_itself():
    # Panel ignored Escape, grew the composer to 415px, and its hint
    # text overlapped the note-search input.
    surfaces = (FE / "css/surfaces.css").read_text(encoding="utf-8")
    assert ".nb-source-picker{max-height:min(46dvh,420px);overflow:auto;" \
        in surfaces
    assert ".nb-source-picker .settings-hint{margin-top:0;}" in surfaces
    assert "closeNotebookSourcePicker();\n          elements.sourcesBtn?.focus();" \
        in CHAT_JS


def test_reference_sizes_for_small_chrome():
    # Follow-up chips 21px, message actions 27px, code header 49px,
    # welcome keyboard hints unstyled plain text.
    assert ".chat-followup-chip{display:inline-flex;align-items:center;" \
        in SECTION
    assert "min-height:32px;padding:var(--space-3) var(--space-6);}" \
        in SECTION
    assert ".msg-action-btn{min-height:32px;" in SECTION
    assert ".code-block{border-radius:var(--radius-12);}" in SECTION
    assert ".welcome-keyhints kbd{font-family:var(--font-mono);" \
        in SECTION


def test_more_menu_not_clipped_by_composer_wrap():
    # Seam: overflow-y:scroll gutter trick clipped the More menu
    # opening above the composer (Tune unreachable, ref4). The gutter
    # is a padding reserve now; no overflow on the wrap.
    assert ".composer-wrap{padding-inline:var(--space-8) " \
        "calc(var(--space-8) + var(--space-4));}" in SECTION  # FIX14: 8px tokenised, same value
    assert ".composer-wrap{padding-inline:var(--space-8);" \
        "overflow-y:scroll" not in SECTION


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
