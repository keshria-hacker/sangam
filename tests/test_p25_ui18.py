"""P25-UI18 round-18 pins: submit fires once, validation marks field.

Round 17 fixed duplicate Generate wiring and toast-only validation
on media/image/notebooks/learn, leaving the same classes elsewhere:
the writing studio's paid rewrite buttons and data-analysis
load/run had no in-flight guard (double-click = duplicate model
calls / duplicate datasets and orphaned runs), motion's
send-to-chat stayed disabled after success, research/teams submit
was silent on a whitespace-only question/topic, and toast-only
validation remained on compare/code-agent/design/motion/diagrams/
automations/agents/library/notebook-transform/writing surfaces.
Behaviour is proven by the Chromium probe in the batch record;
these pins stop regression. All touched modules are lazy, so the
first-load budget is untouched.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_writing_paid_rewrites_fire_once_and_mark_fields():
    ws = _read("js/features/create/writing_studio.js")
    # Both provider-backed rewrites disable while in flight and
    # always re-enable (finally), so a double-click cannot send
    # (and pay for) two model calls.
    assert ws.count("btn.disabled = true;") >= 2
    assert ws.count("btn.disabled = false;") >= 2
    for field in ("'[data-ws-reader-input]'", "'[data-ws-purge-input]'",
                  "'[data-ws-rewrite-input]'", "'[data-ws-comments-input]'",
                  "'[data-ws-cite-title]'", "'[data-ws-cite-authors]'",
                  "'[data-ws-cite-year]'"):
        assert f"markInvalid($({field}))" in ws, field


def test_data_analysis_load_and_run_fire_once():
    da = _read("js/features/create/data_analysis.js")
    # Load + Run/Confirm share in-flight guards: no duplicate
    # datasets, no second run orphaning the first run's polling.
    assert "if (loading || runActive || starting) return;" in da  # stronger guard
    assert "if (starting) return;" in da
    assert "markInvalid($('#daCsv'))" in da


def test_motion_send_to_chat_recovers_and_scene_marks():
    motion = _read("js/features/create/motion.js")
    # Success used to leave Send-to-chat disabled forever on return
    # to the tab; the finally re-enables it for an unsent retry.
    # P37-UI30: it stays disabled once sent — re-enabling on every
    # path let a second click create a duplicate chat.
    assert "setSendChatDisabled(Boolean(alreadySent))" in motion  # P51B89-C: helper + sent guard
    assert "markInvalid(codeInput)" in motion


def test_research_and_teams_submit_never_silent():
    research = _read("js/features/knowledge/research.js")
    # Whitespace-only question passes `required` then returned
    # silently; it now speaks, marks, and focuses like review-plan.
    assert "Write the research question first, then run the research." in research
    assert research.count("markInvalid(question)") >= 2
    teams = _read("js/features/teams/teams.js")
    assert "Give the debate a topic first." in teams
    assert "markInvalid(topicInput)" in teams
    assert "markInvalid(personasSelect)" in teams


def test_spend_surface_validation_marks_the_field():
    compare = _read("js/features/compare/compare.js")
    assert "markInvalid(promptEl)" in compare
    code = _read("js/features/code-agent/code-agent.js")
    assert "markInvalid(taskEl)" in code
    design = _read("js/features/design/design-studio.js")
    assert "markInvalid(field)" in design
    notebooks = _read("js/features/knowledge/notebooks.js")
    # The transform form was missed by round 17.
    assert "markInvalid(el(panel, 'nbTransformName'))" in notebooks
    assert "markInvalid(el(panel, 'nbTransformPrompt'))" in notebooks


def test_diagram_validation_marks_the_field():
    diagrams = _read("js/features/create/diagrams.js")
    for call in ("markInvalid(input)", "markInvalid(editor)",
                 "markInvalid(savedSel)", "markInvalid(brandName)"):
        assert call in diagrams, call
    assert "markInvalid(bodyEl.querySelector('[data-diag-brand]'))" in diagrams
    assert "markInvalid(from ? toEl : fromEl)" in diagrams


def test_automation_agent_library_validation_marks_the_field():
    auto = _read("js/features/automations/ui.js")
    for name in ("'cron'", "'task'", "'message'"):
        assert f"markInvalid(form.elements[{name}])" in auto, name
    assert "markInvalid(form.querySelector('[name=\"briefing_include\"]'))" in auto
    hub = _read("js/features/agents/hub.js")
    assert "markInvalid(wrap.querySelector('[data-b-name]'))" in hub
    assert "markInvalid(taskEl)" in hub
    assert "markInvalid(refSel)" in hub
    library = _read("js/features/library/library.js")
    assert "markInvalid(form.elements.title)" in library
    assert "markInvalid(form.elements.body)" in library
