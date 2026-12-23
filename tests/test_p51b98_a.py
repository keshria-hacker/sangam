"""P51B98-A: #97's 30 skills individually audited + plan-parse defects.

Probed at base in plan_annotation.parse_plan_steps (the Plannotator
overlap surface): an "## Explanation" heading hijacked the plan
section ("plan" substring), a loose Markdown list (blank lines
between items) truncated to its first step, and checkbox markers
("[ ]"/"[x]") leaked into step text.
"""

from pathlib import Path

from backend.plan_annotation import parse_plan_steps

ROOT = Path(__file__).resolve().parents[1]

NAMES_30 = [
    "Superpowers", "Addy Osmani Skills", "CLI-Anything",
    "Chrome DevTools", "Agent Browser", "Plannotator",
    "Awesome DESIGN.md", "Impeccable", "Hallmark", "Astryx",
    "Stitch Skills", "Modern Web Guidance", "HyperFrames",
    "Humanizer", "Opuscar", "AutoClip", "FFmpeg Skill",
    "Instagram Agent", "Firecrawl", "Archify", "Last 30 Days",
    "Marketing Skills", "Obsidian Skills", "Claude SEO",
    "Anthropic Skills", "gstack", "Caveman", "Claude-Mem",
    "Security Audit", "BugHunter",
]


def _texts(text):
    return [s["text"] for s in parse_plan_steps(text)]


def test_explanation_heading_does_not_hijack_plan():
    text = ("## Explanation\n- not a step\n- also not\n\n"
            "## Plan\n1. Real one\n2. Real two")
    assert _texts(text) == ["Real one", "Real two"]


def test_planning_heading_still_counts():
    assert _texts("## Planning\n1. A\n2. B") == ["A", "B"]


def test_loose_list_blank_lines_do_not_truncate():
    text = "## Plan\n1. First\n\n2. Second\n\n3. Third"
    assert _texts(text) == ["First", "Second", "Third"]


def test_blank_line_then_prose_still_ends_list():
    text = "## Plan\n1. A\n\nSome prose.\n2. Not a step"
    assert _texts(text) == ["A"]


def test_checkbox_markers_stripped():
    text = "## Plan\n- [ ] Do alpha\n- [x] Do beta"
    assert _texts(text) == ["Do alpha", "Do beta"]


def test_notes_list_after_plan_still_ignored():
    text = "## Plan\n1. A\n2. B\n\n## Notes\n- ignore"
    assert _texts(text) == ["A", "B"]


def test_all_30_names_audited_in_record_and_req_row():
    record = (ROOT / "docs/planning/phase51/P51B98-A.md").read_text(encoding="utf-8")
    req = (ROOT / "docs/planning/requirements/"
           "REQ-A-GIVEN-PROJECTS.md").read_text(encoding="utf-8")
    assert len(NAMES_30) == 30
    for name in NAMES_30:
        assert name in record, name
        assert name in req, name
    assert "none individually audited" not in req
