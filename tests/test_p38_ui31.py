"""P38-UI31 round-31 pins: Automations, Compare, Research tell the truth.

Surfaces rounds 17-30 did not carry deep (round 18 gave in-flight
guards only): automations triggers/integrations/history, model
Compare/Arena, research workspace. Classes: fake-empty loads that
widen scope, duplicate submit/delete, typed words wiped by a save
or a switch, stale results presented as current, late results
landing on a newer run/job, dead-end errors. Behaviour is proven
by the Chromium probe in the batch record; these pins stop
regression. All three modules are lazy, so first-load holds.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_automations_forms_and_loads():
    s = _read("js/features/automations/ui.js")
    # Trigger/integration forms overwrote typed words on open/cancel,
    # double-created on double submit, and wiped edits made during save.
    assert "Discard unsaved ${label} changes" in s
    assert "confirmDiscardForm(wrap, 'trigger')" in s
    assert "confirmDiscardForm(wrap, 'integration')" in s
    assert "changed while saving" in s
    # A failed automations/triggers load rendered as empty: a trigger
    # could be saved with no target, an integration silently widened
    # to all triggered runs.
    assert "could not be loaded" in s
    assert "not widened" in s
    # Loads were unsequenced with dead-end errors; briefings/history
    # slow earlier loads could overwrite a newer pick.
    assert "data-auto-retry" in s
    assert "deliveriesRevision" in s
    # Card siblings raced: fire/toggle/edit/delete could run together.
    assert "cardBusy" in s


def test_compare_stale_and_late_results():
    s = _read("js/features/compare/compare.js")
    # Editing prompt/models after a run left replies/vote/synthesis
    # presented as current with no label.
    assert "data-cmp-stale" in s
    assert "earlier prompt" in s
    # Synthesis/analysis/review finishing after a new run landed on
    # the new run's cards.
    assert "runGeneration" in s
    # Blind run had no busy state: pickers/toggle stayed live and a
    # failure left cards saying Waiting.
    assert "blindRunning" in s
    # Empty-prompt validation wiped the previous synthesis first.
    assert s.index("Enter a prompt first") < s.index("runGeneration += 1;")
    # Blind-pick preference failure rendered as no preference.
    assert "Could not check your blind picks" in s


def test_research_stale_and_lost_words():
    s = _read("js/features/knowledge/research.js")
    # Clarify hint was unsequenced and failure cleared it as if ready.
    assert "clarifyRevision" in s
    assert "Could not check whether" in s
    # History search/load-more raced and failure wiped the list.
    assert "jobsRevision" in s
    assert "data-jobs-retry" in s
    # Switching jobs silently discarded typed plan edits; delete
    # confirmation could carry to a changed selection and wiped
    # whatever report was on screen.
    assert "Discard your plan edits" in s
    assert "displayedJobId" in s
    # Double-check duplicated sections and could land on another job;
    # a failed report write was silent.
    assert "data-double-check" in s
    assert "report could not be written" in s
