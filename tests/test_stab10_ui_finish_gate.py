"""Tests enforcing the checkable parts of the UI finish gate (batch 10, D-STAB10-6).

The gate itself is docs/planning/UI_FINISH_GATE.md (thirteen items since
the Phase 3 batch P3-44 added the named harden/clarify/onboard passes as
items 11-13, D-P344-5/D-P344-6; ten items since the polish round added
items 9-10 and the 3-round cap, D-POL-0c; eight items since FIN-2 added
the theme contrast check, D-FIN-2-3). The parts a test can judge are
asserted here; focus order and empty/error/ loading states are checklist
items verified by reading the rendered page, not by assertion — a test
that pretended to judge them would be fixture theatre. Non-vacuity is
proven outside this file, on the stashed baseline (see the batch record
in docs/planning/RESUME.md): this file must fail there (slop checker
unclean, `.style.display` present, responsive checker absent).
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = ROOT / "mainfiles/frontend/css/style.css"
GATE_DOC = ROOT / "docs/planning/UI_FINISH_GATE.md"
RESPONSIVE = ROOT / "tests/e2e/verify_responsive.py"
SKILL = ROOT / ("mainfiles/backend/skills/packs/taste-quality/skills/"
                "review-checklist/SKILL.md")

# The twelve surface groups the gate requires the responsive checker to cover
# (D-STAB10-2/D-STAB10-6), mapped to the surface ids in verify_responsive.py.
REQUIRED_GROUPS = {
    "chat": ["chat"],
    "library": ["library.templates", "library.mcp", "library.extensions", "library.skills"],
    "work": ["work.workflows", "work.activity", "work.artifacts", "work.security",
             "work.engineering", "work.devqa"],
    "agents": ["work.agents"],
    "code-agent": ["work.code"],
    "create": ["create.documents", "create.diagrams", "create.image", "create.voice",
               "create.design", "create.media", "create.studio"],
    "runs": ["work.activity"],
    "settings": ["settings.models", "settings.page"],
    "design-studio": ["create.design"],
    "knowledge": ["knowledge.files", "knowledge.research", "knowledge.projects",
                  "knowledge.tab"],
    "research": ["knowledge.research"],
    "analytics": ["analytics"],
}


def test_slop_checker_runs_clean():
    proc = subprocess.run([sys.executable, "scripts/design-slop-check.py"],
                          cwd=ROOT, capture_output=True, text=True, timeout=120, check=False)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_gate_doc_exists_and_names_all_eight_items():
    text = GATE_DOC.read_text(encoding="utf-8")
    for phrase in (
        "Design-slop checker clean",
        "Rendered consistency checker passes",
        "Tokens used",
        "Reduced motion respected",
        "Focus order sane",
        "Empty / error / loading states present",
        "Recorded with browser evidence",
        "Theme contrast check",
        "Rendered polish check",
        "Tinted-surface contrast",
        "Named pass `harden`",
        "Named pass `clarify`",
        "Named pass `onboard`",
        "Round cap and waivers",
        "at most **3 rounds**",
    ):
        assert phrase in text, f"gate doc is missing item: {phrase}"


def test_gate_item_eight_contrast_probe_exists():
    """FIN-2 (D-FIN-2-3): the gate's 8th item names the probe function,
    and the shared module exports it."""
    text = GATE_DOC.read_text(encoding="utf-8")
    assert "checkThemeContrastPairs()" in text
    module = (ROOT / "mainfiles/frontend/js/shared/saved_themes.js").read_text(encoding="utf-8")
    assert "export function checkThemeContrastPairs" in module
    assert "export function checkSavedThemeContrast" in module
    assert "CONTRAST_AA_MIN = 4.5" in module


def test_exactly_one_reduced_motion_block_and_attribute_rule():
    css = CSS.read_text(encoding="utf-8")
    assert css.count("@media (prefers-reduced-motion: reduce)") == 1, \
        "the reduced-motion media block must be exactly one (merged, D-STAB9-2)"
    lines = css.splitlines()
    rule_lines = [line for line in lines if line.startswith("body[data-reduce-motion]")]
    assert len(rule_lines) == 1, "the body[data-reduce-motion] attribute rule must be exactly one"
    rule_idx = next(i for i, line in enumerate(lines)
                    if line.startswith("body[data-reduce-motion]"))
    rule_block = "\n".join(lines[rule_idx:rule_idx + 8])
    assert ".001ms" in rule_block, "the attribute rule must use the .001ms duration"
    assert "}" in rule_block, "the attribute rule block was not found"
    lines = css.splitlines()
    media_idx = next(i for i, line in enumerate(lines)
                     if "@media (prefers-reduced-motion: reduce)" in line)
    assert ".001ms" in "\n".join(lines[media_idx:media_idx + 15]), \
        "the media block must use the .001ms duration"


def test_no_style_display_in_the_fixed_files():
    for name in ("mainfiles/frontend/js/features/chat/chat.js",
                 "mainfiles/frontend/js/features/chat/message_view.js"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert ".style.display" not in text, \
            f"{name} still assigns .style.display — use the .hidden class (D-STAB10-3)"


def test_responsive_checker_lists_all_twelve_surface_groups():
    assert RESPONSIVE.exists(), "tests/e2e/verify_responsive.py is missing"
    text = RESPONSIVE.read_text(encoding="utf-8")
    ids = set(re.findall(r'\("([a-z]+\.[a-z]+|[a-z]+)",', text))
    for group, members in REQUIRED_GROUPS.items():
        assert any(m in ids for m in members), \
            f"responsive checker covers no surface for group: {group}"


def test_review_checklist_skill_carries_the_gate():
    text = SKILL.read_text(encoding="utf-8")
    assert "Design-slop gate" in text, "review-checklist SKILL.md has no Design-slop gate section"
    assert "version: 1.3.0" in text, "review-checklist skill version was not bumped to 1.3.0 (FIN-9 final pass, D-FIN9-F-4)"
    assert "design-slop-check.py" in text
    assert "docs/planning/UI_FINISH_GATE.md" in text
    assert len(text.splitlines()) <= 500, "SKILL.md exceeds the 500-line cap"
