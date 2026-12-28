"""FIX46-G pins: reference toolkit 2 (11 UI libraries).

Mechanism-only adaptations in lazy surfaces.css (first-load pin
453,226/455,000 B gz untouched); record + licence table in
docs/planning/fix46/FIX46-G.md. No upstream code, names or branding
inside Sangam UI; no React; no animated backgrounds/glow.
"""
import gzip
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
SURF = (FE / "css/surfaces.css").read_text(encoding="utf-8")
SECTION = SURF[SURF.index("/* FIX46-G reference toolkit 2"):SURF.index("/* FIX46-H design-apps")]


def test_accordion_fade_and_reduced_motion():
    assert "@keyframes sg46g-fade{from{opacity:0;}to{opacity:1;}}" \
        in SECTION
    assert ".tool-tab-body details[open]>:not(summary){" in SECTION
    assert "@media (prefers-reduced-motion:reduce){" in SECTION
    assert "animation:none;" in SECTION


def test_native_control_accent_tint():
    assert 'input[type="checkbox"]' in SECTION
    assert "accent-color:var(--accent);" in SECTION


def test_card_focus_ring_and_summary_hover():
    assert ".hub-card:focus-within,.wf-template-card:focus-within{" \
        in SECTION
    assert "box-shadow:0 0 0 3px rgba(var(--accent-rgb),.18);" \
        in SECTION
    assert ".kn-room>summary:hover" in SECTION
    assert ".tweaks-summary:hover" in SECTION


def test_no_animated_background_or_glow_excess():
    # Calm law: no gradient animation, glow shadows or marquee in
    # this section — only opacity fade + rings.
    for banned in ("linear-gradient", "radial-gradient", "marquee",
                   "background-position", "filter:blur"):
        assert banned not in SECTION, banned


def test_no_kit_branding_in_frontend():
    names = ("react bits", "reactbits", "design minis", "designminis",
             "coss ui", "animate ui", "animate-ui", "magic ui",
             "magicui", "aceternity", "cult ui", "cult-ui",
             "fancy components", "fancycomponents", "meltkit")
    for path in FE.rglob("*"):
        if path.suffix in (".css", ".js", ".html") and \
                "vendor" not in path.parts:
            text = path.read_text(errors="ignore",
                                  encoding="utf-8").lower()
            for name in names:
                assert name not in text, (name, path)


def test_first_load_budget_unchanged():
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
<<<<<<< HEAD
    assert source_gz == 421_455, source_gz  # RAU-B re-pin, shared Show/Hide helper eager (budget 455,000, headroom 33,545 B)
=======
    assert source_gz == 420_096, source_gz  # RAU-F re-pin, artifact/files/privacy CSS deferred (budget 455,000, headroom 34,904 B)
>>>>>>> rau/f
