"""P51B29-B: blank tool/skill/case/stage said developer words
("tool is required", "to_stage is required") beside b28 plain
blank search/folder/model words. Plain first-step words now."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_plain_blank_tool_skill_case_stage():
    assert '"Name the tool first."' in _read(
        "mainfiles/backend/api_routes/agent_runtime_routes.py")
    skills = _read("mainfiles/backend/api_routes/skills_v2_routes.py")
    assert '"Name the skill first."' in skills
    assert '"Add at least one test case first."' in skills
    assert '"Choose the step to move to first."' in _read(
        "mainfiles/backend/api_routes/hunt_campaign_routes.py")
    for rel in ("mainfiles/backend/api_routes/agent_runtime_routes.py",
                "mainfiles/backend/api_routes/skills_v2_routes.py",
                "mainfiles/backend/api_routes/hunt_campaign_routes.py"):
        src = _read(rel)
        assert "tool is required" not in src
        assert "skill is required" not in src
        assert "to_stage is required" not in src
