"""Phase 3 P3-7: skill-routing regression benchmark (reference #77,
defensive framing).

The case table lives in ``backend.skills.routing_benchmark`` (the
single routing source of truth) and runs against the real scorer
(``code_agent.match_skills`` over the parsed registry skills). A case
passes only when the expected skill is the top-1 match, so any
frontmatter edit that changes routing fails here first.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.skills.routing_benchmark import (  # noqa: E402
    ROUTING_CASES,
    load_routing_skills,
    run_routing_benchmark,
)


def test_all_routing_cases_pass_against_the_real_scorer():
    result = run_routing_benchmark()
    assert result["total"] == len(ROUTING_CASES)
    assert result["total"] >= 30, "benchmark must cover 30+ hint->skill cases"
    assert result["failed"] == 0, f"routing mismatches: {result['failures']}"
    assert result["passed"] == result["total"]


def test_benchmark_covers_every_routable_skill():
    """Every skill match_skills can fire has at least one case.

    The only skill without a case is user-only (invocation: user),
    which match_skills never auto-fires (D-P37-3).
    """
    skills = load_routing_skills()
    routable = {
        s.id for s in skills
        if str(s.invocation).rsplit(".", 1)[-1].lower() != "user"
    }
    covered = {expected for _, expected in ROUTING_CASES}
    assert covered == routable, (
        f"uncovered routable skills: {sorted(routable - covered)}; "
        f"cases for non-routable skills: {sorted(covered - routable)}"
    )
    # And the user-only skill really is excluded from the table.
    user_only = {s.id for s in skills} - routable
    assert user_only == {"coding-standards"}
    assert "coding-standards" not in covered


def test_benchmark_is_not_vacuous_wrong_mapping_fails():
    """A deliberately wrong mapping must fail — the benchmark can catch
    a regression, not just pass by construction."""
    wrong_cases = [(hint, "web-search") for hint, _ in ROUTING_CASES[:5]]
    result = run_routing_benchmark(cases=wrong_cases)
    assert result["failed"] >= 4, f"expected the wrong mapping to fail: {result}"
    assert any(
        f["expected"] == "web-search" and f["got"] != "web-search"
        for f in result["failures"]
    )


def test_benchmark_is_not_vacuous_empty_skill_set_fails_everything():
    result = run_routing_benchmark(skills=[])
    assert result["failed"] == result["total"]
    assert all(f["got"] is None for f in result["failures"])


def test_benchmark_is_deterministic():
    first = run_routing_benchmark()
    second = run_routing_benchmark()
    assert first == second


def test_skill_index_check_passes():
    """scripts/check_skill_index.py exits 0 when index.json is fresh
    (D-P37-7: the checked-in index must match the frontmatter)."""
    proc = subprocess.run(
        [sys.executable, str(_ROOT / "scripts" / "check_skill_index.py")],
        check=False, capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_skill_index_matches_discovery():
    """index.json lists exactly the skills discovery scans."""
    import json

    from backend.skills.discovery import discover_skills

    index = json.loads(
        (_ROOT / "mainfiles" / "backend" / "skills" / "index.json")
        .read_text(encoding="utf-8")
    )
    discovered = discover_skills(_ROOT, loaded_ids=set(), enabled_packs=set())
    parseable = {
        s["id"] for s in discovered["skills"] if s["status"] != "unparseable"
    }
    assert {s["id"] for s in index["skills"]} == parseable
    assert index["generated_by"] == "scripts/check_skill_index.py"
    for entry in index["skills"]:
        assert entry["triggers"] is not None and entry["tags"] is not None
