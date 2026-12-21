"""P51B76-F documentation + structure perfection.

879 tracked .md audited: 0 exact duplicates, 0 real broken
relative links (code-span examples excluded), no file moved
(every location conventional/colocated/runtime/dated-record;
structure map in docs/README.md). Current-state docs re-based
to batch 75 f3e50793a, ZIP delivered, owner testing until
2026-12-21 22:00 IST. 122 given links sequential.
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
    assert "count stays 122" in links and "f3e50793a" in links
    assert "ZIP" in links and "22:00 IST" in links


def test_current_state_docs_agree():
    for rel in ("README.md", "docs/README.md",
                "docs/planning/HANDOVER.md", "ARCHITECTURE.md"):
        text = _read(rel)
        assert "22:00 IST" in text, rel
        assert "729" in text and "4 Partial" in text, rel
    readme = _read("README.md")
    assert "batches 1–75 merged" in readme
    assert "no ZIP right now" not in readme
    assert "453,808" in readme and "198 JS files" in readme
    hand = _read("docs/planning/HANDOVER.md")
    assert "ZIP delivered" in hand and "f3e50793a" in hand
    assert "superseded" in hand  # earlier no-ZIP gate kept as history
    arch = _read("ARCHITECTURE.md")
    assert "453,808" in arch and "198 frontend JS" in arch
    assert "1,394 test files" in arch


def test_structure_map_present():
    index = _read("docs/README.md")
    assert "Where every Markdown file lives" in index
    assert "879 tracked" in index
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
        # Isolated test copies are not git repos; walk instead.
        skip = {".git", ".venv-linux", "node_modules", "test-results"}
        files = [str(p.relative_to(ROOT)) for p in ROOT.rglob("*.md")
                 if not skip.intersection(p.relative_to(ROOT).parts)]
    assert len(files) >= 879
    broken = []
    for rel in files:
        text = _read(rel)
        text = re.sub(r"```.*?```", "", text, flags=re.S)
        text = re.sub(r"`[^`]*`", "", text)
        for url in re.findall(r"!?\[[^\]]*\]\(([^)]+)\)", text):
            url = url.strip().split()[0].strip("<>") if url.strip() else ""
            if not url or url.startswith(
                    ("#", "http://", "https://", "mailto:", "data:")):
                continue
            path = urllib.parse.unquote(url.split("#")[0].split("?")[0])
            if not path:
                continue
            target = os.path.normpath(
                os.path.join(os.path.dirname(rel), path))
            if not (ROOT / target).exists():
                broken.append((rel, url))
    assert broken == []
