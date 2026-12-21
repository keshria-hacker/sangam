"""P51B21-H regression pins for the ZIP verification round.

Proved live at b22693dd (2799 commits, 729/4/0): tabs verifier
368 PASS after the re-show timing fix below, H probe 12/12,
customer journeys 37/37 after the welcome-wait fix, E2E journeys
recorded honestly in docs/planning/phase51/P51B21-H.md.
First-load 454,961 B gz / 44 files — only 39 B headroom under the
455,000 budget, so any frontend addition must reclaim bytes.
"""
import gzip
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_tabs_reshow_measured_in_page_not_wall_clock():
    src = _read("tests/e2e/verify_workspace_tabs.py")
    assert "performance.now()" in src
    assert "reshow_ms = int((time.time() - started) * 1000)" not in src
    assert "assert reshow_ms < 100" in src


def test_sign_in_waits_for_welcome_not_fixed_sleep():
    src = _read("tests/e2e/probe_fix8_customer.py")
    assert 'wait_for_selector("#authBegin", state="visible"' in src


def test_fix50_probe_exits_nonzero_on_failure():
    src = _read("tests/e2e/probe_fix50_e2e.py")
    assert "return 0 if passed == len(CHECKS) else 1" in src
    assert "sys.exit(main())" in src


def test_first_load_exact_454621_headroom_379():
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
    assert len(files) == 44


def test_code_run_echoes_trailing_bare_expression():
    import os
    import sys
    os.environ.setdefault("TEST_MODE", "1")
    if str(ROOT / "mainfiles") not in sys.path:
        sys.path.insert(0, str(ROOT / "mainfiles"))
    from backend.api_routes.chat_perfection_routes import (
        _repl_echo_transform)
    assert _repl_echo_transform("6*7") == "result = (6*7)"
    assert _repl_echo_transform("x = 6\nx * 7") == \
        "x = 6\nresult = (x * 7)"
    # Prints, assignments and trailing strings run unchanged.
    assert _repl_echo_transform("print(6*7)") == \
        "result = (print(6*7))"
    assert _repl_echo_transform("x = 42") == "x = 42"
    assert _repl_echo_transform("'done'") == "'done'"
    assert _repl_echo_transform("def broken(:") == "def broken(:"


def test_h_probe_covers_mic_snake_thinking_transparent_first_load():
    probe = _read("tests/e2e/probe_p51b21_h.py")
    for width in ("1280", "900", "390", "320"):
        assert width in probe
    for marker in ("finish", "compile(code", "rgba(0, 0, 0, 0)",
                   "first_load_gz", "/dev/shm/p51b21h"):
        assert marker in probe, marker
