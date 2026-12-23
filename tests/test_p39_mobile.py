"""P39-MOBILE: real-phone evidence (2026-12-16) — QR pairing works,
mobile looked broken and felt slow. Pins the measured fixes:

- warm reload re-downloaded everything (93 req, all 200, ~2.35 MB
  decoded in Chromium mobile emulation) because the service worker
  fetched cache:'no-cache' without ever sending the ETag it had
  cached; revalidation is now conditional (304 serves cached bytes,
  changed files still arrive fresh in the same load).
- a 390px/DPR3 phone pulled three artwork files before login
  (1280 scene 185 KB + 768 scene 90 KB + 960 painting 151 KB);
  phones cap at 768 and the scene URL matches the auth-scene copy.
- approval-strip fallback poll 5s -> 15s (live events push).
- touch targets 40px -> 44px on coarse pointers; form text 16px
  on coarse pointers (no focus zoom); tab strip / settings nav /
  section tabs phone layout.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_sw_revalidates_conditionally():
    sw = _read("sw.js")
    assert "X-Sangam-If-None-Match" in sw
    assert "resp.status === 304" in sw
    assert "sangam-shell-" in sw  # versioned shell cache (PROG-PREOWNER-04)
    # API still network-only; range requests untouched.
    assert "startsWith('/api/')" in sw
    assert "headers.has('range')" in sw


def test_phone_artwork_capped_at_768():
    art = _read("js/shared/artwork_core.js")  # FIX43-D split
    assert "window.innerWidth <= 480" in art
    assert "Math.min(window.devicePixelRatio || 1, 2)" in art
    welcome = _read("js/features/auth/welcome.js")
    assert "window.innerWidth <= 480 ? [480, 768]" in welcome


def test_approval_poll_is_fallback_not_heartbeat():
    strip = _read("js/features/approvals/strip.js")
    assert "const POLL_MS = 15000" in strip
    assert "if (!document.hidden && pillEl) void loadPlanPill(pillEl)" in strip  # P46-PERF guard


def test_mobile_touch_and_form_floor():
    css = _read("css/style.css") + _read("css/surfaces.css")  # shipped CSS (FIX13 seam)
    assert "@media (pointer:coarse){" in css
    assert ".icon-btn,.tab-add,.toast-close,.sidebar-drawer-close,.sidebar-search-filter{min-width:44px;min-height:44px;}" in css
    assert ".tab{min-height:44px;}" in css
    # P40-UI33: same 16px floor via the token (design-token gate).
    assert "select,textarea{font-size:var(--text-input-mobile);}" in css
    # Phone layout: readable tabs, one-column settings, scroll cue.
    assert ".tab{max-width:34vw" in css
    assert ".sp-cats{flex-direction:column;flex-wrap:nowrap;}" in css
    assert ".library-tabs{overflow-x:auto;" in css


def test_static_server_honours_sw_conditional_header():
    lan = (ROOT / "mainfiles" / "backend" / "lan_pairing.py").read_text(encoding="utf-8")
    main = (ROOT / "mainfiles" / "backend" / "main.py").read_text(encoding="utf-8")
    assert "x-sangam-if-none-match" in lan
    assert "x-sangam-if-none-match" in main
