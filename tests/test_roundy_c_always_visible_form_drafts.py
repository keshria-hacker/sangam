"""Round Y lane C — always-visible forms keep their words.

Brief invariants: typed words in the always-visible life /
calendar / email forms are never lost by phone Back, refresh,
leaving and returning, or closing and reopening the tab; a
successful submit (or emptying / clearing the box) forgets
them so submitted words never resurrect; words typed while a
save is in flight are kept, not reset away; passwords and
files are never stored; everyday-tools text stays unwired
(that page promises text is not stored); drafts are scoped
to the signed-in account like chat drafts. Safety floors
unchanged: automations born off, email never auto-sends,
delete/publish/spend/send approval never Always, restore
quarantine and timezone-true schedules untouched.

Reproduced in real Chromium (390px coarse touch + desktop
1280, isolated backend, Asia/Kolkata) on base bc7eba124:
Back+Forward and section switch kept the words (tab DOM
survives), but reload re-rendered empty — life add title and
note, calendar search, life search and the calculator all
came back blank. After the fix the same journeys pass at
390px and 1280, plus: subscribe url/name, habit title,
converter units and draft search survive reload; life-add
submit clears and does not resurrect; emptied life search
and cleared calendar search stay empty; words typed while a
delayed life-add save was in flight are kept (and survive
reload); a typed Wi-Fi password never reaches storage;
draft keys carry the account name; email search without an
account stays disabled with plain words; compose and
automation editors still dirty-ask on Back (Cancel keeps the
words) and a new automation is born switched off; Calendar /
Email / Automations at 390px have no horizontal overflow and
no sub-44px visible targets. First load 453,003 -> 453,101 B
gz (budget 455,000 unchanged; the helper is lazy, only the
auth lazy-loader lines are eager). Unchecked: live mailbox /
provider legs, real phone, Windows GUI, owner retest, gate
not passed, not perfect. Self-review only — no independent
judge lane ran in this lane.
"""
from __future__ import annotations

from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_helper_never_stores_passwords_files_or_born_off_switches():
    src = _read("js/shared/inline_editor_back.js")
    assert "export function wireFormDraft" in src
    assert "export function initFormDraftAccount" in src
    # Passwords, files, hidden and read-only fields never persist;
    # a field can opt out entirely (born-off switches, server
    # driven pickers).
    assert "!['password', 'file', 'hidden'].includes(el.type)" in src
    assert "!el.readOnly" in src
    assert "data-no-form-draft" in src
    # Scoped to the signed-in account, like chat drafts.
    assert "sangam:form-drafts:" in src
    assert "encodeURIComponent(username)" in src
    # Reset after a successful submit forgets the kept words;
    # emptying the form forgets them too.
    assert "root.addEventListener('reset'" in src
    assert "localStorage.removeItem(formDraftScope + rec.key)" in src
    # A select only restores a value it actually offers.
    assert "[...el.options].some((o) => o.value === value)" in src


def test_auth_inits_form_drafts_lazily_and_unbinds_on_logout():
    src = _read("js/features/auth/auth.js")
    # Lazy dynamic import: the helper must not ride first load.
    assert "import('../../shared/inline_editor_back.js')" in src
    assert "initFormDraftAccount(username);" in src
    assert "initFormDraftAccount(data.username);" in src
    assert "initFormDraftAccount(null);" in src


def test_life_forms_wired_everyday_text_not_wired():
    src = _read("js/features/calendar/life.js")
    for key in ("'life-add'", "'life-search'", "'life-calc'",
                "'life-convert'", "'habit-add'"):
        assert f"wireFormDraft" in src and key in src, key
    # The not-stored promise: no everyday tool form is wired.
    for marker in ("data-ev-format", "data-ev-qr", "data-ev-split",
                   "data-ev-password", "data-ev-money", "data-ev-text"):
        wired = [line for line in src.splitlines()
                 if "wireFormDraft" in line and marker in line]
        assert not wired, marker
    # Words typed while saving are kept, not reset away.
    assert "Kept what you typed while saving" in src
    assert "inlineFormWords(e.target) === submittedWords" in src
    assert "habitTitleInput.value === submittedHabit" in src


def test_calendar_search_and_subscribe_wired_clear_forgets():
    src = _read("js/features/calendar/calendar.js")
    assert "'calendar-search'" in src
    assert "'calendar-subscribe'" in src
    # Restored search words re-run so results match the box.
    assert "void runSearch();" in src
    # Clearing the search forgets the kept words.
    assert "clearing also forgets the kept search words" in src


def test_email_filters_and_draft_search_wired_folder_excluded():
    src = _read("js/features/email/email.js")
    assert "'email-filters'" in src
    assert "'email-draft-search'" in src
    # The server-driven folder picker is never draft-restored.
    assert "data-email-folder data-no-form-draft" in src
    # Restored words sync state before the first load.
    assert "state.q = $('[data-email-q]').value.trim();" in src
    # Nothing here sends: the never-auto-send words stay.
    assert "Drafts are never auto-sent" in src


def test_automation_editor_still_born_off_and_back_guarded():
    src = _read("js/features/automations/ui.js")
    # No always-visible automation form exists to wire; the
    # opened editor keeps its Back dirty-ask and born-off switch.
    assert "wireFormDraft" not in src
    assert "pushOverlayHistory(close)" in src
    assert "Switched on (off by default)" in src
