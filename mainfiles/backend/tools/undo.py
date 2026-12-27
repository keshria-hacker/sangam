"""Undo coverage for mutating tools (P10-AGENT).

Every mutating (non-read-only) registered tool declares how its effect
is undone, in exactly one of three honest kinds:

- ``delete`` — the call created one thing; undo deletes that thing
  (``path`` is the owner-scoped HTTP delete route for its id).
- ``restore`` — the call changed something whose previous state is
  kept (artifact versions, a task's previous status, an automation's
  previous on/off); undo puts the previous state back.
- ``none`` — the effect cannot be undone (a delete itself, sent/
  spent/published-to-the-world effects, arbitrary code/shell/file
  writes). The descriptor carries the plain-language reason so the
  activity card labels it "Can't undo" instead of silently offering
  nothing.

The executor attaches the descriptor to every successful mutating
result as ``data["undo"]``; the frontend prefers it over its own
hard-coded card paths. A coverage test pins UNDO_SPECS to the
registry's mutating set, so a new mutating tool cannot ship without
an undo decision.

P48-UNDO: wired handlers also record the inverse in the persistent
undo journal and carry ``undo_journal_id`` in the result. The
descriptor then points at ``POST /undo/{id}`` — one real,
exactly-once undo for creates, edits, deletes (soft-delete
snapshots), settings/model switches and file writes alike. A
journaled tool whose snapshot could not be kept (too large,
secret-shaped file) carries no id and degrades to the honest
per-tool spec below.
"""
from __future__ import annotations

from typing import Any
from urllib.parse import quote

# tool -> (kind, result-id locator, reason-or-None)
# Locator: dotted path into the result dict holding the created id,
# for kind="delete". Restore/none carry a plain-language reason.
UNDO_SPECS: dict[str, tuple[str, str | None, str | None]] = {
    # Created one thing: undo deletes exactly that thing.
    "calendar_create_event": ("delete", "event.id", None),
    "create_note": ("delete", "note.id", None),
    "create_artifact": ("delete", "artifact.id", None),
    "create_automation": ("delete", "automation.id", None),
    "add_life_entry": ("delete", "entry.id", None),
    "memory_save": ("delete", "memory_id", None),
    "publish_artifact": ("delete", "page.id", None),
    "create_project": ("delete", "project.id", None),
    "create_goal": ("delete", "goal.id", None),
    "create_task": ("delete", "task.id", None),
    "edit_photo": ("delete", "media_id", None),
    "create_workflow": ("delete", "workflow.id", None),  # P47 draft
    # P48-NIGHT: undo cancels the queued night task (POST cancel).
    "queue_for_night": ("restore", "item.id",
                        "Cancel it any time before it starts."),
    # Previous state is kept: undo restores it.
    "update_artifact": ("restore", None,
                        "The previous version is kept in history."),
    "update_note": ("restore", None,
                    "The previous note text is kept with the result."),
    "calendar_update_event": ("restore", None,
                              "The previous event is kept in the "
                              "undo journal."),
    "update_task_status": ("restore", None,
                           "Undo moves the task back to its "
                           "previous status."),
    # P47-WORKFLOW-AGENT: real restore — the previous definition
    # was snapshotted; Undo POSTs the version-restore route.
    "update_workflow": ("restore",
                        "workflow.id+previous_version_id",
                        "The previous version is kept in history."),
    "set_workflow_enabled": ("restore", None,
                             "Turn it back off/on the same way."),
    "set_automation_enabled": ("restore", None,
                               "Turn it back off/on the same way."),
    # P47: previous value is carried in the result; the card Undo
    # button restores it in one click (undo_action).
    "set_setting": ("restore", None,
                    "Undo puts the previous setting value back."),
    "switch_model": ("restore", None,
                     "Undo switches back to the previous model."),
    # P48-UNDO: deletes of journaled surfaces restore from the
    # soft-delete snapshot; file writes restore the pre-write
    # snapshot. Without a journal id (snapshot too large or a
    # secret-shaped file) these degrade to honest "none" below.
    "delete_note": ("restore", None,
                    "The deleted note is kept in the undo journal."),
    "delete_artifact": ("restore", None,
                        "The deleted document is kept in the undo "
                        "journal."),
    "write_file": ("restore", None,
                   "The previous file text is kept in the undo "
                   "journal."),
    "edit_file": ("restore", None,
                  "The previous file text is kept in the undo "
                  "journal."),
    # Cannot be undone — labelled, never silent.
    # P49-UNDO: these deletes journal a soft-delete snapshot;
    # undo restores it (automation back off). No journal id ->
    # honest "none" via _JOURNAL_ONLY_RESTORE below.
    "delete_automation": ("restore", None,
                          "The deleted automation is kept in the "
                          "undo journal."),
    "delete_life_entry": ("restore", None,
                          "The deleted entry is kept in the "
                          "undo journal."),
    "calendar_delete_event": ("restore", None,
                              "The deleted event is kept in the "
                              "undo journal."),
    "run_bash": ("none", None,
                 "Shell commands cannot be undone automatically."),
    "execute_code": ("none", None,
                     "Code that ran cannot be undone automatically."),
    "git_commit": ("none", None,
                   "A commit is undone with git, not from here."),
    "generate_image": ("none", None,
                       "The image was created and may have cost "
                       "budget; delete it from Media if unwanted."),
    "render_motion_scene": ("none", None,
                            "The video was created and may have cost "
                            "budget; delete it from Media if unwanted."),
    "speak_text": ("none", None,
                   "The speech file was created; delete it from "
                   "Media if unwanted."),
    "email_create_draft": ("none", None,
                           "Delete the draft in Email if unwanted; "
                           "it was not sent."),
    "create_eval_task": ("none", None,
                         "Delete the eval task if unwanted; it is "
                         "unapproved and has not run."),
    "diary_write": ("none", None,
                    "Diary entries stay in the agent diary."),
    # P48-UNDO: workflow delete restores from the journal snapshot
    # (recreated off; run history is not kept).
    "delete_workflow": ("restore", None,
                        "The deleted workflow is kept in the undo "
                        "journal."),
    # P48-UNDO: undoing is itself final — no redo journal.
    "undo_action": ("none", None,
                    "An undo cannot itself be undone."),
    "run_workflow": ("none", None,
                     "The run already happened and may have spent "
                     "budget or saved/sent things; see its record "
                     "in Work > Activity."),
    "test_workflow_node": ("none", None,
                           "The step test already ran for real; "
                           "a write step's effect was saved/sent "
                           "and cannot be undone from here."),
    # P48-DELEGATE: undoing a delegation stops the run (real
    # POST cancel route below); cancelling itself cannot be undone.
    "delegate_to_agent": ("restore", "delegation.id",
                          "Stop the delegated run."),
    "cancel_delegation": ("none", None,
                          "A stopped delegation cannot be restarted; "
                          "delegate the task again if needed."),
    # RAA-F: a computer action already happened on the real
    # desktop; there is no journal inverse (restore quarantine
    # and stop remove authority, they do not undo clicks).
    "computer_screen": ("none", None,
                      "That computer action already happened "
                      "and cannot be undone from here."),
    "computer_screenshot": ("none", None,
                      "That computer action already happened "
                      "and cannot be undone from here."),
    "computer_move": ("none", None,
                      "That computer action already happened "
                      "and cannot be undone from here."),
    "computer_click": ("none", None,
                      "That computer action already happened "
                      "and cannot be undone from here."),
    "computer_scroll": ("none", None,
                      "That computer action already happened "
                      "and cannot be undone from here."),
    "computer_drag": ("none", None,
                      "That computer action already happened "
                      "and cannot be undone from here."),
    "computer_type": ("none", None,
                      "That computer action already happened "
                      "and cannot be undone from here."),
    "computer_keys": ("none", None,
                      "That computer action already happened "
                      "and cannot be undone from here."),
    "computer_open_app": ("none", None,
                      "That computer action already happened "
                      "and cannot be undone from here."),
    "computer_focus_window": ("none", None,
                      "That computer action already happened "
                      "and cannot be undone from here."),
    "computer_stop": ("none", None,
                      "Computer control stays off; turn it back "
                      "on in Settings if you want it."),

    # P50-JARVIS: journaled inverses — re-queue the night task
    # (while its start is still ahead) / restore telling prefs.
    "cancel_night_item": ("restore", None,
                          "Undo re-queues the night task while "
                          "its start time is still ahead."),
    "set_telling_preferences": ("restore", None,
                                "Undo puts the previous telling "
                                "preferences back."),
    # P51-JARVIS: edit restores via the journal; a run that
    # happened cannot be undone, said plainly.
    "update_automation": ("restore", None,
                          "Undo puts the previous name, schedule "
                          "and task back."),
    "run_automation_now": ("none", None,
                           "A run that has happened cannot be "
                           "undone; its record is in the "
                           "automation history."),
}

# Delete routes per tool (owner-scoped HTTP API, same paths the
# activity card already used for the P9 creates).
_DELETE_PATHS = {
    "calendar_create_event": "/calendar/events/{id}",
    "create_note": "/quick-notes/{id}",
    "create_artifact": "/artifacts/{id}",
    "create_automation": "/automations/{id}",
    "add_life_entry": "/life/entries/{id}",
    "memory_save": "/memory/{id}",
    "publish_artifact": "/distribution/pages/{id}",
    "create_project": "/projects/{id}",
    "create_goal": "/goals/{id}",
    "create_task": "/tasks/{id}",
    "edit_photo": "/media/{id}",
    "create_workflow": "/workflows/{id}",  # P47-WORKFLOW-AGENT
}

# Restore routes per tool (P47-WORKFLOW-AGENT): POST routes that put
# the previous state back for real. Locator is "id.path+version.path"
# into the result dict. Restore tools without an entry keep the
# plain-language note only.
_RESTORE_PATHS = {
    "update_workflow": "/workflows/{id}/versions/{version_id}/restore",
    # P48-DELEGATE: single-id restore — POST cancels the run.
    "delegate_to_agent": "/runs/{id}/cancel",
    "queue_for_night": "/night/queue/{id}/cancel",  # P48-NIGHT
}

# Tools whose restore exists only through the journal (P48-UNDO):
# no journal id in the result means no undo was kept.
_JOURNAL_ONLY_RESTORE = frozenset({
    "delete_note", "delete_artifact", "delete_workflow",
    "write_file", "edit_file",
    # P49-UNDO
    "delete_automation", "delete_life_entry",
    "calendar_delete_event", "calendar_update_event",
    "update_task_status",
    # P50-JARVIS
    "cancel_night_item", "set_telling_preferences",
    # P51-JARVIS
    "update_automation",
})


def _dig(result: dict[str, Any], dotted: str) -> Any:
    value: Any = result
    for part in dotted.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def undo_descriptor(tool_name: str,
                    result: Any) -> dict[str, Any] | None:
    """Undo descriptor for one successful mutating result, else None.

    Read-only/unknown tools and error results get None. A delete-kind
    tool whose result carries no id degrades to an honest ``none``
    rather than offering a broken Undo button.
    """
    spec = UNDO_SPECS.get(tool_name)
    if spec is None or not isinstance(result, dict):
        return None
    # P18-AUTO-AGENT: an ok=False result created/changed nothing —
    # offering Undo for it (deleting an id that may not exist, or
    # "restoring" a change that never happened) is untruthful.
    if result.get("error") or result.get("ok") is False:
        return None
    # FIX7-JARVIS: a deduplicated repeat changed nothing, even
    # when the copied result carries the original's journal id.
    if result.get("deduplicated") is True:
        return {"kind": "none",
                "reason": "That already existed, so this call "
                          "changed nothing to undo."}
    # P48-UNDO: a journaled action undoes through the journal —
    # exactly once, owner-scoped — whatever its per-tool kind.
    journal_id = result.get("undo_journal_id")
    if isinstance(journal_id, str) and journal_id.strip():
        return {"kind": "restore",
                "path": f"/undo/{quote(journal_id.strip(), safe='')}",
                "method": "POST", "label": "Undo",
                "reason": "Kept in the undo journal."}
    kind, locator, reason = spec
    # FIX6-JARVIS: a deduped repeat created nothing — its Undo
    # (cancel the night task / stop the delegation) would act on
    # the original from a call that did nothing.
    if result.get("created") is False or (
            isinstance(result.get("delegation"), dict)
            and result["delegation"].get("deduplicated")):
        return {"kind": "none",
                "reason": "That already existed, so this call "
                          "changed nothing to undo."}
    if kind == "restore" and tool_name in _JOURNAL_ONLY_RESTORE:
        # The snapshot could not be kept (too large, secret-shaped
        # file, no owner): say so instead of a note-only restore.
        return {"kind": "none",
                "reason": "No undo copy could be kept for this "
                          "one, so it cannot be undone."}
    if kind == "delete":
        created_id = _dig(result, locator or "")
        template = _DELETE_PATHS.get(tool_name)
        # P21-AUTO-AGENT: only a real id (text or integer) builds a
        # delete path — a dict/list/bool result value offered an
        # Undo button pointing at a nonsense route.
        if template and ((isinstance(created_id, str)
                          and created_id.strip())
                         or (isinstance(created_id, int)
                             and not isinstance(created_id, bool))):
            return {"kind": "delete",
                    "path": template.format(
                        id=quote(str(created_id).strip(), safe="")),
                    "label": "Undo"}
        return {"kind": "none",
                "reason": "Undo is not available for this result."}
    if kind == "restore":
        template = _RESTORE_PATHS.get(tool_name)
        if template and locator and "+" not in locator:
            # P48-DELEGATE single-id restore (delegate -> cancel).
            # P48-NIGHT: single-id restore (cancel the queued item).
            created_id = _dig(result, locator)
            if isinstance(created_id, str) and created_id.strip():
                return {"kind": "restore",
                        "path": template.format(
                            id=quote(created_id.strip(), safe="")),
                        "method": "POST", "label": "Undo",
                        "reason": reason or ""}
            return {"kind": "restore", "reason": reason or ""}
        if template and locator and "+" in locator:
            id_path, version_path = locator.split("+", 1)
            created_id = _dig(result, id_path)
            version_id = _dig(result, version_path)
            if (isinstance(created_id, str) and created_id.strip()
                    and isinstance(version_id, str)
                    and version_id.strip()):
                return {"kind": "restore",
                        "path": template.format(
                            id=quote(created_id.strip(), safe=""),
                            version_id=quote(version_id.strip(),
                                             safe="")),
                        "method": "POST", "label": "Undo",
                        "reason": reason or ""}
        return {"kind": "restore", "reason": reason or ""}
    return {"kind": "none", "reason": reason or "This cannot be undone."}
