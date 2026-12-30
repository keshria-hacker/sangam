"""P16-UI9 round-9 pins: data-filled lists the empty tours could not see.

Earlier rounds toured surfaces empty or seeded only Library/Agents.
Round 9 audited the lists that only exist with data — automations,
email drafts, quick notes, notebooks, watched folders, calendar
lists/subscriptions, model-fit rows, tool servers, saved themes,
memory rows, distribution widgets/evals — and found repeated
identical accessible names (Edit/Delete/Run now on every item), walls
of primary buttons (one Run now / Send / Test per card), an unnamed
icon-only attachment-remove button, and load errors with no retry.
Behaviour is proven by the Chromium probe in the batch record; these
pins stop regression.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_automation_cards_named_per_item_and_no_primary_wall():
    ui = _read("js/features/automations/ui.js")
    for label in ("Run once now: trigger ${escapeHtml(t.name)}",
                  "Edit trigger ${escapeHtml(t.name)}",
                  "Run now: automation ${escapeHtml(a.name)}",
                  "Edit automation ${escapeHtml(a.name)}",
                  "History for ${escapeHtml(a.name)}",
                  "Test connection ${escapeHtml(it.name)}",
                  "Edit connection ${escapeHtml(it.name)}"):
        assert f'aria-label="{label}"' in ui, label
    # Card actions are repeated actions, never the screen primary.
    assert 'btn-primary btn-sm" data-act="fire"' not in ui
    assert 'btn-primary btn-sm" data-act="run"' not in ui
    assert 'btn-primary btn-sm" data-act="test"' not in ui
    assert "syncRovingTabStops" in ui


def test_email_draft_and_quick_note_actions_named_per_item():
    email = _read("js/features/email/email.js")
    for label in ("Edit draft ${escapeHtml(d.subject || '(no subject)')}",
                  "Send draft ${escapeHtml(d.subject || '(no subject)')}",
                  "Copy draft ${escapeHtml(d.subject || '(no subject)')}",
                  "Delete draft ${escapeHtml(d.subject || '(no subject)')}"):
        assert f'aria-label="{label}"' in email, label
    assert 'btn-primary btn-sm"\n            data-draft-send' not in email
    notes = _read("js/features/home/everyday.js")
    for label in ("Edit note ${escapeHtml(n.title)}",
                  "Delete note ${escapeHtml(n.title)}"):
        assert f'aria-label="{label}"' in notes, label
    assert "syncRovingTabStops" in notes


def test_notebook_watched_folder_calendar_actions_named():
    nb = _read("js/features/knowledge/notebooks.js")
    assert 'aria-label="Open notebook ${escapeHtml(n.name)}"' in nb
    assert 'aria-label="Delete notebook ${escapeHtml(n.name)}"' in nb
    assert 'aria-label="View note ${escapeHtml(n.title)}"' in nb
    assert 'aria-label="Run transform ${escapeHtml(t.name)}"' in nb
    wf = _read("js/features/knowledge/watched_folders.js")
    assert "aria-label=\"${source.stale ? 'Re-sync' : 'Sync now'}: ${escapeHtml(source.name || source.path)}\"" in wf
    assert 'aria-label="Delete watched folder ${escapeHtml(source.name || source.path)}"' in wf
    life = _read("js/features/calendar/life.js")
    assert 'aria-label="Delete ${escapeHtml(entry.title)}"' in life
    cal = _read("js/features/calendar/calendar.js")
    assert 'aria-label="Sync now: ${escapeHtml(s.name)}"' in cal
    assert 'aria-label="Remove subscription ${escapeHtml(s.name)}"' in cal


def test_fit_library_tools_theme_memory_distribution_named():
    fit = _read("js/features/create/fit.js")
    assert 'aria-label="Download ${escapeHtml(r.name)}"' in fit
    assert 'aria-label="Download ${escapeHtml(f.filename)}"' in fit
    lib = _read("js/features/library/library.js")
    assert 'aria-label="Delete skill draft ${escapeHtml(d.name)}"' in lib
    assert 'aria-label="Remove tool server ${escapeHtml(srv.name)}"' in lib
    assert 'btn-primary btn-sm" data-mcp-enable' not in lib
    tools = _read("js/features/library/tools.js")
    assert 'aria-label="Delete tool server ${escapeHtml(s.name)}"' in tools
    theme = _read("js/features/settings/theme_tokens.js")
    assert 'aria-label="Apply theme ${escapeHtml(theme.name)}"' in theme
    assert 'aria-label="Delete theme ${escapeHtml(theme.name)}"' in theme
    mem = _read("js/features/settings/memory-ui.js")
    assert "data-mem-edit data-mem-action aria-label=" in mem
    dist = _read("js/features/settings/distribution.js")
    assert 'aria-label="Revoke widget ${escapeHtml(w.name)}"' in dist
    assert 'aria-label="Delete dataset ${escapeHtml(d.name)}"' in dist


def test_attachment_remove_named_and_load_errors_offer_retry():
    chat = _read("js/features/chat/chat.js")
    assert 'class="file-chip-remove" aria-label="Remove ${escapeHtml(f.name)}"' in chat
    nb = _read("js/features/knowledge/notebooks.js")
    assert "data-nb-retry" in nb and 'role="alert"' in nb
    notes = _read("js/features/home/everyday.js")
    assert "data-qn-retry" in notes
    email = _read("js/features/email/email.js")
    assert "data-draft-retry" in email
    # Loading lines in these lists announce themselves.
    assert 'role="status">Loading notebooks' in nb
    assert "'Loading notes…'" in notes  # skeleton label -> sr-only role=status
    assert 'role="status">Loading drafts' in email
