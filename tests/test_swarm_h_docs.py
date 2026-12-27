"""Swarm H docs/handover pins: current state, 122 links, deadline."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = {
    "README.md": ROOT / "README.md",
    "docs/README.md": ROOT / "docs/README.md",
    "HANDOVER.md": ROOT / "docs/planning/HANDOVER.md",
    "ALL_GIVEN_LINKS.md": ROOT / "docs/planning/ALL_GIVEN_LINKS.md",
    "PHASE51-PLAN.md": ROOT / "docs/planning/PHASE51-PLAN.md",
    "requirements/README.md": ROOT / "docs/planning/requirements/README.md",
}


def _text(name):
    return DOCS[name].read_text(encoding="utf-8")


def test_no_stale_batch22_current_state():
    for name in DOCS:
        t = _text(name)
        assert "batch 22 running" not in t, name
        assert "batches 1–21 merged at `1731978d`" not in t, name


def test_current_state_deadline_and_hang_fix():
    # P51B87-A: the 18:00 deadline / "no ZIP right now" gate was
    # superseded by the delivered ZIP and trimmed from the READMEs;
    # it survives as history in HANDOVER/PHASE51-PLAN. SB-05
    # (2026-12-23): the short human README and docs map no longer
    # carry the hang-fix hash — they point at CURRENT_STATE, and
    # the anchor stays where the history lives. Durable pins only.
    for name in ("HANDOVER.md", "PHASE51-PLAN.md"):
        assert "7e9753a6" in _text(name), name
    assert "docs/planning/CURRENT_STATE.md" in _text("README.md")
    assert "planning/CURRENT_STATE.md" in _text("docs/README.md")
    for name in ("HANDOVER.md", "PHASE51-PLAN.md"):
        assert "2026-12-21 18:00 IST" in _text(name), name
    assert "no ZIP right now" not in _text("README.md")
    assert "729" in _text("README.md") and "733" in _text("README.md")


def test_all_given_links_123_sequential():
    rows = re.findall(r"^\| (\d+) \|", _text("ALL_GIVEN_LINKS.md"), re.M)
    assert rows == [str(i) for i in range(1, 126)]
    assert "125 given" in _text("requirements/README.md")


def test_traceability_counts_match_docs():
    data = json.loads(
        (ROOT / "docs/planning/FEATURE_TRACEABILITY.json").read_text(encoding="utf-8")
    )
    assert len(data) == 733
    partial = [r["feature_id"] for r in data if r["observed_status"] != "Implemented"]
    assert partial == ["SG-0095", "SG-0184", "SG-0189", "SG-0676"]


def test_key_relative_links_resolve():
    for name, path in DOCS.items():
        for url in re.findall(r"\[[^\]]*\]\(([^)]+)\)", _text(name)):
            clean_url = url.strip().strip("<>").split()[0]
            if clean_url.startswith(("http", "mailto:", "#")):
                continue
            target = clean_url.split("#")[0]
            if target:
                assert (path.parent / target).exists(), (name, url)


def test_123_audit_recorded_in_handover():
    h = _text("HANDOVER.md")
    for s in ("122", "PersonalJarvis = Dodaios", "orca", "A131–A136",
              "no user-visible", "A9/A10"):
        assert s in h, s
    rows = re.findall(r"^\| (\d+) \| [^|]+ \| (https?://[^ |]+)", _text("ALL_GIVEN_LINKS.md"), re.M)
    urls = [u for _, u in rows]
    # #123/#124/#125 (2026-12-27) are new unique URL rows.
    assert len(urls) == 119 and len(set(urls)) == 118
    assert urls.count("https://github.com/stablyai/orca") == 2
