"""README/docs are human-readable, depth behind links.

Line caps re-pinned 2026-12-26 (refine lane H): the owner
ordered a detailed README on 2026-12-25, superseding the
200-line cap (788 lines now); docs index is 127 lines.
Caps still guard against unbounded bloat.
"""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]

def _links(text, base):
    for target in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", text):
        if target.startswith(("http://", "https://", "mailto:")):
            continue
        yield target, (base / target).resolve()

def test_readme_short_and_links_resolve():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert len(text.splitlines()) <= 820  # detailed README, owner order 2026-12-25
    assert "batches 1–" not in text
    assert "docs/ALL_IN_ONE_COVERAGE.md" in text
    assert "docs/planning/CURRENT_STATE.md" in text
    for target, path in _links(text, ROOT):
        assert path.exists(), f"README link broken: {target}"

def test_docs_index_short_and_links_resolve():
    text = (ROOT / "docs/README.md").read_text(encoding="utf-8")
    assert len(text.splitlines()) <= 150  # docs map, 127 lines at 2026-12-26
    assert "batches 1–" not in text
    for target, path in _links(text, ROOT / "docs"):
        assert path.exists(), f"docs/README link broken: {target}"

def test_architecture_header_clean():
    head = (ROOT / "ARCHITECTURE.md").read_text(encoding="utf-8").splitlines()[:5]
    assert "batches 1–" not in "\n".join(head)
    assert "CURRENT_STATE.md" in "\n".join(head)
