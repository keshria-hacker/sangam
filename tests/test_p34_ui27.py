"""P34-UI27 round-27 pins: unseen states tell the truth.

Surfaces rounds 21-26 had not carried: chat panels (side chat, ask
other models, edit reply, conversation overview, rewrite/drafts,
background command) and Quality & checks (DevQA: starters, security
review, hunt, benchmark, red-team, review tools, service health,
webhook notifications, chat folders). Classes: duplicate spend,
contradictory sibling buttons, confirm carried to an edited command,
stale results presented as current, silent truncation of the model
pick, dead-end load errors, uncapped lists, validation without a
field, focus dropped on close/retry, and the currentTarget-after-
await crash that left buttons disabled. Behaviour is proven by the
Chromium probe in the batch record; these pins stop regression.
Both touched modules are lazy, so first-load holds.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_chat_panels_spend_fires_once_and_confirm_is_exact():
    s = _read("js/features/chat/chat_panels.js")
    # Rewrite/drafts/background had no busy guard: a double-click ran
    # the model (or the command) twice at the user's cost.
    assert "rwBusy" in s
    assert "cmdBusy" in s
    assert "sideBusy" in s
    assert "multiBusy" in s
    # The risky-command confirmation survived editing the command, so
    # a different command ran pre-confirmed. It is tied to the exact
    # words now and cleared on any edit.
    assert "confirmedFor" in s
    assert "Press Run again to confirm this exact command" in s
    # Polling a background job errored forever with no budget.
    assert "could not check whether it finished" in s
    assert "still running" in s
    # event.currentTarget is null after an await; the finally blocks
    # threw and left Ask/Save disabled. Buttons are captured first.
    assert "event.currentTarget.disabled = false" not in s


def test_chat_panels_no_silent_drops_or_stale_keeps():
    s = _read("js/features/chat/chat_panels.js")
    # Ticking five models silently asked only four.
    assert "Choose at most four models" in s
    assert ".slice(0, 4)" not in s
    # Editing the question/prompt after an answer left Keep adding the
    # old pair under the new words; empty results toasted keep-advice.
    assert "answer below is for your earlier question" in s
    assert "answers below are for your earlier prompt" in s
    assert "No model answered" in s
    # Validation named no field; overview load was a dead end and its
    # favourite/lock toggles could race themselves.
    assert "markInvalid" in s
    assert "data-ov-retry" in s
    assert "favBusy" in s
    assert "lockBusy" in s
    assert "Showing the first" in s
    # Closing a panel dropped focus to the page body.
    assert "restoreTo" in s


def test_devqa_review_and_security_are_honest():
    s = _read("js/features/work/devqa.js")
    # Review tools: no guard, no field validation, stale results, and
    # a blank box when retrieval diagnosis found nothing.
    assert "rvBusy" in s
    assert "Paste the diff first" in s
    assert "Paste the manifest first" in s
    assert "Type the retrieval question first" in s
    assert "result below is for your earlier inputs" in s
    assert "No retrieval problem signals found" in s
    # Editing/clearing code during a scan still presented the old
    # code's findings as current.
    assert "secRevision" in s
    assert "code changed during the check" in s


def test_devqa_loads_retry_and_partial_truth():
    s = _read("js/features/work/devqa.js")
    # Starters/notifications/folders errors were dead ends; lists were
    # uncapped; service probes double-fired.
    assert "dqTplRetry" in s
    assert "dqNotifRetry" in s
    assert "dqChatRetry" in s
    assert "Showing the first" in s
    assert "probeBusy" in s
    # Triage that succeeded but could not refresh reported failure,
    # inviting a duplicate run; benchmark/red-team failures silently
    # replaced or kept stale results without saying so.
    assert "could not refresh the campaign" in s
    assert "showing the previous result" in s
    assert "score below is from the previous run" in s
    # Benchmark button looked idle while running.
    assert "benchBtn.disabled" in s
