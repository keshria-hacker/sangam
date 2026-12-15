"""P26-UI19 round-19 pins: unseen states tell the truth.

Continuing round 18's leftover (toast-only validation on
settings/security/work forms) plus its sibling classes hunted
there: silent whitespace returns, unguarded duplicate submits
(pool keys, security approve, prompt save/version, engineering
forms), a silent validate-finding failure, a refresh-models
button stuck on its loader after success, and silent list caps
(knowledge related, automation attempts, model what-if).
Behaviour is proven by the Chromium probe in the batch record;
these pins stop regression. All touched modules are lazy, so
the first-load budget is untouched.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_provider_key_validation_marks_and_pool_fires_once():
    s = _read("js/features/settings/sections.js")
    # Empty key boxes are marked and focused, not toast-only.
    assert s.count("markInvalid(input)") >= 3
    assert "markInvalid(endpointInput)" in s
    # Pool actions disable the clicked button: setPending alone
    # left add/replace/re-enable/remove clickable, so a
    # double-click could add the same pool key twice.
    assert "btn.disabled = true;" in s
    # Refresh-models / auto-assign disable in flight and the
    # refresh icon is restored on success too (it used to spin
    # forever after a successful fetch).
    assert s.count("btn.disabled = true;") >= 3
    assert "} finally {\n        btn.disabled = false;" in s


def test_memory_empty_save_speaks_and_edit_marks_field():
    m = _read("js/features/settings/memory-ui.js")
    # Empty manual save returned silently; it now speaks + marks.
    assert "Write the memory first, then save it." in m
    assert "markInvalid(addInput)" in m
    for call in ("markInvalid(area)", "markInvalid(projectSel)",
                 "markInvalid(chatSel)"):
        assert call in m, call


def test_security_no_silent_failure_or_duplicate_execute():
    sec = _read("js/features/security/security.js")
    # Validate-finding had no try/catch: a failure was an
    # unhandled rejection with no word to the user.
    assert "Could not validate that finding" in sec
    # Approve/phase/report/validate/catalog/delete disable in
    # flight, so approve cannot execute twice on a double-click.
    assert sec.count("b.disabled = true;") >= 5
    # Scope check marks the blamed field; whitespace-only
    # allowlist/run submits mark instead of a server round-trip.
    assert "markInvalid(target ? domainsEl : targetEl)" in sec
    assert "markInvalid(hostInput)" in sec
    assert "markInvalid(runTarget)" in sec


def test_prompt_ide_marks_and_saves_once():
    pi = _read("js/features/work/prompt-ide.js")
    assert "markInvalid(title ? promptEl : titleEl)" in pi
    assert "markInvalid(promptSelect)" in pi
    # Save / save-version / rating disable in flight: no duplicate
    # prompts, versions, or ratings from a double-click.
    assert "savePromptBtn.disabled = true;" in pi
    assert "saveVersionBtn.disabled = true;" in pi
    assert "btn.disabled = true;" in pi


def test_engineering_never_silent_and_marks_field():
    eng = _read("js/features/work/engineering.js")
    assert "markInvalid(titleInput)" in eng
    assert "markInvalid(specProjectSelect)" in eng
    assert "markInvalid(bodyEl.querySelector('#specTasksInput'))" in eng
    assert "markInvalid(specBugPipe)" in eng
    assert "markInvalid(specIdeaPipe)" in eng
    # Whitespace-only grill/diagnose fields passed `required`
    # then returned without a word.
    assert "Give the grill a topic first." in eng
    assert "Write your answer first." in eng
    assert "Describe the bug first." in eng
    assert "Write the evidence first." in eng
    # Spec/bug/idea/grill/diagnose submits fire once.
    assert "guardSubmit(ev)" in eng


def test_budgets_and_password_mark_blamed_field():
    budgets = _read("js/features/settings/budgets.js")
    # Invalid JSON names and marks the textarea that is wrong,
    # and Save cannot double-submit.
    assert "markInvalid(body.querySelector('#budgetPerProvider'))" in budgets
    assert "markInvalid(body.querySelector('#budgetPerModel'))" in budgets
    assert "saveBtn.disabled = true;" in budgets
    pref = _read("js/features/settings/preferences_section.js")
    assert "markInvalid(currentPw.value ? newPw : currentPw)" in pref


def test_honest_caps_say_showing_first_n_of_m():
    knowledge = _read("js/features/knowledge/knowledge.js")
    assert "Showing the first 12 of ${related.length} related." in knowledge
    auto = _read("js/features/automations/ui.js")
    assert "Showing the latest 5 of ${(data.attempts || []).length} result posts." in auto
    fit = _read("js/features/create/fit.js")
    assert "Showing the first 8 of ${rows.length} models." in fit
