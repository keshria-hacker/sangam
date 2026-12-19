"""FIX36-C pins: screens/content/buttons/a11y measured defects.

Probe: tests/e2e/probe_fix36_screens.py (real backend + Chromium,
internal only). New angles vs fix35: coarse target WIDTH (fix35
measured height only), focusable-inside-aria-hidden, svg exposure,
_blank link safety/warning, raw ISO/epoch/undefined/large-number
content, identity autocomplete, aria-current on active nav, dialog
semantics + Tab walk, live-region misuse, list semantics, vertical
truncation, landscape phones (844x390, 700x360) every tool,
landmarks/skip-link/auth, every Settings category at 390+1440.

Measured before -> after:
- The grouped "More · <section>" tab button (Create/Knowledge/Work)
  showed the open section only by accent colour and words: no
  aria-current/selected/pressed, and the grouped tab itself is
  collapsed away, so assistive tech could not tell which section
  was open (7 sections: Diagrams, Research, Saved outputs,
  Quality & checks, Engineering, Night work, Security).
  wireMoreGroup.sync now sets aria-current="true" while a grouped
  section is open and removes it otherwise.
- Target width: calendar day numbers and prev/next measured 40x44
  on coarse pointers (390 and landscape). surfaces.css loads after
  style.css, so its 40px desktop widths silently overrode the
  coarse 44px floor in style.css; poster layer buttons were the
  same shape at 40x40. Coarse block in surfaces.css now restores
  44px width+height for all three.
- The "Auto" model row in Models measured 31x44 on phones: at
  <=900px .library list rows are flex, so the details disclosure
  shrink-wrapped to its summary text. Disclosure rows now take
  flex:1 1 100% (full row width at every width).
- Plain copy leftovers from the fix35 catalogue sweep: Models
  "Refresh catalogue" -> "Refresh models", Diagrams "The diagram
  catalogue could not be loaded" / "Try loading the catalogue
  again" -> "diagram list" / "Try loading the list again", Tool
  servers "Loading catalogue…" -> "Loading tool servers…".

Verified not defects, unchanged: diagram preview svg sits inside a
labelled role="img" (children presentational); Extensions
"tool:read_file" exact names sit under plain names (developer
depth, deliberate); Reference "grade_results" and Settings env-var
names are developer-depth surfaces; barcode digits/iCal are content;
the sandboxed-iframe localStorage pageerror on Design is the
probe's own init script running in the preview frame, not the app;
landscape composer 788x108 / 660x108, More/model menus fit and
scroll, no spill on any tool at 844x390 or 700x360; auth
autocomplete username/current-password, skip link inert pre-auth;
no focusable-in-aria-hidden, no _blank without rel/warning, no
raw ISO/undefined, no list-semantics or live-region misuse, inline
forms (calendar/automations/templates/email) focus first field.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_more_tab_aria_current():
    js = _read("js/shared/section_tabs.js")
    assert "moreBtn.setAttribute('aria-current', 'true');" in js
    assert "moreBtn.removeAttribute('aria-current');" in js


def test_coarse_target_widths():
    css = _read("css/surfaces.css")
    assert ".calendar-daynum{min-width:44px;min-height:44px;}" in css
    assert '[data-cal="prev"],[data-cal="next"]{min-width:44px;}' in css
    assert (".poster-layer-btn{width:44px;height:44px;"
            "min-width:44px;min-height:44px;}") in css


def test_library_disclosure_full_row():
    css = _read("css/surfaces.css")
    assert ".library ul li>details{flex:1 1 100%;min-width:0;}" in css


def test_plain_catalogue_copy():
    assert "Refresh models" in _read("js/features/models/catalog.js")
    assert "Refresh catalogue" not in _read("js/features/models/catalog.js")
    diagrams = _read("js/features/create/diagrams.js")
    assert "The diagram list could not be loaded." in diagrams
    assert "Try loading the list again" in diagrams
    assert "diagram catalogue could not" not in diagrams
    library = _read("js/features/library/library.js")
    assert "Loading tool servers…" in library
    assert "Loading catalogue…" not in library
