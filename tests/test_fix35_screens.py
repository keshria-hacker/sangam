"""FIX35-C pins: screens/content/buttons/a11y measured defects.

Probe: tests/e2e/probe_fix35_screens.py (real backend + Chromium,
internal only). New angles vs fix34: coarse-pointer 44px targets on
every tool at 390/320 (halo-aware hit test), duplicate ids,
label-in-name, aria-expanded/selected/checked state sanity,
icon-only names, menu Escape/focus-return, deep inner states,
keyboard focus-ring walk, forced-colors, plain-content patterns
("1 items", click-here, shouting), plus the fix34 leftovers.

Measured before -> after:
- Phone model-provider filter chips were 21px tall at 11px type
  with no hit halo (tap 6px above/below missed): the desktop
  32px/12px rhythm was >=641px only. Chips now hold 32px/12px at
  every width with a coarse halo to a 44px hit area (tap +/-4px
  lands both sides; +2px row bottom padding because the model list
  covered the halo's last 2px). Chip row 38->47px inside the menu;
  composer 374x134 / 304x134 unchanged.
- Model menu search was a 32px input strip in a 52px row on phones
  and its clear button ~28x20 (desktop fixed in FIX23/25, phone
  missed). Coarse: 44px input + 44px clear, row held at 53px.
- Model name truncated at 320px (107px in a 48px slot) with only a
  generic tooltip; option-row tooltips also omitted the name. The
  composer button, option rows and workspace picker trigger now
  start their title with the full model name.
- Plain copy in the model menu/catalogue: "Retry model catalog" ->
  "Try loading models again", "Refreshing model catalog…" ->
  "Refreshing models…", "last loaded catalog" -> "last loaded
  models", "No selectable models" -> "No models to choose yet",
  "Some provider catalogs are unavailable" -> "Some providers could
  not load their models"; email compose "(no SMTP)" -> "(sending
  not set up)" (setup form keeps plain-first + acronym).

Verified not defects, unchanged: Format pill 28px visual + halo
measures a 44px hit area on coarse pointers (tap +/-6px lands,
+/-10px misses); every tool at 390/320 coarse has no sub-44 target
outside that menu, no duplicate ids, no spill; label-in-name hits
were punctuation/kbd-spacing only; Show-more aria-expanded=false
over clamped text is the disclosure pattern; desktop 36/40px
controls are the fine-pointer rhythm (AA 24px floor); focus ring on
every tab stop desktop+phone+forced-colors; Escape returns focus
from More/model/tab-picker; deep states (email compose, calendar
event, automation, document, template) clean at 390.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_provider_chips_phone_target():
    css = _read("css/style.css")
    assert ".model-provider-filters button{min-height:32px;" in css
    assert "padding:var(--space-2) var(--space-6);font-size:var(--text-meta);}" in css
    assert ".model-provider-filters{padding-bottom:calc(var(--space-4) + var(--space-1));}" in css  # P51B89-C: 2px tokenised
    assert ".model-provider-filters button::after{content:\"\";" in css
    assert "position:absolute;inset:-6px 0;}" in css


def test_model_search_phone_target():
    css = _read("css/style.css")
    assert ".model-dropdown-search input{min-height:44px;}" in css
    assert ".model-dropdown-search .search-clear{min-width:44px;min-height:44px;" in css


def test_model_name_in_titles():
    js = _read("js/features/models/models.js")
    assert "button.title = `Model: ${name} — click to switch models or providers.`;" in js
    assert "opt.title = deeper ? `${m.name || m.id} — ${deeper}`" in js
    assert "trigger.title = `Model: ${label} — click to switch models.`;" in js


def test_plain_model_copy():
    js = _read("js/features/models/models.js")
    for plain in ("Try loading models again", "Refreshing models…",
                  "Showing the last loaded models",
                  "No models to choose yet",
                  "Some providers could not load their models",
                  "Models could not load."):
        assert plain in js, plain
    for jargon in ("Retry model catalog", "Refreshing model catalog",
                   "last loaded catalog", "No selectable models",
                   "provider catalogs are unavailable"):
        assert jargon not in js, jargon
    cat = _read("js/features/models/catalog.js")
    assert "No models to choose yet." in cat
    assert "Showing the last loaded models." in cat
    assert "refresh.title = 'Refreshing models…';" in cat


def test_email_plain_sending_state():
    js = _read("js/features/email/email.js")
    assert "' (sending not set up)'" in js
    assert "(no SMTP)" not in js
