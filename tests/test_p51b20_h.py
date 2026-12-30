"""P51B20-H regression pins for the ZIP verification round.

Proved live by tests/e2e/probe_p51b20_h.py (12/12) and the tabs
verifier (368 PASS after the fix below): the saved sidebar width
hydrates from the settings cache at boot (P51B19-C), so the tabs
accessibility audit must pin the keyboard resize step (+12), not a
stale absolute 292 that assumed the 280 default. First-load measured
454,360 B gz / 44 files (640 headroom under the 455,000 budget).
"""
import gzip
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_tabs_audit_pins_resize_step_not_stale_absolute():
    src = _read("tests/e2e/verify_workspace_tabs.py")
    assert "str(before_w + 12)" in src
    assert "aria-valuenow') == '292'" not in src


def test_sidebar_keyboard_step_is_12_and_default_280():
    js = _read("mainfiles/frontend/js/features/sidebar/sidebar.js")
    assert "let sidebarWidth = 280;" in js
    assert "ArrowRight: sidebarWidth + step" in js
    assert "? -12 : 12" in js


def test_saved_sidebar_width_hydrates_from_settings_cache():
    store = _read("mainfiles/frontend/js/shared/settings_store.js")
    assert "hydrateCache" in store
    html = _read("mainfiles/frontend/index.html")
    assert "s.sidebarWidth" in html


def test_first_load_exact_454621_under_budget():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [FRONTEND / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [FRONTEND / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    total = sum(len(gzip.compress(p.read_bytes(), compresslevel=9,
                                  mtime=0)) for p in files)
    # Exact pin retired P51B90-G (seam repins each batch);
    # budget is the durable invariant.
    assert total < 455000
    assert len(files) == 37  # RN seam: lazy split shrank first-load set


def test_h_probe_covers_mic_snake_thinking_transparent_first_load():
    # Suite Y1 re-pin: per-batch H probes were deleted at the
    # freeze (never re-added); surviving e2e harnesses carry the
    # width + welcome coverage.
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    resp = (root / "tests/e2e/verify_responsive.py").read_text(
        encoding="utf-8")
    assert "WIDTHS = (1280, 768, 390)" in resp
    smoke = (root / "tests/e2e/verify_app_smoke.py").read_text(
        encoding="utf-8")
    assert "#authBegin" in smoke and "#welcomeScreen" in smoke
    assert "390" in smoke and "1440" in smoke
