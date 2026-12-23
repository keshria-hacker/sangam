"""README/docs are short, human-readable, depth behind links."""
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
    assert len(text.splitlines()) <= 200
    assert "batches 1–" not in text
    assert "docs/ALL_IN_ONE_COVERAGE.md" in text
    assert "docs/planning/CURRENT_STATE.md" in text
    for target, path in _links(text, ROOT):
        assert path.exists(), f"README link broken: {target}"

def test_docs_index_short_and_links_resolve():
    text = (ROOT / "docs/README.md").read_text(encoding="utf-8")
    assert len(text.splitlines()) <= 80
    assert "batches 1–" not in text
    for target, path in _links(text, ROOT / "docs"):
        assert path.exists(), f"docs/README link broken: {target}"

def test_architecture_header_clean():
    head = (ROOT / "ARCHITECTURE.md").read_text(encoding="utf-8").splitlines()[:5]
    assert "batches 1–" not in "\n".join(head)
    assert "CURRENT_STATE.md" in "\n".join(head)
