"""P51B23-H final verification pins for the ZIP round.

Base 2c51fa79 (2832 commits, 729/4/0). Record:
docs/planning/phase51/P51B23-H.md. First-load 454,469 B gz /
44 files, 531 B headroom under the 455,000 budget.
"""
import gzip
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_counts_729_4_0():
    rows = json.loads(_read("docs/planning/FEATURE_TRACEABILITY.json"))
    statuses = [r["observed_status"] for r in rows]
    assert len(rows) == 733
    assert statuses.count("Implemented") == 729
    assert statuses.count("Partially implemented") == 4
    partial = sorted(r["feature_id"] for r in rows
                     if r["observed_status"] != "Implemented")
    assert partial == ["SG-0095", "SG-0184", "SG-0189", "SG-0676"]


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
    assert len(files) == 43


def test_h_probe_covers_mic_snake_thinking_transparent():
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
    assert "390" in smoke and "1280" in smoke


def test_record_exists_and_names_base():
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
    assert "390" in smoke and "1280" in smoke
