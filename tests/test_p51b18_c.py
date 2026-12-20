"""P51B18-C: accent-soft misused as a ground; banner style in look.

Measured before (probe_p51b18_c_ui, 42/54): --accent-soft is a
stronger accent TEXT colour (light #74400F, dark #EBC08D), but the
indigo hub avatar painted it as an opaque background behind
--text-primary (1.22-1.91:1 across light/dark/oled x amber/blue/
clay) and the gradient chat background used it opaque at
top-centre, so at background strength 1 primary text measured
1.22-1.91:1 and secondary 1.12-1.53:1 — against the schema's
"Text stays readable at every choice". The custom-image
background in chat scope had no readability scrim at all (the
everywhere scope already had one). Separately,
announcementBannerType was the last pure-style appearance select
outside LOOK_KEYS: ready looks read Current with a warning banner
and saved themes dropped the banner colour. After: probe green,
avatar/gradient text >=4.5 at strength 1.
"""
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
SAVED = (ROOT / "mainfiles/frontend/js/shared/saved_themes.js").read_text(
    encoding="utf-8")
SERVER = (ROOT / "mainfiles/backend/schema_migration.py").read_text(
    encoding="utf-8")
SAVED_URL = (ROOT / "mainfiles/frontend/js/shared/saved_themes.js").as_uri()


def test_accent_soft_never_an_opaque_ground():
    # Text/border uses stay; opaque grounds behind primary text go.
    # Sole survivor: auth-submit hover, whose text is --on-accent
    # (measured >=4.5 on accent-soft in the probe token matrix).
    for line in CSS.splitlines():
        if 'background:var(--accent-soft)' in line:
            assert '.auth-submit:hover' in line, line
    assert ('.hub-avatar[data-avatar-color="indigo"]'
            '{background:rgba(var(--accent-rgb),.16);}') in CSS
    # Gradient wash is a 22% accent tint in both scopes: secondary
    # text clears 4.5:1 at strength 1 for every preset (probe).
    assert CSS.count(
        "radial-gradient(60% 50% at 50% 0%,"
        "rgba(var(--accent-rgb),.22),transparent 70%)") == 2


def test_image_background_has_scrim_in_chat_scope():
    rule = ('body[data-pref-chat-background="image"] '
            '.chat-view::before{background-image:linear-gradient('
            'color-mix(in srgb,var(--bg-base) 58%,transparent),'
            'color-mix(in srgb,var(--bg-base) 58%,transparent)),'
            'var(--chat-bg-image,none);')
    assert rule in CSS


def test_saved_look_paints_before_settings_load():
    # Reload CLS with a large look measured 0.15-0.40: the shell
    # painted in the default look, then jumped when settings
    # arrived. A parser-blocking script right after <body> now
    # applies this device's cached look before first paint.
    index = (ROOT / "mainfiles/frontend/index.html").read_text(
        encoding="utf-8")
    body = index.index("<body")
    script = index.index("sangam:settings-cache:")
    assert body < script < index.index("mobile-topbar")
    for needle in ("data-pref-", "dataset.theme", "--font-scale",
                   "--ui-scale", "--chat-column-width",
                   "--sidebar-w", "data-density"):
        assert needle in index[script:script + 1400], needle


def test_banner_style_is_part_of_whole_look():
    assert ("announcementBannerType: ['info', 'success', 'warning']"
            in SAVED)
    assert ('"announcementBannerType": ("info", "success", "warning")'
            in SERVER)
    # Round-trip through the saved-theme validator; junk refused.
    script = (
        f"import {{ validateSavedThemeObject }} from {json.dumps(SAVED_URL)};\n"
        """
        const base = {id:'t1', name:'T', theme:'light', tokens:{}};
        const ok = validateSavedThemeObject({...base,
          look:{announcementBannerType:'warning'}});
        const bad = validateSavedThemeObject({...base,
          look:{announcementBannerType:'loud'}});
        console.log(JSON.stringify({ok: ok.ok,
          kept: ok.theme?.look?.announcementBannerType,
          bad: bad.ok}));
        """)
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=ROOT, capture_output=True, text=True, check=True)
    out = json.loads(result.stdout)
    assert out == {"ok": True, "kept": "warning", "bad": False}, out
