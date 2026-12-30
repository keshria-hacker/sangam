"""P11-UI4 round-4 pins.

Fresh-eyes audit (desktop + mobile Chromium, empty/filled/error/
loading, keyboard journeys, wave-1 surfaces) found: Tab escaping the
aria-modal welcome into the app behind it, broken poster artwork
thumbnails (welcome heart has no 320px variant), raw i18n keys as
picker headings, God thumbnails cropping subjects out (focal point
ignored + wrong for the new paintings), a template dialog previewing
raw JSON, 6px-wide colour pickers, 10px labels, email actions that
only toast "connect first", developer-first home starts and template
order, and jargon-first palette descriptions. Behaviour is proven by
the Chromium probe in the batch record; these pins stop regression.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_auth_overlay_really_is_modal():
    html = _read("index.html")
    assert '<div class="app-shell" inert>' in html
    assert '<header class="mobile-topbar" inert>' in html
    assert 'class="skip-link" inert' in html
    assert 'id="authOverlay" role="dialog" aria-modal="true"' in html
    auth = _read("js/features/auth/auth.js")
    assert "function syncAuthInert()" in auth
    assert "toggleAttribute('inert', modal)" in auth
    # every show/hide goes through the syncing helpers
    assert auth.count("elements.authOverlay.classList.add('hidden')") == 1
    assert auth.count("elements.authOverlay.classList.remove('hidden')") == 1
    # FIX8 seam: FIX7-submit merged the saved-session path into
    # /auth/status, leaving 2 hide call sites (saved session +
    # sign-in); the ==1 counts above prove neither bypasses sync.
    assert auth.count("hideAuthOverlay();") >= 2


def test_artwork_url_clamps_to_existing_variant():
    manifest = _read("js/shared/artwork.js")
    core = _read("js/shared/artwork_core.js")  # P51B89-C: logic split out
    assert "widths.find((w) => w >= width)" in core
    generator = (ROOT / "scripts" / "prepare_artwork.py").read_text(encoding="utf-8")
    assert "widths.find((w) => w >= width)" in generator
    # every artwork id x every picker/poster request width resolves to a file
    entries = re.findall(
        r'\{ id: "([^"]+)", group: "[^"]+", label: "[^"]+", '
        r'focal: \[(\d+), (\d+)\], widths: \[([0-9, ]+)\] \}', manifest)
    assert len(entries) == 24  # 19 + P16-ART scene-tulsi-sandhya
    for art_id, _fx, _fy, widths in entries:
        available = [int(w) for w in widths.split(",")]
        for requested in (320, 768, 1280):
            chosen = next((w for w in available if w >= requested), available[-1])
            assert (FE / "assets" / "welcome" / f"{art_id}-{chosen}.webp").is_file(), \
                (art_id, requested, chosen)


def test_god_focal_points_match_the_paintings():
    # Subjects sit low in the portrait God paintings (eyeballed in the
    # picker + as chat backgrounds); focal y must follow the subject,
    # not the copied [50, 40] placeholder.
    manifest = _read("js/shared/artwork.js")
    focal = {m.group(1): (int(m.group(2)), int(m.group(3))) for m in re.finditer(
        r'\{ id: "(god-[^"]+)"[^}]*focal: \[(\d+), (\d+)\]', manifest)}
    assert len(focal) == 9
    for art_id in ("god-vishnu", "god-shiv", "god-ganesh", "god-durga",
                   "god-lakshmi", "god-shri-ram"):
        assert focal[art_id][1] >= 60, (art_id, focal[art_id])
    # generator and manifest agree
    generator = (ROOT / "scripts" / "prepare_artwork.py").read_text(encoding="utf-8")
    for art_id, (fx, fy) in focal.items():
        assert re.search(rf'\("{art_id}".*\({fx}, {fy}\)', generator), art_id


def test_picker_plain_labels_and_focal_thumbnails():
    picker = _read("js/features/settings/artwork_section.js")
    # no raw i18n keys rendered as headings
    assert "t('artwork_" not in picker and 't("artwork_' not in picker
    assert "group('scene', 'Scenes')" in picker
    assert "group('devotional', 'Devotional')" in picker
    assert "None — plain paper" in picker
    assert "object-position:${a.focal[0]}% ${a.focal[1]}%" in picker
    poster = _read("js/features/design/poster-canvas.js")
    assert "object-position:${art.focal[0]}% ${art.focal[1]}%" in poster


def test_template_preview_never_shows_raw_json():
    hub = _read("js/features/create/hub.js")
    assert "Ready-made starter content, filled in for you." in hub
    assert "Sheet: ${sheet.name || 'Sheet'}" in hub
    # plain templates display before developer starters
    order = hub[hub.index("const TEMPLATE_ORDER"):]
    assert order.index("'Letter'") < order.index("'API doc'")
    assert order.index("'Monthly budget'") < order.index("'Pin-tumbler lock'")
    assert order.index("'Resume'") < order.index("'React starter'")


def test_comfortable_pickers_and_labels():
    css = _read("css/style.css")
    assert "--text-label:calc(11px*var(--u))" in css  # P51B89-C: ui-scale aware
    css = _read("css/surfaces.css")
    picker = re.search(r"(?m)^\.studio-picker\{([^}]*)\}", css).group(1)  # P51B89-C: not the sp- override
    assert "flex:0 0 auto" in picker and "min-width:2.75em" in picker


def test_email_no_account_state():
    email = _read("js/features/email/email.js")
    assert "btn.disabled = !hasAccount" in email
    assert "hasAccount ? 'btn-secondary' : 'btn-primary'" in email


def test_home_starts_are_everyday_first():
    home = _read("js/features/home/home.js")
    starts = home[home.index("const SUGGESTED_STARTS"):home.index("];", home.index("const SUGGESTED_STARTS"))]
    for title in ("New chat", "Write a document", "Spreadsheet",
                  "Make a poster", "Calendar", "Email"):
        assert title in starts
    for dev_first in ("Agent teams", "Generate web prototypes"):
        assert dev_first not in starts


def test_plain_copy_no_jargon_first():
    catalogue = (ROOT / "mainfiles" / "backend" / "graph_canvas.py").read_text(encoding="utf-8")
    for jargon in ("SSRF-guarded", "bearer token", "downstream nodes gate",
                   "Hybrid retrieval", "Mermaid text"):
        assert jargon not in catalogue, jargon
    knowledge = _read("js/features/knowledge/knowledge.js")
    assert "Ask your documents" in knowledge
    assert "Ingest a public web page" not in knowledge
    # FIX36-C: plain-first — "Refresh models", not "Refresh catalogue".
    assert "Refresh models" in _read("js/features/models/catalog.js")
    automations = _read("js/features/automations/ui.js")
    assert 'class="btn-secondary btn-sm" id="trgNew"' in automations
    assert 'class="btn-secondary btn-sm" id="intgNew"' in automations
