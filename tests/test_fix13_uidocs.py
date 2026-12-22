"""FIX13-UIDOCS pins: documents/office placement + premium calm.

Measured before/after in docs/planning/fix13/FIX13-UIDOCS.md
(real backend + Chromium, internal screenshots only).
"""
import gzip
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
# FIX13 seam: surface styles ship in css/surfaces.css (async);
# read shipped CSS in cascade order.
CSS = ((FE / "css/style.css").read_text(encoding="utf-8")
       + (FE / "css/surfaces.css").read_text(encoding="utf-8"))
HUB = (FE / "js/features/create/hub.js").read_text(encoding="utf-8")
SHEET = (FE / "js/features/create/spreadsheet.js").read_text(encoding="utf-8")
SLIDES = (FE / "js/features/create/slide_editor.js").read_text(encoding="utf-8")
FILES = (FE / "js/features/knowledge/files.js").read_text(encoding="utf-8")
KNOWLEDGE = (FE / "js/features/knowledge/knowledge.js").read_text(
    encoding="utf-8")
LIBRARY = (FE / "js/features/library/library.js").read_text(encoding="utf-8")
SECTION = CSS[CSS.index("/* FIX13-UIDOCS"):]


def test_home_title_and_new_blank_share_one_row():
    # Was: New blank alone at y210, section title at y262, ~750px of
    # empty row to its left. Title left, primary right, one row.
    assert ('<h3 class="hub-section-title create-hub-title">'
            'Start from a template</h3>') in HUB
    assert HUB.index("create-hub-title") < HUB.index('id="createNewBtn"')
    assert HUB.count("Start from a template") == 1
    # Saved-documents hint and its button share one aligned row.
    assert 'class="create-saved-row"' in HUB
    assert ".create-saved-row .btn-secondary{margin-left:auto;}" in SECTION
    # One left edge: hub/library stop padding inside the page pad.
    assert ".create-hub{padding:var(--space-6) 0 var(--space-10);}" in SECTION


def test_editor_hides_home_chrome_and_orders_bar():
    # Was: New blank (a second primary) floated above the open
    # editor; Delete sat between History and Export.
    assert "homeHeader?.classList.add('hidden');" in HUB
    assert "jobLine?.classList.add('hidden');" in HUB
    assert "homeHeader?.classList.remove('hidden');" in HUB
    bar = HUB[HUB.index('class="create-ed-bar"'):]
    assert (bar.index('id="ceDelete"') < bar.index("create-ed-sep")
            < bar.index('id="ceVersions"') < bar.index('id="ceExport"')
            < bar.index('id="ceSave"'))
    assert ".create-ed-bar .btn-sm{min-height:40px;" in SECTION
    assert ".create-ed-delete{background:transparent;" in SECTION


def test_doc_tools_grouped_one_toolbar_surface():
    for group in ('aria-label="Insert"', 'aria-label="Page"',
                  'aria-label="Review"'):
        assert group in HUB
    assert ".create-tool-group-end{margin-left:auto;}" in SECTION
    # Ghost secondary controls on one surface, 36px rhythm incl.
    # selects (were 40px selects beside 36px buttons, offset 11px).
    assert (".create-ed-tools,.sheet-toolbar,.slide-toolbar,"
            ".slide-block-tools{") in SECTION
    assert "background:transparent; border-color:transparent;" in SECTION
    assert ".create-ed-tools select,.sheet-toolbar select" in SECTION
    assert "min-height:36px; height:36px;" in SECTION


def test_sheet_grid_first_more_tools_one_click_deeper():
    # Was: three toolbar rows (~333px) before the formula bar and
    # grid; sheet tabs at y1380 on a 900px window.
    assert '<details class="sheet-more-tools">' in SHEET
    assert "import, charts, sort, filter, print, rules, find" in SHEET
    assert SHEET.index("sheet-more-tools") < SHEET.index("sheet-toolbar-2")
    assert SHEET.index("</details>") < SHEET.index("sheet-formula-bar")
    assert ".sheet-undo{margin-left:auto;}" in SECTION
    assert ".sheet-tab{min-height:36px;}" in SECTION
    # Import keeps its plain full name (pinned by test_p10_sheet).
    assert "Import CSV, Excel or ODS" in SHEET


def test_slides_present_in_corner_delete_separated():
    # Was: Present stranded mid-third-row wherever wrap ended;
    # Delete slide looked like Add/Duplicate; thumb moves 32px.
    assert 'class="btn-primary btn-sm slide-present-btn"' in SLIDES
    assert SLIDES.index('data-act="present"') < SLIDES.index(
        'data-act="add-text"')
    assert 'hub-danger" data-act="delete-slide"' in SLIDES
    assert ".slide-present-btn{margin-left:auto;" in SECTION
    assert ".slide-toolbar-break{flex-basis:100%; height:0;}" in SECTION
    assert ".slide-thumb-move button{min-width:36px; min-height:36px;" \
        in SECTION
    # The two layout pickers name their different jobs.
    assert "This slide layout" in SLIDES


def test_library_cards_actions_pinned_and_primary():
    # Was: card actions at y439/473/490 in one row (content-height
    # accident); headings 13px; New prompt secondary among equals.
    assert ".lib-card-foot{margin-top:auto;" in SECTION
    assert ".create-tpl,.lib-card{border-radius:var(--radius-12);" in SECTION
    assert ".library .lib-section > h3" in SECTION
    assert 'class="btn-primary btn-sm" data-prompt-new' in LIBRARY
    assert ".lib-prompt-controls .btn-primary{margin-left:auto;" in SECTION


def test_notes_files_plain_and_unique_names():
    # Input and submit shared the accessible name "Search files".
    assert 'aria-label="Search files now">Search</button>' in FILES
    # Notebook hint was retrieval jargon.
    assert "Retrieval honours" not in KNOWLEDGE
    assert "can be used in chat answers" in KNOWLEDGE
    assert ".files-workspace summary{min-height:40px;" in SECTION


def test_calm_motion_and_focus():
    assert "@media (prefers-reduced-motion: reduce)" in SECTION
    assert ".create-tpl:focus-visible" in SECTION
    assert "outline:3px solid var(--focus-ring)" in SECTION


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
