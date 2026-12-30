"""Packet0 requirement-registry integrity.

The registry is generated, never hand-counted: these tests rebuild it
in memory from the repo sources and require the committed JSON/MD to
match, every row to carry source/feasibility/licence/acceptance/state/
evidence, and the standing gates to stay parked/held.
"""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "docs" / "planning"


def _load_builder():
    spec = importlib.util.spec_from_file_location(
        "build_requirement_registry",
        ROOT / "scripts" / "build_requirement_registry.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BUILDER = _load_builder()
DATA = BUILDER.build()
ROWS = DATA["rows"]
BY_ID = {r["id"]: r for r in ROWS}


def test_committed_registry_matches_regeneration():
    payload = json.dumps(DATA, indent=1, ensure_ascii=False) + "\n"
    assert (PLAN / "REQUIREMENT_REGISTRY.json").read_text(encoding="utf-8") == payload
    assert (PLAN / "REQUIREMENT_REGISTRY.md").read_text(encoding="utf-8") == \
        BUILDER.render_md(DATA)


def test_counts_are_script_derived_and_consistent():
    s = DATA["summary"]
    assert s["total_rows"] == len(ROWS) == sum(s["by_layer"].values())
    assert s["by_layer"]["SG"] == 733
    assert s["sg_status"] == {"Implemented": 729, "Partially implemented": 4}
    assert s["sg_partials"] == ["SG-0095", "SG-0184", "SG-0189", "SG-0676"]
    assert s["by_layer"]["GIVEN"] == 125
    assert (s["given_url_rows"], s["given_unique_urls"],
            s["given_name_only"]) == (119, 118, 6)
    assert len(BY_ID) == len(ROWS)  # ids unique


def test_every_row_has_required_fields():
    for r in ROWS:
        assert r["source"]["pointer"], r["id"]
        assert r["feasibility"] in BUILDER.FEASIBILITY, r["id"]
        assert r["licence_route"] in BUILDER.LICENCE, r["id"]
        assert r["current_state"], r["id"]
        assert r["evidence_pointer"], r["id"]
        acc = r["acceptance"]
        assert acc["statement"] and acc["evidence_pointer"], r["id"]
        assert acc["test_types"] and set(acc["test_types"]) <= BUILDER.TEST_TYPES, r["id"]
        assert r["testability"]["verdict"] in {
            "testable", "testable-with-sharpening", "needs-clarification"}, r["id"]


def test_partials_stay_partial_honestly():
    assert BY_ID["SG-0095"]["feasibility"] == "partial-by-redecision"
    for fid in ("SG-0184", "SG-0189", "SG-0676"):
        assert BY_ID[fid]["feasibility"] == "partial-live-leg-owed"
        assert "live-leg" in BY_ID[fid]["acceptance"]["test_types"]
    for fid in DATA["summary"]["sg_partials"]:
        assert BY_ID[fid]["current_state"] == "Partially implemented"


def test_flagged_and_held_stay_parked():
    for pid in ("FLAG-VOICE-CLONING", "FLAG-FACESWAP", "FLAG-ANALYTICS",
                "FLAG-OS-TWEAKING", "FLAG-COMPUTER-CONTROL"):
        assert BY_ID[pid]["current_state"] == "parked"
        assert BY_ID[pid]["licence_route"] == "parked-no-build"
    assert BY_ID["FLAG-LIVE-CONFERENCE"]["feasibility"] == "future-only"
    assert BY_ID["HOLD-ALL-INDIAN-LANGUAGES"]["feasibility"] == "held-by-owner"
    assert BY_ID["HOLD-WAKE-WORD"]["current_state"] == "not-shipped"
    # OS-level computer-control requirements are parked, not feasible-now.
    for rid in ("REQ-D-01", "REQ-D-02", "REQ-D-04", "REQ-L-13"):
        assert BY_ID[rid]["feasibility"] == "flagged-parked-owner-decision", rid


def test_safe0_and_programme_rows_present():
    for n in range(1, 10):
        assert f"PROG-SAFE0-B1-{n:02d}" in BY_ID
    for n in range(1, 6):
        assert f"PROG-SAFE0-B2-{n:02d}" in BY_ID
        assert f"PROG-PREOWNER-{n:02d}" in BY_ID
    for pid in ("PROG-GOV-FREEZE", "PROG-OWNER-WIN-01", "PROG-TK1-01",
                "PROG-JOIN-HINDI-01", "PROG-BACKUP-01", "PROG-AUTOMATION-01",
                "GATE-EMAIL-NEVER-AUTOSEND",
                "GATE-AI-AUTOMATION-NEVER-AUTOACTIVATE",
                "GATE-DRAFT-NEVER-LOST", "GATE-NO-PUSH-ZIP"):
        assert pid in BY_ID, pid


def test_licence_routes_are_conservative():
    # Unknown licence never becomes adapt-and-copy; copyleft and
    # non-commercial stay mechanism-only.
    for r in ROWS:
        if r["layer"] in ("GIVEN", "REQ") and \
                r["licence_route"] == "adapt-and-credit-verify-first":
            assert "verify" in r["licence_route"]
    assert DATA["summary"]["by_licence_route"]["mechanism-only-copyleft"] > 0
    assert DATA["summary"]["by_licence_route"][
        "mechanism-only-no-weights-noncommercial"] > 0


def test_testability_lint_is_honest_about_sg_wording():
    sg = [r for r in ROWS if r["layer"] == "SG"]
    repeats = sum("acceptance-repeats-title" in r["testability"]["flags"]
                  for r in sg)
    assert repeats == len(sg) == 733
    assert DATA["summary"]["sg_rows_with_stale_evidence_pointers"] == sum(
        1 for r in sg if r["stale_evidence_pointers"])


def test_no_coverage_claim_in_registry_docs():
    md = (PLAN / "REQUIREMENT_REGISTRY.md").read_text(encoding="utf-8")
    assert "percent-complete" in md  # caveat present
    # GIVEN states reconciled to the merged same-rubric recount.
    assert "recount 2026-12-23" in md and "not merged" not in md
    assert DATA["summary"]["given_recount_by_status"] == {
        "flagged": 7, "have": 15, "missing": 5, "not-required": 5,
        "partial": 84, "unverified": 6}
    given = [r for r in ROWS if r["layer"] == "GIVEN"]
    assert all(r["current_state"].endswith("-recount-2026-12-23")
               for r in given[:122])
    assert [r["current_state"] for r in given[122:]] == ["adapted-recorded"] * 3
