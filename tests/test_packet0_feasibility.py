"""Packet 0 Lane K: feasibility matrix + requirement-count integrity."""
from __future__ import annotations

import collections
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKET0 = ROOT / "docs/planning/packet0"


def _doc():
    return json.loads((PACKET0 / "FEASIBILITY_MATRIX.json")
                      .read_text(encoding="utf-8"))


def test_matrix_integrity_and_evidence_paths():
    doc = _doc()
    rows = doc["clusters"]
    assert len(rows) == 30
    assert len({r["id"] for r in rows}) == 30
    verdicts = collections.Counter(r["verdict"] for r in rows)
    assert verdicts == {"feasible-now": 3, "feasible-with-work": 20,
                        "blocked-flagged": 3, "not-feasible": 4}
    for r in rows:
        assert r["verdict"] in doc["meta"]["verdicts"]
        assert r["effort"] in doc["meta"]["efforts"]
        for field in ("cluster", "licence_route", "acceptance_test",
                      "current_state", "source"):
            assert r[field].strip(), (r["id"], field)
        assert r["evidence_paths"]
        for p in r["evidence_paths"]:
            assert (ROOT / p).exists(), (r["id"], p)


def test_flagged_and_refused_clusters_stay_parked():
    by_id = {r["id"]: r for r in _doc()["clusters"]}
    for cid in ("F07", "F26", "F30"):
        assert by_id[cid]["verdict"] == "blocked-flagged"
    for cid in ("F09", "F13", "F19", "F28"):
        assert by_id[cid]["verdict"] == "not-feasible"
    assert "weights" in by_id["F28"]["cluster"]


def test_requirement_counts_script_verified():
    trace = json.loads((ROOT / "docs/planning/FEATURE_TRACEABILITY.json")
                       .read_text(encoding="utf-8"))
    assert collections.Counter(x["observed_status"] for x in trace) == {
        "Implemented": 729, "Partially implemented": 4}
    reqb = (ROOT / "docs/planning/requirements/REQ-B-BIG-APPS.md") \
        .read_text(encoding="utf-8")
    assert len(re.findall(r"^\| ([A-J]\d+) \|", reqb, re.M)) == 59
    given = (ROOT / "docs/planning/ALL_GIVEN_LINKS.md") \
        .read_text(encoding="utf-8")
    assert len(re.findall(r"^\| (\d+) \|", given, re.M)) == 122
    recount = _doc()["meta"]["recount_verification"]
    assert sum(recount["entries_122"].values()) == 122
    assert recount["unique_projects"] == 117


def test_counter_script_and_doc_agree():
    out = subprocess.run(
        [sys.executable, "scripts/count_feasibility.py"], cwd=ROOT,
        capture_output=True, text=True, check=True).stdout
    assert "clusters: total 30" in out and "integrity: ok" in out
    md = (PACKET0 / "FEASIBILITY.md").read_text(encoding="utf-8")
    for r in _doc()["clusters"]:
        assert f"| {r['id']} |" in md
    assert "678308502" in md and "93/18" in md
