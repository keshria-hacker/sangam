"""P30-UI23 round-23 pins: unseen states tell the truth.

Surfaces rounds 16-22 had not carried (round 22's documented
leftovers first): watched folders, chat import, Library, and
actions & filters settings, plus everyday notes / CalDAV /
telemetry and a devices sibling. Classes: fake-empty loads,
fake success / false reasons, duplicate submits that create,
send or toggle twice, silent whitespace returns, validation
that never marks/focuses, typed words wiped by a re-render,
contradictory state read back from rendered text, and stale
responses overwriting newer ones. Behaviour is proven by the
Chromium probe in the batch record; these pins stop regression.
All touched modules are lazy, so the first-load budget holds.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_watched_folders_toggle_reads_state_not_rendered_text():
    s = _read("js/features/knowledge/watched_folders.js")
    # Enabling was inferred from card text containing "Disabled", so
    # a folder named e.g. "Disabled notes" could never be disabled:
    # clicking Disable re-enabled it and toasted success.
    assert "card.textContent.includes('Disabled')" not in s
    assert 'data-wf-enabled="${source.enabled ? \'1\' : \'0\'}"' in s
    # Whitespace path returned silently; poll 1-4 min passed the
    # browser then failed with server jargon, unmarked.
    assert "markInvalid(pathEl)" in s
    assert "markInvalid(pollEl)" in s
    assert "0 for off, or 5 to 1440" in s
    # Submit / sync / check / toggle / delete double-clicks fired
    # twice; a refresh dropped keyboard focus to <body> and a slow
    # earlier refresh could overwrite a newer list.
    assert "if (busy) return;" in s
    assert "refreshSeq" in s
    assert "restoreFocus" in s
    # form.reset() after a GitHub add left the GitHub label/fields
    # showing while the kind select was back to Folder.
    assert "syncKindFields" in s


def test_everyday_notes_and_sync_fire_once_and_keep_typed_words():
    s = _read("js/features/home/everyday.js")
    # Add-note double-click created the note twice, and words typed
    # while the save was in flight were cleared on success.
    assert "markInvalid(titleInput)" in s
    assert "if (titleInput.value === sentTitle)" in s
    # Pin double-click toggled twice (back to the start), share
    # minted two links, undo created two copies.
    assert "btn.disabled = true;" in s
    assert "undoBtn.disabled = true;" in s
    # A search refresh wiped an open note editor's typed words, and
    # a slow earlier load could overwrite a newer search.
    assert "notesSeq" in s
    assert "openEditors" in s
    # CalDAV Sync had no error handling at all: a refusal was an
    # unhandled rejection with no words. Connect duplicated.
    assert "CalDAV sync failed" in s
    assert "markInvalid(missing)" in s
    # Telemetry load failure was a dead end; export double-sent.
    assert "data-tel-retry" in s
    assert "markInvalid(endpointInput)" in s


def test_library_never_renders_a_failed_load_as_empty():
    s = _read("js/features/library/library.js")
    # Skills/packs/discovery each caught to []: a failed load said
    # "No skills registered" and "0 skills found in this repository".
    assert ".catch(() => [])" not in s
    assert "data-lib-skills-retry" in s
    assert "could not be loaded" in s
    # Every proposals error claimed teams were not enabled, even a
    # network failure; only a 404 means that.
    assert "err?.status === 404" in s
    assert "data-proposal-retry" in s
    # Scaffold / dry-run double-clicks and silent whitespace.
    assert "markInvalid(!name ? nameInput : descInput)" in s
    assert "markInvalid(sourceInput)" in s
    # MCP disable/delete/catalogue-add/custom-add duplicated; the
    # custom form reset left the address row showing for a command
    # server, and catalogue secrets stayed filled after adding.
    assert "syncTransportRows" in s
    assert "form.reset();" in s
    assert "markInvalid(missing)" in s
    # My prompts: a filtered-to-nothing list claimed no prompts
    # exist, categories vanished from the filter once picked, a
    # slow search overwrote a newer one, save duplicated.
    assert "No prompts match" in s
    assert "knownCategories" in s
    assert "promptsSeq" in s
    # Reference catalogue: stale search overwrote newer, error was
    # a dead end with no retry.
    assert "catalogueSeq" in s
    assert "data-ref-retry" in s
    assert "data-catalog-retry" in s


def test_actions_filters_load_retry_and_typed_words_survive():
    s = _read("js/features/settings/actions_filters.js")
    # A failed load was a dead end with no way forward.
    assert "data-af-retry" in s
    # collect() dropped the unreadable-filters warning (sending is
    # still paused until save) and the typed preview sample.
    assert "filters_unreadable: state.filters_unreadable" in s
    assert "previewText" in s
    # Save/preview double-clicks fired twice; whitespace label,
    # prompt or pattern was a server error with no marked field.
    assert "saveBtn.disabled = true;" in s
    assert "markInvalid(field)" in s


def test_chat_import_same_file_can_be_picked_again_after_failure():
    s = _read("js/features/sidebar/chat_import.js")
    # After a failed preview (or nothing-new import) the file input
    # kept its value, so re-picking the same file fired no change
    # event and nothing happened.
    assert s.count("input.value = '';") >= 2
    assert "markInvalid(input)" in s


def test_devices_revoke_all_only_when_a_device_can_be_revoked():
    s = _read("js/features/settings/devices.js")
    # "Revoke all devices" showed even when every device was
    # already revoked; clicking it revoked 0 and toasted success.
    assert "rows.some((d) => !d.revoked)" in s
