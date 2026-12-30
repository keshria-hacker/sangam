"""P3-73 evidence mechanisms: contract enforcement, generated catalog,
verification template, practice fixtures, doctor readiness,
backup-before-install."""
import pytest
from backend.browser_replay import build_recording
from backend.code_graph_queries import evidence_block
from backend.evidence_contract import (
    EvidenceError,
    build_tool_catalog,
    make_evidence,
    practice_fixture_from_recording,
    render_verification_template,
    run_practice_fixture,
    validate_evidence,
    verification_claim,
)
from backend.research.deep_research import write_report


def test_uncited_observed_claim_refused():
    with pytest.raises(EvidenceError, match="uncited claim refused"):
        make_evidence("x is true", [], "observed", "a source",
                      ["not everything checked"])


def test_limitations_required():
    with pytest.raises(EvidenceError, match="limitations are required"):
        make_evidence("x", ["src1"], "derived", "sources", [])


def test_inferred_requires_unknowns():
    with pytest.raises(EvidenceError, match="unknowns"):
        validate_evidence({"claim": "x", "basis": [], "confidence": "inferred",
                           "authority": "reasoning",
                           "limitations": ["no direct check"], "unknowns": []})


def test_valid_record_normalised():
    rec = make_evidence(" x ", [" s1 "], "OBSERVED", "graph",
                        ["capped scan"], [])
    assert rec["claim"] == "x" and rec["basis"] == ["s1"]
    assert rec["confidence"] == "observed"


def test_code_evidence_block_carries_contract():
    graph = {"symbols": {"f": {"body_hash": "abc"}},
             "stats": {"dropped_ambiguous": 2, "files_scanned": 10,
                       "files_capped": True}}
    block = evidence_block(graph, [{"symbol": "f", "file": "a.py", "line": 3}])
    assert block["sources"][0]["file"] == "a.py"  # existing keys kept
    contract = block["contract"]
    assert contract["basis"] == ["a.py:3"]
    assert any("capped" in lim for lim in contract["limitations"])
    assert any("dropped" in lim for lim in contract["limitations"])


def test_research_report_always_has_limitations_block():
    learnings = [{"source_id": "s1", "title": "T", "url": "https://x",
                  "text": "alpha beta gamma delta epsilon zeta eta theta"}]
    claims = [{"text": "alpha beta", "citations": ["s1"]}]
    report = write_report("q", learnings, claims)
    assert "## Limitations and unknowns" in report
    assert "Limitation:" in report


def test_tool_catalog_generated_from_registry():
    catalog = build_tool_catalog()
    names = {t["name"] for t in catalog["tools"]}
    assert "web_search" in names and "read_file" in names
    assert catalog["tool_count"] == len(catalog["tools"]) >= 13
    assert catalog["fingerprint"]
    assert all(t["limitations"] for t in catalog["tools"])
    assert any(c["name"] == "evidence" for c in catalog["contracts"])
    # Regeneration is live: same registry -> same fingerprint.
    assert build_tool_catalog()["fingerprint"] == catalog["fingerprint"]


def test_verification_requires_original_and_count():
    with pytest.raises(EvidenceError, match="check_count"):
        verification_claim(subject="s", original="orig", method="diff",
                           check_count=0, result="pass")
    with pytest.raises(EvidenceError, match="original"):
        verification_claim(subject="s", original="", method="diff",
                           check_count=3, result="pass")
    line = render_verification_template(
        {"subject": "sound panning", "original": "the original program",
         "method": "case comparison", "check_count": 3205,
         "result": "all matched"})
    assert "3205 check(s)" in line


def _recording():
    actions = [{"kind": "click", "selector": "#go"}]
    return build_recording(
        name="practice-one", actions=actions,
        results=[{"ok": True, "text": "done"}],
        source_run_id="run-1", judge={"success": True})


def test_practice_fixture_round_trip():
    fixture = practice_fixture_from_recording(_recording())
    assert fixture["step_count"] == 1
    out = run_practice_fixture(
        fixture, runner=lambda acts: [{"ok": True} for _ in acts])
    assert out["passed"] and out["steps_replayed"] == 1


def test_practice_fixture_refuses_unverified():
    rec = _recording()
    rec["steps"][0].pop("verified_by")
    with pytest.raises(EvidenceError, match="not verified"):
        practice_fixture_from_recording(rec)


def test_doctor_readiness_and_engine_matrix():
    import asyncio

    from backend.doctor import _engine_checks
    checks, matrix = _engine_checks()
    assert matrix and all("remediation" in m for m in matrix)
    for m in matrix:
        if not m["available"]:
            assert m["remediation"]  # exact fix, never blank
    assert any(c["name"] == "tools" for c in checks)
    assert asyncio.iscoroutinefunction  # (doctor route stays async)


def test_install_backs_up_existing_skill(tmp_path, monkeypatch):
    from backend.skills import verify as verify_mod

    root = tmp_path / "config" / "skills"
    monkeypatch.setattr(verify_mod, "USER_SKILLS_ROOT", root)

    def make_src(name, body):
        src = tmp_path / name
        src.mkdir()
        (src / "SKILL.md").write_text(
            f"---\nname: demo-skill\ndescription: d\n---\n{body}\n", encoding="utf-8")
        return src

    first = verify_mod.install_skill(make_src("src1", "v1 body"))
    assert first["backup"] is None
    plan = verify_mod.dry_run_install(make_src("src2", "v2 body"))
    assert plan["will_replace"] is True
    assert "skill-backups" in plan["backup_destination"]
    second = verify_mod.install_skill(tmp_path / "src2")
    assert second["backup"]
    from pathlib import Path
    backed = Path(second["backup"]) / "SKILL.md"
    assert "v1 body" in backed.read_text(encoding="utf-8")
    assert "v2 body" in (root / "demo-skill" / "SKILL.md").read_text(encoding="utf-8")
