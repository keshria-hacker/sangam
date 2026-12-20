"""FIX11-CHATBOX pins: one calm composer surface, Send bottom-right.

Measured before/after in docs/planning/fix11/FIX11-CHATBOX.md
(real backend + Chromium, internal screenshots only).
"""
import gzip
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
CSS = (FE / "css/style.css").read_text(encoding="utf-8")
HTML = (FE / "index.html").read_text(encoding="utf-8")
CHAT_JS = (FE / "js/features/chat/chat.js").read_text(encoding="utf-8")
FORMAT_JS = (FE / "js/features/composer/format_toolbar.js").read_text(
    encoding="utf-8")
SECTION = CSS[CSS.index("/* FIX11-CHATBOX"):]


def test_one_surface_no_box_in_a_box():
    # The global textarea focus outline outranked the composer rule
    # and drew a second bordered box inside the composer.
    assert (".composer .composer-textarea:focus,"
            ".composer .composer-textarea:focus-visible{") in SECTION
    assert "outline:none;border:none;box-shadow:none;" in SECTION
    # Focus stays visible: the composer ring + forced-colors outline.
    assert ".composer:focus-within{box-shadow:var(--shadow-2)," in SECTION
    assert "@media (forced-colors:active){" in SECTION


def test_message_text_is_readable_size():
    # Was calc(--text-body * scale) = 13.1px at the default setting.
    assert ("font-size:calc(var(--text-base) * var(--font-scale));"
            in SECTION)
    assert "line-height:1.55;" in SECTION
    # Phone keeps the 16px no-zoom floor and 44px textarea.
    assert ".composer-textarea{min-height:44px;}" in SECTION


def test_send_is_last_in_the_corner():
    controls = HTML[HTML.index('<div class="composer-controls">'):]
    # P51B14-C: pin re-anchored to the FIX45 right cluster
    # (meta, More, mic, Send); it still named the pre-FIX45 order
    # and failed at HEAD 42b03b9f.
    order = [controls.index(token) for token in (
        'id="modelSelector"', 'id="attachBtn"', 'id="sourcesBtn"',
        'class="composer-meta"', 'id="composerMoreBtn"',
        'id="micBtn"', 'id="sendBtn"')]
    assert order == sorted(order), order
    assert ".composer-meta{flex:0 1 auto;margin-inline-start:auto;" in SECTION
    # Format joins the options, never appended after Send.
    assert "controls.insertBefore(toggle, anchor)" in FORMAT_JS
    assert "controls?.appendChild(toggle);" in FORMAT_JS  # fallback only


def test_quiet_controls_and_icons():
    assert 'fa-file-arrow-up" aria-hidden="true"></i>\n          </button>' \
        not in HTML
    assert HTML.count("fa-plus") >= 2  # main + workspace attach
    # More is word + chevron, not ellipsis + word + chevron.
    more_btn = HTML[HTML.index('id="composerMoreBtn"'):]
    assert "fa-ellipsis" not in more_btn[:more_btn.index("</button>")]
    # One dot in the model button (status), provider dot in dropdown.
    assert (".composer-controls .model-selector-btn .provider-dot"
            "{display:none;}") in SECTION
    assert ".composer-controls .icon-btn{width:36px;height:36px;" in SECTION
    assert "width:36px;height:36px;font-size:var(--text-sm);" in SECTION


def test_menus_stay_on_screen():
    # Model menu was centred on the button: x=-84 at 390px.
    assert ".model-dropdown{left:0;transform:translateY(6px);}" in SECTION
    assert ".composer-controls .model-selector{position:static;}" in SECTION
    assert ".composer-more{width:min(400px,calc(100vw" in SECTION
    # More flips only when truly clipped, not 5px from the edge.
    assert "more.getBoundingClientRect().left < 4" in CHAT_JS


def test_phone_layout_protected():
    # Owner: mobile is okay. Same rows/heights; Send first-row right.
    assert ".composer-controls .send-btn," in SECTION
    assert "order:5;}" in SECTION
    assert ".composer-controls{padding-top:var(--space-1);}" in SECTION
    # 320px: model yields so Send does not wrap alone.
    assert "@media (max-width:340px){" in SECTION
    assert ".composer-controls .model-selector{flex:0 1 96px;}" in SECTION


def test_oled_composer_follows_black_ground():
    assert ':root[data-theme="oled"]{--composer-bg:color-mix(' in SECTION


def _lum(rgb):
    def f(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (f(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def test_placeholder_contrast_aa():
    # --text-tertiary on the composer ground, measured in Chromium.
    for fg, bg in (((92, 83, 68), (252, 249, 241)),
                   ((176, 165, 143), (42, 38, 32)),
                   ((176, 165, 143), (10, 10, 10))):
        ratio = (max(_lum(fg), _lum(bg)) + 0.05) / (
            min(_lum(fg), _lum(bg)) + 0.05)
        assert ratio >= 4.5, ratio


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
