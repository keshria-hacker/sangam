"""FIX48-C screens/UI/a11y (probe_fix48_screens.py).

Fresh angles: 320px width, every sub-tab of every tool (926 rows at
390), every Settings category at 320 (light/OLED/RTL/forced-colors),
checkbox/radio/switch/link/range/color/file targets, placeholder and
input-border contrast, tablist semantics, table/img/svg semantics,
real-Tab focus indicator, reduced-motion, welcome/login + wrong-
password error, palette/shortcuts focus traps, landscape 844x390,
seeded long prompt cards, confirm-dialog semantics, empty submits,
and squeezed text fields (width, not just height). Overflow 0 in
every mode; the only clipped controls are the horizontally
scrolling section strips (active tab visible) and the off-canvas
sidebar.

Fixed (measured before -> after in Chromium):
1. Provider API-key fields squeezed to 38-70px at 320/390 (all 9
   providers, "Paste API key…" unreadable) because flex:1/min-width:0
   shrank instead of wrapping -> 242px at 320, 246px at 390, wider
   on desktop (304 -> 389). Same family: theme-name field 93px at
   320 (its min-width:12em lost to the later equal-specificity
   .provider-key-input{min-width:0}); Extensions search 51px at 320
   -> 240px (310 at 390); Image selects 97px at 320 with
   "Sangam's image maker" truncated -> auto-fit columns, none under
   130px; DevQA approach textarea 109px (its wrapping label is the
   flex item) -> wraps to a usable width.
2. New agent and Compose/Connect opened their form and scrolled it
   into view but left focus on the trigger, which scrolled
   off-screen (focusY -191 / -843 at 320) — keyboard and screen-
   reader users were left behind, unlike every other create form.
   Focus now lands on Name / the first field needing words / Email
   address, inside the viewport at 320/390/1440.

Verified not defects: short-value selects at 79-89px (720p, 1x,
done) show their whole value; tabSelectedCount=2 is two tablists
with one selected tab each; "More sections" aria-controls is a
space-separated id list that resolves; programmatic .focus() shows
no outline but real Tab stops all show the 3px focus ring; auth,
palette and shortcuts trap Tab and Esc restores focus; wrong
password gives role=alert + aria-invalid + describedby and keeps
the typed password; confirm dialog is role=alertdialog aria-modal
labelledby/describedby, Cancel focused, Esc restores the opener;
long unbreakable prompt titles wrap with overflow 0; reduced
motion stops infinite animations; placeholder/border contrast,
checkbox/radio/link targets, headings, tables, img/svg semantics
clean. Home/composer 36px chrome targets are batch A's — noted
only, not touched.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_provider_key_and_theme_name_fields_wrap_not_squeeze():
    # P51B91-A: provider/studio rows moved to the deferred sheet.
    css = _read("css/surfaces.css")
    assert ".provider-status-row > .provider-key-input{flex:1 1 12rem;}" in css
    assert ".studio-row > .studio-name-input{min-width:min(12em,100%);}" in css


def test_toolbar_search_and_textarea_label_wrap():
    css = _read("css/style.css")
    assert '.sg-toolbar > input[type="search"]{flex:1 1 12rem;min-width:0;}' in css
    assert ".kn-mem-controls > label:has(> textarea){flex:1 1 12rem;min-width:0;}" in css


def test_image_controls_auto_fit_columns():
    css = _read("css/surfaces.css")
    assert (".image-gen-controls{grid-template-columns:"
            "repeat(auto-fit,minmax(min(10rem,100%),1fr));}") in css


def test_new_agent_form_focuses_name():
    js = _read("js/features/agents/hub.js")
    assert "form.querySelector('input[name=\"name\"]')?.focus({ preventScroll: true });" in js


def test_email_compose_and_connect_focus_first_field():
    js = _read("js/features/email/email.js")
    assert "const toField = editor.querySelector('[name=\"to\"]');" in js
    assert ": toField)?.focus({ preventScroll: true });" in js
    assert "wrap.querySelector('[name=\"email_address\"]')?.focus({ preventScroll: true });" in js
