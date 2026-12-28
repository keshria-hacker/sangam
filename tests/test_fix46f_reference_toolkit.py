"""FIX46-F pins: Design Skills Part 08 reference toolkit.

Mechanism-only adaptations in lazy surfaces.css (first-load pin
453,226/455,000 B gz untouched); record in docs/planning/fix46/.
No upstream code, names or branding inside Sangam UI; no React.
"""
import gzip
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
SURF = (FE / "css/surfaces.css").read_text(encoding="utf-8")
SECTION = SURF[SURF.index("/* FIX46-F reference toolkit"):]


def test_input_focus_and_invalid_rings():
    # Border colour alone was the only focus cue (DESIGN.md asks for
    # a visible ring, never colour alone).
    assert "box-shadow:0 0 0 3px rgba(var(--accent-rgb),.22);" in SECTION
    assert "box-shadow:0 0 0 3px rgba(var(--danger-rgb),.22);" in SECTION
    # Search rows owning their ring (FIX18-UI) + composer opt out:
    # no double ring.
    assert ".palette-input-wrap input:focus" in SECTION
    assert ".composer textarea:focus" in SECTION
    assert "input:disabled,select:disabled,textarea:disabled" in SECTION


def test_analytics_tabular_and_grid():
    assert "font-variant-numeric:tabular-nums;" in SECTION
    assert ".abar-track,.abar-fill{border-radius:var(--radius-pill);}" \
        in SECTION
    assert ".analytics-table-scroll thead th{position:sticky;top:0;" \
        in SECTION
    assert ".analytics-table-scroll tbody tr:hover" in SECTION


def test_node_lift_and_press_feedback():
    assert ".wf-node-selected{box-shadow:var(--shadow-2);}" in SECTION
    assert "transform:translateY(1px);" in SECTION


def test_reduced_motion_respected():
    assert "@media (prefers-reduced-motion:reduce){" in SECTION
    assert "input,select,textarea,.abar-fill{transition:none;}" in SECTION


def test_no_kit_branding_in_frontend():
    names = ("mapcn", "evilcharts", "kibo", "tremor", "smoothui",
             "tailark", "origin ui", "react flow", "motion primitives")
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
    # in FIX46-K: later FIX46 merges shrank first load; budget 455k
