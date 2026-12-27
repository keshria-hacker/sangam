"""FIX34-C pins: non-chat screens UI/UX/a11y/content measured defects.

Probe: tests/e2e/probe_fix34_screens.py (real backend + Chromium,
internal only). New angles vs fix33: heading order/duplicates,
broken aria refs, placeholder-only labels, input type/inputmode,
truncated text w/o title, contrast AA light+dark, disabled w/o
reason, button-row misalignment, img CLS dims, visible raw/jargon
(snake_case, undefined, (s) plurals), positive tabindex, WCAG
text-spacing, 200%-zoom-equivalent, reduced motion, CLS on open,
welcome/login unauth, every Settings section, deep inner states.

Measured before -> after:
- Dark/oled themes had color-scheme:normal (only high-contrast set
  it): native date pickers, select lists, scrollbars and checkboxes
  rendered light on ink paper. Light/dark/oled now declare theirs.
- 30+ number fields (Media start/end, Studio, Projects, Artifacts,
  Calendar everyday tools, Night caps, every Settings page) had no
  inputmode, and URL/e-mail text fields (graph server URL, local
  speech engine URL) got the prose keyboard. fixFieldSemantics now
  sets numeric/decimal (by step) and url/email/tel/search modes.
- Duplicate headings on Settings pages: Doctor h3 (wrapper) + h2
  (inner, also wrong order) — embedded render omits its own title;
  Appearance category title + "Appearance" section — section is now
  "Design your Sangam"; Routing's Evaluation-tasks link card
  duplicated the Model score checks heading on the same stacked
  page and pointed at itself — card removed, section stays.
- "Review diagnostics" aria-controls pointed at #docDiagDialog
  before the dialog existed; it is set only while the dialog lives.
- Lazy "(s)" plurals in data-dependent copy (Knowledge graph review
  / architecture, Quality runs/traces/calls, Research tiles, Doctor
  skills/servers) now use plural(); Doctor check names say
  "Tool servers (MCP)" / plain words instead of mcp_servers.
- Disabled buttons with no reason: Files Upload / Refresh-files-
  that-need-it / Refresh-all and Publish now carry a title that
  tracks the state ("Choose files first", "Every file is already
  up to date", "Create an artifact or note first").
- Gateway field said "endpoint" (placeholder + name) after fix33
  plain-ified its toast; now "Gateway server address".

Clean as measured, unchanged: spill/overflow at 320/390/720(200%
zoom)/1440, heading order in tools, broken refs elsewhere,
placeholder-only labels, truncation titles, row misalignment, img
dims, tiny text, contrast AA light+dark (poster kicker is paper on
the accent band: 5.81:1 light, ~8:1 dark — probe false positive),
text-spacing clipping (card clamp + Show more by design), reduced
motion (no running animations), CLS <=0.05 on every tool open,
welcome/login (autocomplete, alert role, focus to password).
Checkbox/radio 18px inputs sit in 40px desktop / 44px coarse label
rows; tab close is 28px desktop / 44px coarse — deliberate.
Composer-adjacent phone chips (model provider filters 21px, Format
pill 28px) left for the chat worker.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_color_scheme_per_theme():
    css = _read("css/style.css")
    assert '[data-theme="light"]{\n  color-scheme:light;' in css
    assert "color-scheme:dark;\n  /* The same amber" in css


def test_inputmode_semantics():
    surf = _read("js/shared/surface.js")
    assert "step && step !== '1' ? 'decimal' : 'numeric'" in surf
    assert "field.setAttribute('inputmode', type);" in surf
    assert r"/\burl\b|server address|websites?|web address/i.test(hint)" in surf  # P51B89-C
    assert r"/e-?mail/i.test(hint)" in surf  # P51B89-C: unchanged, still pinned


def test_duplicate_headings_gone():
    home = _read("js/features/home/home.js")
    assert "embedded = false" in home
    assert "${embedded ? '' : `<div>" in home
    sec = _read("js/features/settings/sections.js")
    assert "m.renderDoctor(body, { embedded: true })" in sec
    tt = _read("js/features/settings/theme_tokens.js")
    assert "> Design your Sangam</h3>" in tt
    routes = _read("js/features/routing/routes.js")
    assert "evalTasksOpen" not in routes
    assert "<h4>Evaluation tasks</h4>" not in routes
    # the real section stays (P51B84: one name — Model score checks,
    # the same words as its Settings label and search result)
    assert "Model score checks</h3>" in routes


def test_doctor_aria_controls_lifecycle():
    home = _read("js/features/home/home.js")
    assert 'aria-controls="docDiagDialog" disabled' not in home
    assert "trigger.setAttribute('aria-controls', 'docDiagDialog');" in home
    assert "trigger.removeAttribute('aria-controls');" in home
    # RR-A: plain-title map (was a ternary); same plain words.
    assert "mcp_servers: 'Tool servers (MCP)'" in home


def test_plain_plurals():
    for rel in ("js/features/knowledge/knowledge.js",
                "js/features/runs/quality.js",
                "js/features/knowledge/research.js"):
        src = _read(rel)
        for lazy in ("finding(s)", "caller(s)", "callee(s)", "import(s)",
                     "call(s)", "cycle(s)", "run(s)", "trace(s)", "tile(s)"):
            assert lazy not in src, (rel, lazy)
    kn = _read("js/features/knowledge/knowledge.js")
    assert "plural(report.counts?.findings ?? 0, 'finding')" in kn
    doc = (ROOT / "mainfiles/backend/doctor.py").read_text(encoding="utf-8")
    assert "skill(s)" not in doc and "server(s)" not in doc


def test_disabled_reasons():
    files = _read("js/features/knowledge/files.js")
    assert "title=\"Choose files first\"" in files
    assert "'Every file is already up to date'" in files
    assert "'Choose an upload destination first'" in files
    dist = _read("js/features/settings/distribution.js")
    assert 'disabled title="Create an artifact or note first"' in dist


def test_gateway_plain_words():
    sec = _read("js/features/settings/sections.js")
    assert 'placeholder="https://…/v1"' in sec
    assert 'aria-label="Smart gateway server address (needed)"' in sec
    assert "Gateway endpoint" not in sec
