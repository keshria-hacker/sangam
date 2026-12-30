"""P10-UI round-3 pins.

Fresh-eyes audit (desktop + mobile Chromium, empty + filled states)
found: Calendar/Email base styles trapped inside a mobile media query
by a missing brace (desktop month grid collapsed to a vertical list),
Automations header/empty text overlapping, briefing checkboxes
centred and stacked, disclosure rows too short to tap comfortably,
duplicate headings/intros, and developer names first on Saved outputs
and Extensions. Behaviour is proven by the Chromium probe in the
batch evidence; these pins stop silent regression.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def _depth_at(css, needle):
    """Brace depth of the line containing needle (comments stripped)."""
    depth = 0
    for line in css.splitlines():
        stripped = re.sub(r"/\*.*?\*/", "", line)
        if needle in line:
            return depth
        depth += stripped.count("{") - stripped.count("}")
    raise AssertionError(f"not found: {needle}")


def test_calendar_and_email_styles_are_not_trapped_in_mobile_query():
    css = _read("css/style.css") + _read("css/surfaces.css")  # RAL-F: calendar/email CSS deferred earlier
    # The P7-UI-1 mobile block must close before the Calendar section;
    # otherwise every rule until the next stray brace only applies
    # at <=760px and the desktop calendar/email layouts collapse.
    for selector in (".calendar-grid{display:grid",
                     ".calendar-toolbar{display:flex",
                     ".email-layout{display:grid",
                     ".lan-banner-global{display:flex"):
        assert _depth_at(css, selector) == 0, selector


def test_round3_comfort_and_overlap_fixes():
    css = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    block = css.split("P10-UI round 3")[1].split("/*P13-UI6")[0]
    block += surfaces[surfaces.index(".hub-header{flex-wrap:wrap;"):surfaces.index(".calendar-daynum{text-align:center}")]
    for rule in (
        # Automations header wraps instead of overlapping its hint.
        ".hub-header{flex-wrap:wrap;",
        ".hub-header .settings-hint{flex:1 1 16rem;",
        # Empty text in a card grid spans it and clears the button above.
        ".hub-grid>.settings-hint{grid-column:1 / -1;",
        # Briefing checkboxes are rows again, not centred stacks.
        ".hub-form label.popover-check{display:flex;",
        # Disclosure rows are comfortable to tap.
        ".tool-tab-body summary{",
        "min-height:36px",
        # Calendar day numbers are real targets.
        ".calendar-daynum{min-width:40px;min-height:40px;",  # P51B89-C: grew
        # Forgot-password is a comfortable target too.
        ".auth-forgot-link .auth-link-btn{min-height:44px;",  # P51B89-C: grew
    ):
        assert rule in css + surfaces, rule
    # P38-COMPOSER: the tint overlay is a flat same-stop gradient
    # (a translucent colour layer over the composer ground, incl.
    # the see-through choice) — not a decorative gradient. Every
    # other linear-gradient in this block is still banned.
    # P39-CHATFIX: background-everywhere grid/scrim gradients are the
    # deliberate artwork layer (token colours), and mask-image fades
    # are functional overflow cues — neither is a decorative tell.
    scrubbed = "\n".join(  # P51B89-C: ban scoped to this round, not EOF
        line for line in block.splitlines()
        if "data-pref-composer-tint" not in line
        and "data-pref-background-scope" not in line
        and "--chat-bg-image" not in line
        and "mask-image:" not in line)
    for tell in ("linear-gradient", "backdrop-filter", "box-shadow:0 0"):
        assert tell not in scrubbed, tell


def test_duplicate_heading_matches_active_subtab_too():
    surface = _read("js/shared/surface.js")
    # "Automations"/"Email" headings repeat the active sub-tab, not
    # only the destination tab title.
    assert '[aria-selected="true"]' in surface
    assert "querySelectorAll('h2, h3, h4" in surface


def test_saved_outputs_speaks_plainly():
    runs = _read("js/features/runs/runs.js")
    for jargon in ("Search artifacts", "Artifact type",
                   "Refresh artifacts", "Prune stale artifacts"):
        assert jargon not in runs, jargon
    assert "Search saved outputs" in runs
    assert "Delete old saved outputs" in runs


def test_extensions_plain_name_first_exact_name_kept():
    library = _read("js/features/library/library.js")
    assert "function plainExtensionName" in library
    # Exact developer name stays visible one line deeper (searchable).
    assert "lib-exact-name" in library


def test_poster_and_sheet_do_not_repeat_themselves():
    poster = _read("js/features/design/poster-canvas.js")
    # Section description already says make-by-hand/no-AI/download.
    assert "Make a poster yourself — no AI needed. Add words" not in poster
    assert "Everything stays on this device until you save." in poster
    # Open is disabled when there is nothing saved to open.
    assert "openBtn.disabled" in poster
    sheet = _read("js/features/create/spreadsheet.js")
    # The hub intro already explains click-and-type + formulas.
    assert "Click a cell and type. Start with = for a formula" not in sheet
