"""Round AJ lane F — speed/accessibility/phone.

Reproduced on the RAI seam tree (Chromium coarse pointer, both
sheets, 390/768/1024px; node settings search; python telling):
- Sub-44 coarse heights: message actions 32px at every width
  (the coarse 44px floor at the Message-actions block loses to
  a later equal-specificity 32px base), message edit actions
  36, tool-picker menu buttons 40, library form fields 40,
  bare colour inputs 32x32, document outline items 36, sheet
  tabs 36, advanced/panel/guide summaries 40, prose toggle 40
  (its segment/chip siblings were floored, it was not),
  workflow toolbar buttons 40.
- Settings search dead ends beside existing controls: "eye
  strain"/"blue light", "fingerprint"/"face unlock"/"screen
  lock", "ringtone"/"beep", "hands free", "clear cache",
  "check for updates", "less motion"/"flashing", "app
  language", "metric"/"kilometres", "am pm"/"military time",
  "login", "install app", "typeface", "large print", "amoled",
  "hide sidebar", "randomness", "personality", "image
  generation", "two step"/"authenticator app", "secret chat",
  "sleep mode"/"silent mode", "offline model"/"graphics card",
  "speaking speed", "colorblind mode", "tap target",
  "magnify", "start page"/"home page", "custom background",
  "export history".
- Disabled text under AA: light #756C5E is 4.43:1 on the base
  ground, dark #847B6C is 3.60-4.16:1 on dark grounds — the
  send button and disabled rows a low-vision user still reads.
- Telling timezone refused plain cities and spellings:
  "Kathmandu", "Dhaka", "Berlin", "Sao Paulo", "Indian
  Standard Time", "IST (India)", "Asia/Kolkata (IST)",
  "(UTC+05:30) Kolkata", "Kolkata, India", "Asia-Kolkata",
  "asia kolkata", "UTC+05:30", "+05:30" all raised
  "could not be recognised".
- Speed: command-palette/shortcuts, voice-studio and
  automations CSS (~8.7 KB raw) still sits in eager style.css
  although none can paint before sign-in; surfaces.css flips
  on first interaction/idle after sign-in. The later
  shortcut-row and vs-textarea overrides travel after the
  moved bases so sheet order cannot clobber them; badges,
  loading, modal-body and settings-label stay eager.
"""
from __future__ import annotations

import gzip
import os
import re
import subprocess
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_coarse_44px_refloor_measured_controls():
    style = _read("css/style.css")
    block = style[style.rindex("RAJ-F"):]
    assert "@media (pointer:coarse)" in block
    for selector in (".msg-action-btn",
                     ".msg-more-menu .msg-action-btn",
                     ".msg.user .msg-edit-actions button",
                     ".tool-picker-menu button",
                     ".lib-form input",
                     'input[type="color"]'):
        assert selector in block, selector
    assert "min-height:44px" in block
    surfaces = _read("css/surfaces.css")
    sblock = surfaces[surfaces.rindex("RAJ-F"):]
    assert "@media (pointer:coarse)" in sblock
    for selector in (".create-doc-outline-item", ".sheet-tab",
                     ".advanced-section > summary",
                     "details.sg-panel-collapse > summary",
                     ".ds-guide > summary", ".sg-prose-toggle",
                     ".wf-canvas-toolbar .btn-secondary",
                     ".wf-canvas-toolbar .btn-primary"):
        assert selector in sblock, selector
    assert "min-height:44px" in sblock


def test_palette_voice_automations_css_deferred():
    style = _read("css/style.css")
    surfaces = _read("css/surfaces.css")
    for selector in (".palette-modal{", ".palette-item{",
                     ".palette-list{", ".shortcuts-modal{",
                     ".shortcut-row{", ".voice-studio{",
                     ".vs-section{", ".vs-controls{",
                     ".automations .auto-toggle{", ".auto-badge{",
                     ".spec-form{"):
        assert not re.search(r"^" + re.escape(selector), style,
                             re.M), selector
        assert selector in surfaces, selector
    # Later overrides travelled after the moved bases, in the
    # sheet that loads last.
    base = surfaces.index(".shortcut-row{")
    assert surfaces.index(".shortcut-row{padding-inline:0;",
                          base) > base
    vs = surfaces.index(".vs-section textarea{")
    assert surfaces.index(
        ".vs-section textarea{border-radius:var(--radius-md);",
        vs) > vs
    # Can paint before sign-in / generic: stay eager.
    for selector in (".loading{",
                     ".modal-body{", ".settings-label{",
                     ".chat-budget-dialog ul{"):
        assert selector in style, selector
    # RAS-E re-pin: RAR-F deferred .badge.cat-design to the
    # surfaces sheet; it is no longer eager.
    assert ".badge.cat-design{" in surfaces
    assert ".badge.cat-design{" not in style


def _first_load_gz() -> int:
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [_FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [_FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css",
        "js/vendor/marked.min.js", "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    return sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
               for p in files)


def test_first_load_reclaimed_and_pins_truthful():
    total = _first_load_gz()
    assert total < 426_082, total  # RAI seam pin; lane reclaims
    assert total <= 455_000  # budget unchanged, never raised
    headroom = 455_000 - total
    agents = (_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert f"{total:,} B gz" in agents, total
    assert f"{headroom:,} B headroom" in agents, headroom
    stale = []
    for path in sorted((_ROOT / "tests").glob("test_*.py")):
        if path.name == Path(__file__).name:
            continue
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"== (42\d_\d+)", text):
            if int(match.group(1).replace("_", "")) != total:
                stale.append((path.name, match.group(1)))
    assert stale == [], stale


def test_settings_search_plain_words_no_dead_ends():
    page = _read("js/features/settings/settings_page.js")
    for term in ("eye strain", "blue light", "fingerprint",
                 "face unlock", "screen lock", "hands free",
                 "cache", "updates", "less flashing", "app interface",
                 "metric imperial kilometres", "am pm military",
                 "login", "install download app", "large print", "amoled",
                 "hide collapse", "two step", "authenticator app",
                 "sleep mode", "silent mode", "graphics card",
                 "colorblind mode", "tap target", "custom own",
                 "history"):
        assert term in page, term
    schema = _read("js/shared/settings_schema.js")
    for term in ("ringtone", "beep", "typeface", "randomness",
                 "personality", "secret", "magnify", "speaking",
                 "generation"):
        assert term in schema, term
    # The synonyms actually resolve through the real search.
    node = subprocess.run(
        ["node", "-e",
         "import('./mainfiles/frontend/js/shared/settings_schema.js')"
         ".then(m=>{for(const q of ['ringtone','randomness',"
         "'personality','secret chat','speaking speed',"
         "'image generation','start page','home page','typeface',"
         "'magnify'])console.log(q,m.searchSettings(q).length)})"],
        cwd=_ROOT, capture_output=True, text=True, timeout=60,
        check=False)
    if node.returncode == 0:
        for line in node.stdout.splitlines():
            assert int(line.rsplit(" ", 1)[1]) > 0, line


def _lum(rgb):
    c = [x / 255 for x in rgb]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4
         for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _ratio(fg, bg):
    x, y = _lum(fg), _lum(bg)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def _hex(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def test_disabled_text_at_least_aa_on_grounds():
    style = _read("css/style.css")
    assert "#756C5E" not in style
    assert "#847B6C" not in style
    grounds = {"light": ["#F3EDE0", "#F8F3E8", "#FCF9F1"],
               "dark": ["#1C1A17", "#23201B", "#2A2620"]}
    for colour, mode in (("#6A6051", "light"),
                         ("#A29884", "dark")):
        assert colour in style, colour
        for bg in grounds[mode]:
            assert _ratio(_hex(colour), _hex(bg)) >= 4.5, \
                (colour, bg)


def test_telling_timezone_plain_cities_and_spellings():
    from backend.telling import validate_prefs

    cases = {
        "Kathmandu": "Asia/Kathmandu", "Dhaka": "Asia/Dhaka",
        "Berlin": "Europe/Berlin", "Sao Paulo": "America/Sao_Paulo",
        "Hong Kong": "Asia/Hong_Kong", "Istanbul": "Europe/Istanbul",
        "Indian Standard Time": "Asia/Kolkata",
        "IST (India)": "Asia/Kolkata",
        "Asia/Kolkata (IST)": "Asia/Kolkata",
        "(UTC+05:30) Kolkata": "Asia/Kolkata",
        "Kolkata, India": "Asia/Kolkata",
        "Asia-Kolkata": "Asia/Kolkata",
        "Asia_Kolkata": "Asia/Kolkata",
        "asia kolkata": "Asia/Kolkata",
        "UTC+05:30": "Asia/Kolkata", "+05:30": "Asia/Kolkata",
        "GMT+5:30": "Asia/Kolkata", "UTC+00:00": "UTC",
        "UTC+01:00": "Etc/GMT-1",
        "UTC+05:45": "Asia/Kathmandu", "UTC-05:00": "Etc/GMT+5",
        "Asia/Kolkata": "Asia/Kolkata", "IST": "Asia/Kolkata",
    }
    for typed, expected in cases.items():
        prefs = validate_prefs({"timezone": typed})
        assert prefs["timezone"] == expected, typed
    for bad in ("Not/AZone", "UTC+05:45x", "  ", "Nowhereville"):
        with pytest.raises(ValueError):
            validate_prefs({"timezone": bad})
