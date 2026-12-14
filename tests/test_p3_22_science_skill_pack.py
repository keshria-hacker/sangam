"""Phase 3 P3-22: scientific skill pack (reference #7,
K-Dense-AI/scientific-agent-skills, MIT, ADAPT P1 + TOOLKIT).

Proves the pack, the validation-checklist pattern, and the research
pipeline wiring — with non-vacuity throughout: a checklist that
fails blocks the step, an invalid skill file fails the validator,
and a mutant with a checklist removed fails the gate.
"""
from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import pytest
import yaml

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import backend.api_routes.memory_research_routes as research_routes  # noqa: E402,F401
import backend.api_routes.notebooks_routes  # noqa: E402,F401
from backend.config import settings  # noqa: E402
from backend.database import Base, get_engine, reset_engine_for_testing  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.research.deep_research import (  # noqa: E402
    validate_report_checklist,
    write_report,
)
from backend.skills.checklist import (  # noqa: E402
    MIN_CHECKLIST_ITEMS,
    checklist_items_for_skill,
    parse_validation_checklist,
    validate_step,
)
from backend.skills.routing_benchmark import (  # noqa: E402
    ROUTING_CASES,
    run_routing_benchmark,
)
from backend.skills.verify import run_skill_checks  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PACK_ROOT = (
    _ROOT / "mainfiles" / "backend" / "skills" / "packs" / "science-essentials"
)
PACK_SKILLS = PACK_ROOT / "skills"

NEW_SKILL_IDS = [
    "statistical-analysis",
    "network-analysis",
    "publication-figures",
    "large-scale-processing",
    "exploratory-data-analysis",
    "hypothesis-generation",
    "scientific-brainstorming",
    "evidence-traceable-writing",
    "citation-management",
    "scientific-document-processing",
]
EXISTING_SKILL_IDS = [
    "literature-review",
    "data-analysis",
    "citation-hygiene",
    "science-lit-review",
    "citation-verify",
]
ALL_PACK_SKILLS = EXISTING_SKILL_IDS + NEW_SKILL_IDS

# The evidence-traceable-writing checklist items, by machine key —
# the contract the report gate evaluates (D-P322-4).
ETW_KEYS = {
    "claims-cited",
    "citations-checked",
    "unsupported-flagged",
    "conflicts-disclosed",
    "thin-evidence-labelled",
    "numbers-traced",
}


# ---------------------------------------------------------------- pack shape


def test_pack_manifest_is_1_1_0_with_15_skills_and_templates():
    manifest = yaml.safe_load((PACK_ROOT / "pack.yaml").read_text(encoding="utf-8"))
    assert manifest["name"] == "science-essentials"
    assert manifest["version"] == "1.1.0"
    assert sorted(manifest["skills"]) == sorted(ALL_PACK_SKILLS)
    assert len(manifest["skills"]) == 15
    for skill_id in ALL_PACK_SKILLS:
        skill_md = PACK_SKILLS / skill_id / "SKILL.md"
        assert skill_md.is_file(), f"missing SKILL.md for {skill_id}"
    for template in ("research-report.md", "literature-synthesis.md"):
        path = PACK_ROOT / "templates" / template
        assert path.is_file(), f"missing pack template {template}"
        assert len(path.read_text(encoding="utf-8").strip()) > 200


def test_every_pack_skill_carries_a_validation_checklist():
    """Every science-essentials skill has a real checklist (D-P322-3):
    at least MIN_CHECKLIST_ITEMS non-empty unique items."""
    for skill_id in ALL_PACK_SKILLS:
        items = checklist_items_for_skill(skill_id, _ROOT)
        assert len(items) >= MIN_CHECKLIST_ITEMS, skill_id
        texts = [item["item"] for item in items]
        assert len(set(texts)) == len(texts), f"duplicate items in {skill_id}"
        assert all(texts), skill_id


def test_evidence_traceable_writing_checklist_has_machine_keys():
    """Only the pipeline-evaluated skill carries machine keys — and
    exactly the keys the report gate knows (D-P322-10 tripwire)."""
    items = checklist_items_for_skill("evidence-traceable-writing", _ROOT)
    assert len(items) == 6
    assert {item["key"] for item in items} == ETW_KEYS
    for item in items:
        assert item["key"] and item["item"]


def test_other_pack_skills_have_plain_checklist_items():
    """The other skills' items are plain requirements (no machine
    keys) — the generic gate takes evidence by index for them."""
    for skill_id in ALL_PACK_SKILLS:
        if skill_id == "evidence-traceable-writing":
            continue
        items = checklist_items_for_skill(skill_id, _ROOT)
        assert all(item["key"] is None for item in items), skill_id


# ------------------------------------------------------- checklist machinery


def test_checklist_parser_stops_at_next_heading_and_handles_no_section():
    text = """# Skill

## Validation checklist
- [ ] first item
- [x] `some-key`: second item with a key

## Rules
- [ ] not a checklist item
"""
    items = parse_validation_checklist(text)
    assert len(items) == 2
    assert items[0] == {"index": 0, "key": None, "item": "first item"}
    assert items[1] == {"index": 1, "key": "some-key", "item": "second item with a key"}
    assert parse_validation_checklist("# No checklist here\n- [ ] nope\n") == []


def test_generic_gate_full_evidence_completes():
    items = checklist_items_for_skill("evidence-traceable-writing", _ROOT)
    evidence = {item["key"]: True for item in items}
    result = validate_step("evidence-traceable-writing", evidence, _ROOT)
    assert result["complete"] is True
    assert result["passed"] == result["total"] == 6
    assert result["failed"] == []


def test_generic_gate_missing_evidence_fails_and_names_the_item():
    """Non-vacuity: a checklist that fails blocks the step."""
    items = checklist_items_for_skill("evidence-traceable-writing", _ROOT)
    evidence = {item["key"]: True for item in items[:-1]}
    result = validate_step("evidence-traceable-writing", evidence, _ROOT)
    assert result["complete"] is False
    assert [f["key"] for f in result["failed"]] == ["numbers-traced"]
    assert "no evidence supplied" in result["failed"][0]["reason"]


def test_generic_gate_accepts_evidence_by_index_and_dict_form():
    items = checklist_items_for_skill("statistical-analysis", _ROOT)
    evidence = {i: {"passed": True, "note": "checked"} for i in range(len(items))}
    result = validate_step("statistical-analysis", evidence, _ROOT)
    assert result["complete"] is True
    bad = validate_step(
        "statistical-analysis",
        {0: False, **dict.fromkeys(range(1, len(items)), True)},
        _ROOT,
    )
    assert bad["complete"] is False
    assert bad["failed"][0]["index"] == 0


def test_generic_gate_unknown_skill_raises_and_no_checklist_fails_closed():
    with pytest.raises(ValueError, match="Skill not found"):
        validate_step("no-such-skill", {}, _ROOT)
    with tempfile.TemporaryDirectory() as tmp:
        # A skill dir with no checklist section cannot gate a step.
        skill_dir = Path(tmp) / "bare-skill"
        skill_dir.mkdir()
        (skill_dir / "SKILL.md").write_text(
            "---\nid: bare-skill\nname: Bare Skill\n---\n\n# Bare Skill\n",
            encoding="utf-8",
        )
        from backend.skills.checklist import validate_step_for_dir

        result = validate_step_for_dir(skill_dir, {0: True})
        assert result["complete"] is False
        assert "no validation checklist" in result["error"]


def test_generic_gate_mutant_with_checklist_removed_fails():
    """Non-vacuity: remove the checklist from a copy of the skill and
    the gate must fail closed, not pass vacuously."""
    source = (PACK_SKILLS / "evidence-traceable-writing" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    mutant = source.split("## Validation checklist")[0]
    assert "Validation checklist" not in mutant
    with tempfile.TemporaryDirectory() as tmp:
        skill_dir = Path(tmp) / "evidence-traceable-writing"
        skill_dir.mkdir()
        (skill_dir / "SKILL.md").write_text(mutant, encoding="utf-8")
        from backend.skills.checklist import validate_step_for_dir

        result = validate_step_for_dir(
            skill_dir, dict.fromkeys(ETW_KEYS, True)
        )
        assert result["complete"] is False
        assert "no validation checklist" in result["error"]


# ------------------------------------------------------------- validator ext


def test_validator_checklist_check_passes_for_every_pack_skill():
    for skill_id in ALL_PACK_SKILLS:
        result = run_skill_checks(PACK_SKILLS / skill_id)
        check = next(
            c for c in result["checks"] if c["check"] == "validation-checklist"
        )
        assert check["status"] == "passed", f"{skill_id}: {check}"
        assert result["failed"] == 0, f"{skill_id}: {result['checks']}"


def test_validator_checklist_check_fails_on_too_few_or_duplicate_items():
    def _mutant(body: str) -> Path:
        tmp = Path(tempfile.mkdtemp())
        skill_dir = tmp / "mutant-skill"
        skill_dir.mkdir()
        (skill_dir / "SKILL.md").write_text(
            "---\nid: mutant-skill\nname: Mutant Skill\n"
            "description: A mutant skill for testing.\n"
            "category: knowledge\ninvocation: both\n---\n\n"
            "# Mutant Skill\n\n" + body,
            encoding="utf-8",
        )
        return skill_dir

    one_item = _mutant("## Validation checklist\n- [ ] only one item\n")
    check = next(
        c for c in run_skill_checks(one_item)["checks"]
        if c["check"] == "validation-checklist"
    )
    assert check["status"] == "failed"
    assert "only 1 checklist item" in check["detail"]

    dupes = _mutant(
        "## Validation checklist\n- [ ] same item\n- [ ] same item\n"
    )
    check = next(
        c for c in run_skill_checks(dupes)["checks"]
        if c["check"] == "validation-checklist"
    )
    assert check["status"] == "failed"
    assert "duplicate" in check["detail"]

    absent = _mutant("## Process\n- [ ] not a checklist\n")
    check = next(
        c for c in run_skill_checks(absent)["checks"]
        if c["check"] == "validation-checklist"
    )
    assert check["status"] == "skipped"


# ------------------------------------------------------------ report gate


_MARS_LEARNINGS = [
    {
        "source_id": "src-1",
        "text": "The Mars rover drilled into the crater floor and found water ice mixed with clay minerals beneath the surface layer of dust.",
    },
    {
        "source_id": "src-2",
        "text": "Independent analysis of the rover samples confirms water ice in the clay minerals matching the crater floor readings.",
    },
]


def test_report_gate_happy_path_completes():
    claims = [
        {"text": "The Mars rover found water ice in the crater floor.", "citations": ["src-1"]},
        {"text": "Independent analysis confirms water ice in the samples.", "citations": ["src-2"]},
    ]
    report = write_report("Mars rover", _MARS_LEARNINGS, claims)
    gate = validate_report_checklist(report, _MARS_LEARNINGS, claims)
    assert gate["complete"] is True
    assert gate["passed"] == gate["total"] == 6
    assert gate["skill_id"] == "evidence-traceable-writing"


def test_report_gate_flagged_unsupported_claim_still_passes():
    """SG-0302 preserved: an unsupported claim that is properly
    flagged (and still rendered) passes the gate — the gate enforces
    the flagging, it does not newly block unsupported claims."""
    claims = [
        {"text": "The rover budget was approved by parliament.", "citations": ["src-2"]},
    ]
    report = write_report("Mars rover", _MARS_LEARNINGS, claims)
    assert "not supported by its citation" in report
    gate = validate_report_checklist(report, _MARS_LEARNINGS, claims)
    assert gate["complete"] is True


def test_report_gate_mutants_each_fail_their_own_item():
    """Non-vacuity: one mutant per checklist item, each failing
    exactly the item it breaks."""
    unsupported = [
        {"text": "The rover budget was approved by parliament.", "citations": ["src-2"]},
    ]
    flagged = write_report("Mars rover", _MARS_LEARNINGS, unsupported)
    # Strip the whole Evidence status section: the unsupported claim
    # is no longer flagged.
    stripped = flagged.split("## Evidence status")[0]
    gate = validate_report_checklist(stripped, _MARS_LEARNINGS, unsupported)
    assert gate["complete"] is False
    assert [f["key"] for f in gate["failed"]] == ["unsupported-flagged"]

    # Invent a citation id that resolves nowhere.
    invented = flagged.replace("[src-2]", "[src-2], [src-invented]")
    gate = validate_report_checklist(invented, _MARS_LEARNINGS, unsupported)
    assert gate["complete"] is False
    assert [f["key"] for f in gate["failed"]] == ["citations-checked"]

    # Thin evidence without its provisional label.
    thin = [
        {"source_id": "s1", "text": "Rovers explore planets and send data back to Earth for study."},
    ]
    thin_claims = [
        {"text": "Rovers explore planets and send data back.", "citations": ["s1"]},
    ]
    thin_report = write_report("Rovers", thin, thin_claims)
    assert "Evidence is thin" in thin_report
    # Strip whichever line carries the thin-evidence label (the report
    # renders it as a "- Limitation: Evidence is thin: ..." line).
    unlabelled = "\n".join(
        line for line in thin_report.splitlines()
        if "Evidence is thin" not in line
    )
    assert "Evidence is thin" not in unlabelled
    gate = validate_report_checklist(unlabelled, thin, thin_claims)
    assert gate["complete"] is False
    assert [f["key"] for f in gate["failed"]] == ["thin-evidence-labelled"]

    # A conflict the report does not disclose.
    conflicting = [
        {"source_id": "a", "text": "Study one shows the treatment improves recovery time for patients after surgery.", "claim_key": "treatment-works", "stance": "supports"},
        {"source_id": "b", "text": "Study two shows the treatment worsens recovery time for patients after surgery.", "claim_key": "treatment-works", "stance": "contradicts"},
    ]
    conflict_claims = [
        {"text": "The treatment improves recovery time for patients.", "citations": ["a"]},
    ]
    conflict_report = write_report("Treatment", conflicting, conflict_claims)
    assert "Conflict on treatment-works" in conflict_report
    undisclosed = conflict_report.replace(
        "- Conflict on treatment-works: sources disagree — [a] support it, "
        "[b] contradict it. Both positions are cited below.\n",
        "",
    )
    gate = validate_report_checklist(undisclosed, conflicting, conflict_claims)
    assert gate["complete"] is False
    assert [f["key"] for f in gate["failed"]] == ["conflicts-disclosed"]

    # A number on a Findings line with its citation stripped.
    bare_number = flagged.replace(
        "- The rover budget was approved by parliament. [src-2]",
        "- The rover budget was approved by parliament. It cost 42 million dollars.",
    )
    gate = validate_report_checklist(bare_number, _MARS_LEARNINGS, unsupported)
    assert gate["complete"] is False
    assert [f["key"] for f in gate["failed"]] == ["numbers-traced"]

    # A claim citing no retrieved source at all. The hand-built
    # report flags it properly, so only claims-cited fails — the
    # flagging itself is correct.
    uncited = [{"text": "The rover found water ice.", "citations": []}]
    flagged_uncited = (
        "## Findings\n\n- The rover found water ice.\n\n"
        "## Evidence status\n\n"
        '- Claim not supported by its citation: "The rover found water ice." '
        "— Claim cites no source. Review before relying on it.\n"
    )
    gate = validate_report_checklist(
        flagged_uncited, _MARS_LEARNINGS, uncited
    )
    assert gate["complete"] is False
    assert [f["key"] for f in gate["failed"]] == ["claims-cited"]


# ------------------------------------------------- routing + index neighbours


def test_routing_benchmark_covers_all_new_skills_and_passes():
    result = run_routing_benchmark()
    # P3-56: +3 cases (diagnosing-bugs, glossary, ponytail), 53 -> 56.
    # P3-60: +1 case (behaviour-contract), 56 -> 57.
    assert result["total"] == len(ROUTING_CASES) == 60  # P17: +3 P16-REF engineering skill cases
    assert result["failed"] == 0, f"routing mismatches: {result['failures']}"
    assert result["passed"] == result["total"]
    covered = {expected for _, expected in ROUTING_CASES}
    assert set(NEW_SKILL_IDS) <= covered


def test_skill_index_includes_new_skills_and_check_passes():
    index = json.loads(
        (_ROOT / "mainfiles" / "backend" / "skills" / "index.json")
        .read_text(encoding="utf-8")
    )
    # Coordinator (2026-12-10, P3-54): the engineering pack gained
    # `diagnosing-bugs` + `glossary`, so the index count moves 39 -> 41
    # (P3-22 precedent — the pin moves when skills are added).
    # P3-56: the engineering pack gains `ponytail`, 41 -> 42.
    # P3-60: the engineering pack gains `behaviour-contract`, 42 -> 43.
    assert len(index["skills"]) == 46  # P16-REF +3 engineering skills
    by_id = {s["id"]: s for s in index["skills"]}
    for skill_id in NEW_SKILL_IDS:
        assert by_id[skill_id]["pack"] == "science-essentials"
        assert by_id[skill_id]["origin"] == "pack"
    proc = subprocess.run(
        [sys.executable, str(_ROOT / "scripts" / "check_skill_index.py")],
        check=False, capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_check_skills_script_passes_for_the_pack():
    proc = subprocess.run(
        [sys.executable, str(_ROOT / "scripts" / "check_skills.py"),
         "--pack", "science-essentials"],
        check=False, capture_output=True, text=True, timeout=300,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "skill checks OK (15 skills)" in proc.stdout


# ------------------------------------------------------------- API routes


def _api_client(tmp_path, monkeypatch):
    os.environ["CHROMA_DB_PATH"] = str(tmp_path / "chroma")
    import backend.rag as rag_mod

    importlib.reload(rag_mod)
    rag_mod._client = None
    rag_mod._collection = None
    from backend import memory as memory_mod

    memory_mod.reset_memory_for_testing()
    monkeypatch.setattr(
        settings, "DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"
    )
    reset_engine_for_testing()

    import asyncio

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


@pytest.fixture
def client(tmp_path, monkeypatch):
    return _api_client(tmp_path, monkeypatch)


def _auth_headers(client):
    creds = {"username": "p322_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post("/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def _fake_search(monkeypatch):
    async def fake_search(query, *, provider):
        return [
            {"title": f"Result about {query}", "url": "https://example.com/a",
             "snippet": "alpha beta gamma delta"},
            {"title": "Second source", "url": "https://other.org/b",
             "snippet": "epsilon zeta eta theta"},
        ]

    async def fake_fetch(url):
        return "retrieved full text about the topic " + url

    monkeypatch.setattr(research_routes, "_default_search", fake_search)
    monkeypatch.setattr(research_routes, "_default_fetch", fake_fetch)


def _run_job(client, h, question="What is Sangam?"):
    r = client.post("/api/research/jobs", json={
        "question": question, "breadth": 2, "depth": 2,
        "word_budget": 500}, headers=h)
    assert r.status_code == 201, r.text
    job = r.json()
    r = client.post(f"/api/research/jobs/{job['id']}/run", headers=h)
    assert r.status_code == 200, r.text
    done = r.json()
    assert done["status"] == "done", done
    return done


def test_checklist_endpoints(client, monkeypatch):
    h = _auth_headers(client)
    r = client.get("/api/skills/evidence-traceable-writing/checklist", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["count"] == 6
    assert {item["key"] for item in body["checklist"]} == ETW_KEYS

    r = client.get("/api/skills/no-such-skill/checklist", headers=h)
    assert r.status_code == 404

    # Full evidence completes the step.
    evidence = dict.fromkeys(ETW_KEYS, True)
    r = client.post(
        "/api/skills/evidence-traceable-writing/checklist/validate",
        json={"evidence": evidence}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["complete"] is True

    # One item missing: incomplete, and the failed item is named.
    del evidence["numbers-traced"]
    r = client.post(
        "/api/skills/evidence-traceable-writing/checklist/validate",
        json={"evidence": evidence}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["complete"] is False
    assert [f["key"] for f in r.json()["failed"]] == ["numbers-traced"]

    # Unknown skill 404s; a skill with no checklist fails closed.
    r = client.post(
        "/api/skills/no-such-skill/checklist/validate",
        json={"evidence": {}}, headers=h)
    assert r.status_code == 404
    r = client.post(
        "/api/skills/api-design/checklist/validate",
        json={"evidence": {}}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["complete"] is False
    assert "no validation checklist" in r.json()["error"]


def test_report_route_carries_checklist_and_gate_blocks_on_failure(
    client, monkeypatch,
):
    """Real research-pipeline run using one pack skill: a fake-search
    job, a cited report (gate passes, checklist in the response),
    the flag-not-drop case (still 200), and a monkeypatched failing
    gate (422, report NOT saved)."""
    _fake_search(monkeypatch)
    h = _auth_headers(client)
    done = _run_job(client, h)
    cited = done["citations"][0]
    claim = {"text": "Retrieved full text about the topic", "citations": [cited]}
    r = client.post(
        f"/api/research/jobs/{done['id']}/report",
        json={"claims": [claim]}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["checklist"]["complete"] is True
    assert body["checklist"]["total"] == 6
    assert body["claim_support"][0]["supported"] is True

    # Flag-not-drop preserved at the route: [known, unknown] still 200.
    r = client.post(
        f"/api/research/jobs/{done['id']}/report",
        json={"claims": [dict(claim, citations=[cited, "src-99"])]}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["checklist"]["complete"] is True
    assert r.json()["claim_support"][0]["supported"] is False
    assert "not supported by its citation" in r.json()["report"]

    # A failing gate blocks the step: 422, and the saved report is
    # the previous (passing) one, not the blocked attempt.
    saved_before = client.get(
        f"/api/research/jobs/{done['id']}", headers=h).json()["report"]
    assert saved_before
    monkeypatch.setattr(
        research_routes, "validate_report_checklist",
        lambda *_args, **_kwargs: {
            "skill_id": "evidence-traceable-writing", "complete": False,
            "passed": 5, "total": 6,
            "failed": [{"index": 5, "key": "numbers-traced",
                        "item": "numbers traced", "passed": False,
                        "reason": "number without a citation"}],
            "items": [],
        },
    )
    r = client.post(
        f"/api/research/jobs/{done['id']}/report",
        json={"claims": [claim]}, headers=h)
    assert r.status_code == 422, r.text
    assert "numbers-traced" in r.text
    saved_after = client.get(
        f"/api/research/jobs/{done['id']}", headers=h).json()["report"]
    assert saved_after == saved_before
