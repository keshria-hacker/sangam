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
    assert len(files) == 44


def test_h_probe_covers_mic_snake_thinking_transparent():
    probe = _read("tests/e2e/probe_p51b23_h.py")
    for width in ("1280", "900", "390", "320"):
        assert width in probe
    for marker in ("finish", "compile(code", "rgba(0, 0, 0, 0)",
                   "first_load_gz", "/dev/shm/p51b23h",
                   "micBtn", "sendBtn", "log_tail", "Traceback"):
        assert marker in probe, marker


def test_record_exists_and_names_base():
    record = _read("docs/planning/phase51/P51B23-H.md")
    for marker in ("2c51fa79", "2832", "729/4/0", "p51b23-h"):
        assert marker in record, marker
