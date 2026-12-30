"""P28-UI21 round-21 pins: unseen states tell the truth.

Surfaces continuing round 20's documented leftover (devices/theme/
life-tools forms) plus sibling classes on approvals, group/podcast
(polish), and settings security: duplicate submits that create/send/
spend twice, contradictory sibling buttons, silent failures, fake
empty states, stale results, and validation that never marks or
focuses the blamed field. Behaviour is proven by the Chromium probe
in the batch record; these pins stop regression. All touched modules
are lazy, so the first-load budget is untouched.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_approval_siblings_cannot_contradict_and_answers_are_real():
    s = _read("js/features/approvals/strip.js")
    # Allow disabled only itself: Deny/Always stayed clickable, so
    # contradictory decisions could both fire for one approval.
    assert "setRowBusy(row, true)" in s
    assert "setRowBusy(row, false)" in s
    # Send answers with nothing picked sent empty answers and
    # toasted success.
    assert "Pick an answer for each question first." in s
    # A forced refresh re-rendered identical items, wiping picked
    # answers, focus, and in-flight disabled state.
    assert "signature === lastSignature) return" in s
    assert "preserveStripState" in s


def test_group_and_podcast_spend_fires_once_and_never_loses_words():
    p = _read("js/features/polish/polish.js")
    # Group send/redo and podcast generate/render had no guard: a
    # double-click ran every speaker / the model twice at user cost.
    assert p.count("once(btn") + p.count("once(event.currentTarget") >= 6
    assert "markInvalid(participantsEl)" in p
    assert "markInvalid(input)" in p
    # Clearing the box on success also erased words typed while the
    # speakers were replying.
    assert "if (input.value === sent) input.value = '';" in p
    # Script lines that did not parse vanished on save; an empty
    # script silently wiped the saved one.
    assert "could not be read" in p
    assert "markInvalid(scriptBox)" in p
    # Switching episode / generating discarded unsaved script edits.
    assert "Discard your unsaved script edits?" in p
    # Picking a group/episode that failed to load was silent.
    assert "Could not load that group" in p
    assert "Could not load that episode" in p


def test_security_tokens_and_totp_fire_once_and_mark_fields():
    s = _read("js/features/settings/security.js")
    # Create token / Sangam key double-click created two secrets;
    # only the second was shown, the first stayed live and unknown.
    assert s.count("once(btn") + s.count("once(event.currentTarget") >= 6
    assert "markInvalid(nameInput)" in s
    assert "markInvalid(expiryInput)" in s
    assert "markInvalid(aliasNameInput)" in s
    assert "markInvalid(passwordInput)" in s
    assert "markInvalid(codeInput)" in s
    # Adding an alias that already existed silently repointed it.
    assert "already points to" in s
    # A failed load was a dead end with no retry.
    assert "data-security-retry" in s


def test_life_and_everyday_create_once_toggle_once_and_mark_fields():
    life = _read("js/features/calendar/life.js")
    # Add entry / habit double-submit created duplicates; habit
    # check is a toggle, so a double-click ticked then un-ticked.
    assert "guardSubmit(e)" in life
    assert life.count("guardSubmit(e)") >= 8
    assert "btn.disabled = true;" in life
    # Whitespace passed `required`, then a toast/status-only error.
    assert "markInvalid(titleInput)" in life
    assert "markInvalid(expressionInput)" in life
    assert "markInvalid(habitTitleInput)" in life
    # Blank rate/months/exchange silently became 0% / 12 / 0.
    assert "markInvalid(rateInput)" in life
    assert "markInvalid(monthsInput)" in life
    assert "markInvalid(exchangeInput)" in life
    # Editing QR text left Download saving the old code.
    assert "delete canvas.dataset.evQrReady" in life
    # A slow earlier search could overwrite a newer list.
    assert "lifeLoadSeq" in life


def test_devices_partial_load_is_not_fake_empty_and_confirm_stacks_once():
    d = _read("js/features/settings/devices.js")
    # If only some panels failed, they rendered as genuinely empty
    # ("No devices paired yet", "No certificate yet").
    assert "Could not load paired devices" in d
    assert "Could not load the certificate" in d
    assert "Could not load pairings waiting" in d
    # Double-clicking Revoke/Regenerate stacked two confirms;
    # confirming both ran the destructive action twice.
    assert "confirmOpen" in d
    # Manual Refresh failure was silent, keeping a stale list.
    assert "Could not refresh pairings" in d
    # A failed QR library load was cached forever.
    assert "qrLoadPromise = null" in d


def test_theme_validation_marks_field_and_keeps_typed_value():
    t = _read("js/features/settings/theme_tokens.js")
    assert "markInvalid(nameInput)" in t
    assert "markInvalid(renameInput)" in t
    assert "markInvalid(accentInput)" in t
    assert "markInvalid(input)" in t
    assert "markInvalid(pasteInput)" in t
    # An invalid accent/token re-rendered the section, throwing
    # away the typed value and keyboard focus.
    assert "not a colour Sangam understands" in t
    assert t.count("render();\n      return;") == 0
