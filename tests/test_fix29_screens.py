"""FIX29-C pins: screens/content/buttons/a11y measured defects.

Probe: tests/e2e/probe_fix29_screens.py (all 30 tab tools at 1440
with contrast / broken-ARIA-ref / duplicate-id / placeholder-only /
truncation / overlap / tiny-text audit, 212 sub-view + disclosure
states, 720px and 1024px narrow desktop, seeded long names,
card-height census). Measured before -> after:
- One 20,925-char tool description made a 12,951px Reference card
  (Extensions 12,127px) and stretched row mates into empty cards
  the same height; Skills pack cards 957px. Long card text now
  rests at 6 lines with a Show more/less button (40px,
  aria-expanded + aria-controls): Reference max 508px, page
  25,607 -> 11,391px; Extensions max 385px, 22,861 -> 9,241px;
  Skills max 648px. Short cards keep full text; screen readers
  and search always get the full text.
- Settings at <=760px: height:100% let the stacked category
  column (945px at 720px) overflow its page box and paint over
  the content (overlap 53-138px). Narrow settings scroll as one
  page: nav then content, overlap 0 at 720 and 390, overflow 0.
- Poster artwork labels cut to one line (221px text in a 103px
  box) -> two calm lines.
- Doctor/provider status pills were 11px ALL-CAPS
  (WARNING/NOT CHECKED) -> sentence case at --text-xs; the
  diagnostics dialog trigger now names its dialog
  (aria-controls). Provider badges plain: Cooling down /
  Checking again / Hourly limit used (was cooldown/recovering/
  quota, title "Circuit open").
- Plain words: schedule-code validation (was "cron expression"),
  "On this computer" (was "Local runtime"), "secret webhook
  code" (was "webhook token").
- Card-wall intrinsic size 11rem under-reserved measured cards
  (medians 179-478px) and jumped on scroll -> 15rem, 20rem in
  the one-column narrow layout (phone Skills overlap gone).
Clean as measured, unchanged: contrast (only poster text over
its accent band, a probe false positive), duplicate ids, broken
ARIA refs, placeholder-only labels, tabindex>0, heading order,
form button types, image alt, 200%-zoom overflow 0, seeded
long-name lists, welcome/login/chat shell.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
CSS = (FE / "css/style.css").read_text(encoding="utf-8")
SURF = (FE / "css/surfaces.css").read_text(encoding="utf-8")
SURFACE_JS = (FE / "js/shared/surface.js").read_text(encoding="utf-8")


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_long_card_text_rests_clamped_with_show_more():
    assert "function fixLongCardText(root)" in SURFACE_JS
    assert "text.length <= 420" in SURFACE_JS
    assert "btn.className = 'sg-more-btn'" in SURFACE_JS
    assert "btn.setAttribute('aria-controls', el.id)" in SURFACE_JS
    assert "fixLongCardText(root);" in SURFACE_JS
    assert "-webkit-line-clamp:6;line-clamp:6" in SURF
    assert ".sg-more-btn{align-self:flex-start;min-height:40px" in SURF
    # Short cards still show full text (fix28 unclamp stands).
    assert "display:block;-webkit-line-clamp:unset;line-clamp:unset;" in SURF


def test_narrow_settings_scroll_as_one_page_no_overlap():
    assert ".sp-page{flex-direction:column; height:auto; min-height:100%;}" in SURF
    assert ".sp-sidebar{width:100%; flex:none;" in SURF
    assert ".sp-list{overflow:visible;}" in SURF


def test_poster_artwork_labels_two_lines():
    assert ".poster-artwork span{display:-webkit-box; -webkit-line-clamp:2;" in SURF
    assert "white-space:nowrap; max-width:100%;}" not in SURF.split(
        ".poster-artwork span")[1][:200]


def test_status_pills_sentence_case_readable():
    assert ".doc-pill { font-size: var(--text-xs);" in SURF
    assert ".provider-health{font-size:var(--text-xs);" in SURF  # moved style.css -> surfaces.css, same size
    models = _read("js/features/models/models.js")
    for plain in ("Checking connection", "Status unavailable", "Sangam picks for you"):  # P51B89-C: health pill retired, statusLabel plain
        assert plain in models
    assert "Circuit open" not in models
    assert ">cooldown</span>" not in models


def test_diagnostics_trigger_names_its_dialog():
    home = _read("js/features/home/home.js")
    assert "trigger.setAttribute('aria-controls', 'docDiagDialog');" in home  # P51B89-C: set in JS
    assert "dialog.id = 'docDiagDialog';" in home


def test_plain_words_schedule_local_webhook():
    auto = _read("js/features/automations/ui.js")
    assert "Write the schedule code (for example 0 9 * * *" in auto
    assert "cron expression, or pick another kind" not in auto
    assert "secret webhook code" in auto
    catalog = _read("js/features/models/catalog.js")
    assert "local: 'On this computer — no key needed'" in catalog
    assert "Local runtime" not in catalog
    workflows = _read("js/features/workflows/workflows.js")
    # FIX42-D: plainer still — "web address" first, webhook named after.
    assert "The secret code for its web address was shown once" in workflows


def test_card_wall_intrinsic_size_measured():
    assert "contain-intrinsic-size:auto 15rem" in CSS
    assert ".lib-card{contain-intrinsic-size:auto 20rem;}" in SURF
    assert ("@media (max-width:760px){\n"
            "  .sg-card{contain-intrinsic-size:auto 20rem;}"
            in CSS)
