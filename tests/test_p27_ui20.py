"""P27-UI20 round-20 pins: unseen states tell the truth.

Surfaces not covered in rounds 9-19: email, calendar, routing,
sharing/distribution (round 19's documented leftover), the
notifications panel, and voice studio. Classes hunted: duplicate
submits that create/send/spend twice, silent failures (no
try/catch on a user action), whitespace passing `required`,
aria-disabled buttons that still fire, stale-response overwrites,
and silent list caps. Behaviour is proven by the Chromium probe in
the batch record; these pins stop regression. All touched modules
are lazy, so the first-load budget is untouched.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_email_never_sends_or_drafts_twice_and_never_fails_silently():
    e = _read("js/features/email/email.js")
    # Send: one confirm + one send per draft, even on double-click.
    assert "state.sendingDrafts" in e
    # AI reply / triage / reply / toggle-seen / attachment disable
    # in flight and speak on failure (they were silent rejections;
    # AI reply double-click created two drafts, triage ran twice).
    assert "Could not open that message" in e
    assert "Could not create the reply draft" in e
    assert "Could not triage that message" in e
    assert e.count("btn.disabled = true;") >= 4
    # Draft save + connect fire once; whitespace To/host marks field.
    assert "markInvalid(toInput)" in e
    assert "guardSubmit(event)" in e
    # Sync / server search / triage-all / bulk / load-more fire once;
    # triage-all failure speaks; empty server search marks the box.
    assert "markInvalid(searchInput)" in e
    assert "state.loadingMore" in e
    assert "Triage failed" in e


def test_calendar_creates_once_and_failures_speak():
    c = _read("js/features/calendar/calendar.js")
    # Create/save double-submit made duplicate events.
    assert "guardSubmit(e)" in c
    assert "markInvalid(titleInput)" in c
    assert "The end must be after the start." in c
    # Skip/delete/sync/unsubscribe/chip-open had no try/catch:
    # a refusal was an unhandled rejection with no word.
    assert "Could not skip that occurrence" in c
    assert "Could not delete that event" in c
    assert "Could not sync that subscription" in c
    assert "Could not open that event" in c
    # Subscribe fires once; whitespace URL marks the field.
    assert "markInvalid(urlInput)" in c
    # Search load-more double-click appended the same page twice.
    assert "searchLoading" in c


def test_routing_marks_blamed_field_and_eval_fires_once():
    r = _read("js/features/routing/routes.js")
    assert "markInvalid(kwInput)" in r
    assert "markInvalid(modelInput)" in r
    assert "markInvalid(nameInput)" in r
    assert "markInvalid(targetInput)" in r
    # Whitespace-only eval name/prompt returned without a word;
    # double-submit created duplicate tasks; approve was unguarded
    # and silent on failure.
    assert "Give the task a name first." in r
    assert "Write the prompt to run first." in r
    assert "Could not approve that task" in r
    assert "approveBtn.disabled = true;" in r


def test_distribution_publish_and_spend_fire_once():
    d = _read("js/features/settings/distribution.js")
    # Publish/republish/embed-create double-click made two public
    # links/widgets; eval run double-click spent twice; toggle
    # double-click flipped back and looked like nothing happened.
    assert "const once = async (btn, run) => {" in d
    assert d.count("once(btn") + d.count("once(event.currentTarget") >= 8
    # Empty eval models marks + focuses instead of toast-only.
    assert "markInvalid(modelsInput)" in d
    # Re-picking the same package file after import did nothing.
    assert "event.target.value = '';" in d
    # Publish source lists cap at 100 without saying so.
    assert "Showing the first 100 artifacts and notes to publish." in d


def test_notifications_buttons_really_disable_and_cap_is_honest():
    n = _read("js/features/notifications/notifications.js")
    # aria-disabled alone does not stop clicks: mark-read and
    # reconcile could fire twice.
    assert "mark.disabled = true;" in n
    assert "button.disabled = true;" in n
    assert "setAttribute('aria-disabled'" not in n
    # The API caps at the latest 50; the panel/badge said so as if
    # it were the whole total.
    assert "Showing the latest 50 notifications" in n
    assert "'50+'" in n
    # Escape/outside close returns focus to the bell, not <body>.
    assert "restoreFocus" in n


def test_voice_studio_empty_marks_and_work_fires_once():
    v = _read("js/features/voice/studio.js")
    assert "markInvalid(textEl)" in v
    assert "markInvalid(output)" in v
    # Clean/tidy/subtitles had no in-flight guard.
    assert v.count("btn.disabled = true;") >= 3
