"""P51B83-F documentation + structure + tabs/journeys verification.

911 tracked .md re-audited at 63fd6ed5e (batch 82 seam): 0 exact
duplicates, 0 real broken relative links, no tiny files, no file
moved (structure map from batch 76-F in docs/README.md, counts
updated). Current-state docs re-based to batches 1-82 /
63fd6ed5e / first-load 454,109, batch-81 pins kept as history.
122 given links sequential. Tabs/journeys results are recorded
in docs/planning/phase51/P51B83-F.md, not pinned here (live runs).
"""
import os
import re
import subprocess
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_122_sequential_and_current():
    links = _read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|", links, re.M)]
    assert nums == list(range(1, 123))
    assert "count stays 122" in links and "63fd6ed5e" in links
    assert "9cde139c5" in links  # batch-81 seam kept as history
    assert "batches 19–82" in links
    assert "ZIP" in links and "22:00 IST" in links


def test_current_state_docs_agree():
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = _read(rel)
        assert "63fd6ed5e" in text, rel
        assert "9cde139c5" in text, rel  # previous seam as history
        assert "22:00 IST" in text, rel
        assert "729" in text and "4 Partial" in text, rel
    readme = _read("README.md")
    assert "batches 1–82 merged" in readme
    assert "454,109" in readme and "198 JS files" in readme
    assert "1,426 test files" in readme
    assert "journeys 13/14 in all three runs" in readme
    assert "tabs verifier 212 PASS" in readme
    assert "no ZIP right now" not in readme
    hand = _read("docs/planning/HANDOVER.md")
    assert "ZIP delivered" in hand and "superseded" in hand
    assert "454,109" in hand and "1,426" in hand
    arch = _read("ARCHITECTURE.md")
    assert "454,109" in arch and "198 frontend JS" in arch
    assert "1,426 test files" in arch


def test_structure_map_current():
    index = _read("docs/README.md")
    assert "Where every Markdown file lives" in index
    assert "911 tracked" in index and "908 tracked" in index
    assert "904 tracked" in index and "900 tracked" in index
    assert "895 tracked" in index and "890 tracked" in index
    assert "885 tracked" in index and "879 tracked" in index
    assert "No file" in index and "was moved" in index
    for loc in ("docs/planning/", "integration-program/",
                "mainfiles/", "desktop/"):
        assert loc in index


def test_no_real_broken_relative_links():
    try:
        files = subprocess.check_output(
            ["git", "ls-files", "*.md"], cwd=ROOT, text=True,
            stderr=subprocess.DEVNULL).splitlines()
    except (subprocess.CalledProcessError, OSError):
        skip = {".git", ".venv-linux", "node_modules", "test-results"}
        files = [rel for p in ROOT.rglob("*.md")
                 if not skip.intersection((rel := p.relative_to(ROOT).as_posix()).split("/"))]
    # Untracked batch record counts too once written.
    record = "docs/planning/phase51/P51B83-F.md"
    if record not in files and (ROOT / record).exists():
        files.append(record)
    assert len(files) >= 911
    broken = []
    for rel in files:
        text = _read(rel)
        text = re.sub(r"```.*?```", "", text, flags=re.S)
        text = re.sub(r"`[^`]*`", "", text)
        for url in re.findall(r"!?\[[^\]]*\]\(([^)]+)\)", text):
            clean_url = url.strip().split()[0].strip("<>") if url.strip() else ""
            if not clean_url or clean_url.startswith(
                    ("#", "http://", "https://", "mailto:", "data:")):
                continue
            path = urllib.parse.unquote(clean_url.split("#")[0].split("?")[0])
            if not path:
                continue
            target = os.path.normpath(
                str(Path(rel).parent / path))
            if not (ROOT / target).exists():
                broken.append((rel, url))
    assert broken == []
