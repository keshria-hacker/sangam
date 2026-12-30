"""restore_quarantine.py — SAFE-0 Batch 1: restore must not revive authority.

A restored/copied/imported database (or a database adopted from the
other data home on a mode switch) carries live authority with it:
armed workflows/automations, personal API tokens, paired devices,
sessions, pending approvals and blanket ``allow_always`` grants.
None of that may come back live just because a file was copied.
This module quarantines it in place, at the SQLite level, before
the backend serves anything:

- workflows/automations: switched off, next run cleared, workflow
  webhook token/secret cleared (fresh ones mint on next save);
- personal API tokens and paired devices: revoked;
- pending pairings, auth sessions, phone-approval tokens: deleted;
- password-reset tokens: marked used;
- pending agent/hook approvals: expired, never decided for you;
- tool permissions: ``allow_always`` back to ``ask``;
- custom agents: ``automatic`` approval back to ``default``,
  MCP exposure and share links off;
- public chat/message snapshot links: deleted (RI-D);
- scheduled/webhook run triggers: switched off, webhook
  secret cleared (RI-D);
- MCP/OpenAPI tool servers: disabled until re-approved;
- integration rows that hold a stored credential and can act
  outward on their own (RJ-A): result-posting connections
  (Slack/GitHub/webhook), email and CalDAV accounts, private
  calendar subscriptions, watched folder/repo syncs, telemetry
  export, provider connections and public embed widgets are
  switched off; notification channels (Telegram/email/Gotify)
  are auto-disabled with a plain reason the Settings page
  already shows; published-page links are revoked (republish
  mints a fresh link); shared-folder grants (RZ-A) are revoked
  and their pending undo entries expire, so undo cannot revive
  a grant after a restore. The rows and their encrypted credentials
  are kept, so the owner reviews and turns back on only what
  they still want — nothing posts, sends, syncs, exports or
  spends just because a backup file was copied in.

Queued durable tasks, background turns and night items are
cancelled (RAG-C), project member grants are removed, artifact
MCP-binding consent records are deleted and waiting media jobs
are cancelled (RAH-A), so no waiting work or shared access
revives either. Content (chats,
notes, files, the workflows themselves) is kept.
Only authority is quarantined. Every table/column is checked for
existence first, so an old backup missing newer tables quarantines
what it has instead of failing the restore. Counts are returned
for the plain record the caller writes; no secret values are read.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# (count key, SQL template). ``{now}`` is bound, never interpolated
# from user input; table/column names are literals from this file.
_STATEMENTS: tuple[tuple[str, str], ...] = (
    ("workflows_off",
     "UPDATE workflows SET enabled=0, next_run=NULL "
     "WHERE enabled NOT IN (0, '0', 'false', 'False')"),
    ("automations_off",
     "UPDATE automations SET enabled=0, next_run=NULL "
     "WHERE enabled NOT IN (0, '0', 'false', 'False')"),
    ("personal_api_tokens_revoked",
     "UPDATE personal_api_tokens SET revoked_at=:now "
     "WHERE revoked_at IS NULL"),
    ("paired_devices_revoked",
     "UPDATE paired_devices SET revoked_at=:now "
     "WHERE revoked_at IS NULL"),
    ("pending_pairings_deleted", "DELETE FROM pending_pairings"),
    ("auth_sessions_deleted", "DELETE FROM auth_sessions"),
    ("phone_approval_tokens_deleted",
     "DELETE FROM phone_approval_tokens"),
    ("password_reset_tokens_used",
     "UPDATE password_reset_tokens SET used=1 WHERE used IN (0, '0')"),
    ("agent_approvals_expired",
     "UPDATE agent_approvals SET status='expired', decided_at=:now "
     "WHERE status='pending'"),
    ("hook_approvals_expired",
     "UPDATE hook_approvals SET status='expired' "
     "WHERE status='pending'"),
    ("tool_permissions_ask",
     "UPDATE tool_permissions SET choice='ask' "
     "WHERE choice='allow_always'"),
    # RAC-A: the policy gate reads strip/lower ``auto``/``never``
    # as automatic too, so a restored agent spelled that way
    # revived automatic approval past quarantine. RAC judge:
    # Python strip() also eats tabs/newlines, SQLite trim()
    # does not — normalise every whitespace spelling first.
    ("agents_automatic_reset",
     "UPDATE custom_agents SET approval_policy='default' "
     "WHERE lower(trim(replace(replace(replace(replace(replace("
     "replace(replace(replace(approval_policy, '-', ' '), "
     "'_', ' '), char(9), ' '), char(10), ' '), char(13), ' '), "
     "'  ', ' '), '  ', ' '), '  ', ' '))) "
     "IN ('automatic', 'auto', 'never', "
     "'never ask', 'dont ask', 'do not ask', 'don''t ask')"),
    ("mcp_servers_off",
     "UPDATE mcp_servers SET enabled=0 "
     "WHERE enabled NOT IN (0, '0', 'false', 'False')"),
    ("openapi_servers_off",
     "UPDATE openapi_tool_servers SET enabled=0 "
     "WHERE enabled NOT IN (0, '0', 'false', 'False')"),
    # RI-D: public chat snapshot links are share authority too —
    # a restored database must not revive a link the owner may
    # already have revoked after the backup was taken.
    ("chat_shares_deleted", "DELETE FROM chat_shares"),
    ("chat_message_shares_deleted", "DELETE FROM chat_message_shares"),
    # RI-D: scheduled/webhook run triggers can start automations
    # and agent tasks; they come back switched off like workflows.
    ("run_triggers_off",
     "UPDATE run_triggers SET enabled=0, next_fire_at=NULL "
     "WHERE enabled NOT IN (0, '0', 'false', 'False')"),
    # RJ-A: integration rows with a stored credential must not
    # come back able to act outward by themselves. Switched off,
    # never deleted — the encrypted credential stays for the
    # owner to review and re-enable deliberately.
    ("automation_integrations_off",
     "UPDATE automation_integrations SET enabled=0 "
     "WHERE enabled NOT IN (0, '0', 'false', 'False')"),
    ("email_accounts_off",
     "UPDATE email_accounts SET enabled=0 "
     "WHERE enabled NOT IN (0, '0', 'false', 'False')"),
    ("caldav_accounts_off",
     "UPDATE caldav_accounts SET enabled=0 "
     "WHERE enabled NOT IN (0, '0', 'false', 'False')"),
    ("calendar_subscriptions_off",
     "UPDATE calendar_subscriptions SET enabled=0 "
     "WHERE enabled NOT IN (0, '0', 'false', 'False')"),
    ("watched_folders_off",
     "UPDATE watched_folders SET enabled=0 "
     "WHERE enabled NOT IN (0, '0', 'false', 'False')"),
    ("telemetry_configs_off",
     "UPDATE telemetry_configs SET enabled=0 "
     "WHERE enabled NOT IN (0, '0', 'false', 'False')"),
    ("provider_keys_off",
     "UPDATE provider_keys SET enabled=0 "
     "WHERE enabled NOT IN (0, '0', 'false', 'False')"),
    ("embed_widgets_off",
     "UPDATE embed_widgets SET enabled=0 "
     "WHERE enabled NOT IN (0, '0', 'false', 'False')"),
    # RJ-A: a published-page link is public share authority, like
    # the chat links RI-D deletes; revoke it (the page record and
    # its content stay, republish mints a fresh link).
    ("published_pages_revoked",
     "UPDATE published_pages SET revoked_at=:now "
     "WHERE revoked_at IS NULL"),
    # RZ-A: a shared-folder grant is authority over this
    # computer's files; a restored database must not revive it
    # (the owner may have revoked it after the backup, and the
    # folder may not even be theirs on this machine). Rows stay
    # for review; re-sharing is one deliberate click.
    ("folder_grants_revoked",
     "UPDATE folder_grants SET revoked_at=:now "
     "WHERE revoked_at IS NULL"),
    # RZ-A: the undo entry for a grant change could otherwise
    # re-grant after the restore — expire it like approvals.
    ("folder_grant_undo_expired",
     "UPDATE undo_journal SET status='undone' "
     "WHERE inverse_kind='folder_grant_restore' "
     "AND status='pending'"),
    # RAA-F: computer control is authority over this computer's
    # mouse/keyboard/screen; a restored database must not revive
    # it switched on, with a live session scope, or with approvals
    # waiting. Off + session revoked + pending cancelled, and any
    # undo entry that could revive it expires.
    ("computer_control_off",
     "UPDATE computer_control_state SET enabled=0, "
     "session_expires_at=NULL, session_granted_at=NULL, "
     "steps_since_approval=0 "
     "WHERE enabled NOT IN (0, '0', 'false', 'False') "
     "OR session_expires_at IS NOT NULL"),
    ("computer_control_pending_cancelled",
     "UPDATE computer_control_pending SET status='cancelled' "
     "WHERE status IN ('pending', 'approved')"),
    ("computer_control_undo_expired",
     "UPDATE undo_journal SET status='undone' "
     "WHERE inverse_kind LIKE 'computer_control%' "
     "AND status='pending'"),
    # RAG-C: queued work is execution authority too — a restored
    # durable task / background turn / night item came back live
    # and could run (and spend) after the restore with no fresh
    # approval, exactly the armed-automation class above.
    # Finished rows keep their history; only waiting work stops.
    ("durable_tasks_cancelled",
     "UPDATE durable_tasks SET status='cancelled' "
     "WHERE status IN ('queued', 'claimed')"),
    ("background_turns_cancelled",
     "UPDATE background_turns SET status='cancelled' "
     "WHERE status IN ('queued', 'running')"),
    ("night_items_cancelled",
     "UPDATE night_items SET status='cancelled' "
     "WHERE status IN ('queued', 'running')"),
    # RAG-C: a project member grant is authority over the
    # owner's project (the share-link class RI-D deletes); a
    # restored database must not revive a grant the owner may
    # have removed after the backup. No revoked column exists,
    # so the grant row goes; re-sharing is one deliberate click.
    ("project_members_removed", "DELETE FROM project_members"),
    # RAH-A: an artifact's MCP-binding record is the owner's
    # consent for that artifact to call bound tools — restored
    # consent the owner may have unbound after the backup must
    # not revive (the project-member class above). Ordinary
    # artifact state keys are kept.
    ("artifact_mcp_bindings_removed",
     "DELETE FROM artifact_kv_entries "
     "WHERE lower(\"key\") LIKE 'mcp:%'"),
    # RAH-A: a media job waiting on approval (or pending/
    # running/queued) is queued spend like a durable task —
    # restored, it could be approved/run and spend with no
    # fresh decision. Finished jobs keep their history.
    ("media_jobs_cancelled",
     "UPDATE media_jobs SET status='cancelled', "
     "error='Cancelled after a restore, so restored work "
     "cannot run by itself. Run it again if you still want it.' "
     "WHERE status IN ('pending', 'running', 'queued', "
     "'awaiting_approval')"),
    # RAH-C: a security run's browser approval flags are the
    # owner's human gate for automation/security-test browsing
    # (the engagement-plan class above) — a restored run came
    # back pre-approved, so browsing could run under an
    # approval the owner may have withdrawn after the backup.
    # The run and its findings stay; approve again to browse.
    # RAH judge: waiting workflow/crawl/crew work and approved
    # eval/trained-model authority revived beside the media/
    # durable work RAH-A/RAG-C cancelled. A paused workflow run
    # resumes send/spend steps under its old approval, a crawl
    # fetches, an approved suite/dataset runs spend, and an
    # active trained model serves — none may come back live.
    ("workflow_runs_cancelled",
     "UPDATE workflow_runs SET status='cancelled' "
     "WHERE status IN ('pending', 'running', 'paused', "
     "'awaiting_input')"),
    ("crawl_jobs_cancelled",
     "UPDATE crawl_jobs SET status='cancelled' "
     "WHERE status IN ('pending', 'running', 'queued')"),
    ("crew_runs_cancelled",
     "UPDATE crew_runs SET status='cancelled' "
     "WHERE status IN ('pending', 'running', 'queued')"),
    ("eval_approvals_dropped",
     "UPDATE eval_suites SET approved=0 "
     "WHERE approved NOT IN (0, '0', 'false', 'False')"),
    ("eval_approvals_dropped",
     "UPDATE annotation_eval_datasets SET approved=0 "
     "WHERE approved NOT IN (0, '0', 'false', 'False')"),
    # RAI judge: an approved eval task is the same spend
    # approval as an approved suite/dataset — it came back
    # live beside them.
    ("eval_approvals_dropped",
     "UPDATE eval_tasks SET approved=0 "
     "WHERE approved NOT IN (0, '0', 'false', 'False')"),
    ("trained_models_deactivated",
     "UPDATE trained_models SET status='registered' "
     "WHERE status='active'"),
    # RAI-A: waiting runs in every other run table, a pending/
    # executing security run itself, its allowlist scope
    # targets, active budget holds, and pending undo entries
    # that restore armed things revived beside the work above.
    ("agent_runs_cancelled",
     "UPDATE agent_runs SET status='cancelled' WHERE status IN "
     "('pending', 'running', 'queued', 'planned', 'paused', "
     "'awaiting_input', 'awaiting_approval', 'executing', "
     "'claimed')"),
    ("research_jobs_cancelled",
     "UPDATE research_jobs SET status='cancelled' WHERE status "
     "IN ('pending', 'running', 'queued', 'planned', 'paused', "
     "'awaiting_input', 'awaiting_approval', 'executing', "
     "'claimed')"),
    ("automation_runs_cancelled",
     "UPDATE automation_runs SET status='cancelled' WHERE "
     "status IN ('pending', 'running', 'queued', 'planned', "
     "'paused', 'awaiting_input', 'awaiting_approval', "
     "'executing', 'claimed')"),
    ("eval_suite_runs_cancelled",
     "UPDATE eval_suite_runs SET status='cancelled' WHERE "
     "status IN ('pending', 'running', 'queued', 'planned', "
     "'paused', 'awaiting_input', 'awaiting_approval', "
     "'executing', 'claimed')"),
    ("team_pipeline_runs_cancelled",
     "UPDATE team_pipeline_runs SET status='cancelled' WHERE "
     "status IN ('pending', 'running', 'queued', 'planned', "
     "'paused', 'awaiting_input', 'awaiting_approval', "
     "'executing', 'claimed')"),
    ("data_analysis_runs_cancelled",
     "UPDATE data_analysis_runs SET status='cancelled' WHERE "
     "status IN ('pending', 'running', 'queued', 'planned', "
     "'paused', 'awaiting_input', 'awaiting_approval', "
     "'executing', 'claimed')"),
    ("workbench_runs_cancelled",
     "UPDATE workbench_runs SET status='cancelled' WHERE "
     "status IN ('pending', 'running', 'queued', 'planned', "
     "'paused', 'awaiting_input', 'awaiting_approval', "
     "'executing', 'claimed')"),
    ("backup_runs_cancelled",
     "UPDATE backup_runs SET status='cancelled' WHERE status "
     "IN ('pending', 'running', 'queued', 'planned', 'paused', "
     "'awaiting_input', 'awaiting_approval', 'executing', "
     "'claimed')"),
    ("security_runs_cancelled",
     "UPDATE security_runs SET status='cancelled' "
     "WHERE status IN ('pending', 'executing', 'running', "
     "'queued', 'approved')"),
    ("security_allowlist_removed",
     "DELETE FROM security_allowlist_targets"),
    ("budget_reservations_settled",
     "UPDATE budget_reservations SET status='settled', "
     "settled_at=:now WHERE status='active'"),
    ("authority_undo_expired",
     "UPDATE undo_journal SET status='undone' "
     "WHERE inverse_kind IN ('workflow_restore', "
     "'automation_restore', 'run_trigger_restore', "
     "'agent_restore', 'automation_integration_restore', "
     "'media_job_restore', 'research_job_restore', "
     # RAJ-A: a setting/telling undo can switch scheduled
     # runs/telling back on, and a night requeue re-queues
     # overnight spend — restored undo must not revive them.
     "'setting_restore', 'telling_restore', "
     "'night_requeue') "
     "AND status='pending'"),
    # RAJ-A: a pending telling event speaks/notifies after
    # the restore, and an approved proposal is ready to
    # apply — both are authority the owner may have
    # withdrawn after the backup. Content stays; approve
    # again to apply.
    ("telling_events_acknowledged",
     "UPDATE telling_events SET status='acknowledged' "
     "WHERE status='pending'"),
    ("proposal_approvals_dropped",
     "UPDATE eval_suite_proposals SET status='proposed' "
     "WHERE status='approved'"),
    ("proposal_approvals_dropped",
     "UPDATE improvement_proposals SET status='proposed' "
     "WHERE status='approved'"),
    ("proposal_approvals_dropped",
     "UPDATE team_skill_proposals SET status='proposed' "
     "WHERE status='approved'"),
    # RAS-A: a security-catalog enablement is authority to
    # run that catalog tool — a restored backup must not
    # revive a tool the owner disabled after the backup.
    # Rows stay; re-enable deliberately in Settings.
    ("security_catalog_off",
     "UPDATE security_catalog_settings SET enabled=0 "
     "WHERE enabled NOT IN (0, '0', 'false', 'False')"),
    ("security_browser_approvals_dropped",
     "UPDATE security_runs SET browser_automation_approved=0, "
     "browser_security_approved=0 "
     "WHERE browser_automation_approved NOT IN "
     "(0, '0', 'false', 'False') "
     "OR browser_security_approved NOT IN "
     "(0, '0', 'false', 'False')"),
)

# RJ-A: notification channels have no ``enabled`` column — they
# send when an event toggle is on. Quarantine uses the existing
# auto-disable the Settings page already explains in plain
# words; saving the channel (or a successful test) turns it
# back on. Only channels that could actually send are counted.
_RESTORE_DISABLED_REASON = (
    "Switched off after a restore, so restored data cannot send "
    "messages by itself. Check this channel, then save it or "
    "send a successful test to turn it back on.")

_GOTIFY_TOGGLES = (
    "notify_run_finished", "notify_run_failed",
    "notify_agent_needs_input", "notify_scheduled_task_done",
    "notify_backup_succeeded", "notify_backup_failed",
    "notify_system_alert", "notify_calendar_reminder",
)


def _quarantine_notify_channels(conn, tables, counts):
    """Auto-disable live notification channels (RJ-A).

    Column-adaptive: old backups missing ``disabled_reason``
    still switch off. Rows are judged in Python and updated by
    id with literal SQL (no interpolated identifiers).
    """
    def is_off(value):
        return value is None or value in (0, "0", "false", "False")
    if "notify_channels" in tables:
        columns = _columns(conn, "notify_channels")
        if {"auto_disabled", "events_json"} <= columns:
            rows = conn.execute(
                "SELECT rowid, auto_disabled, events_json "
                "FROM notify_channels").fetchall()

            def events_live(raw):
                # RAI-C: the reader judges truthiness
                # (bool(stored.get(event))), so 1/"yes" events
                # are live — substring-matching "true" let
                # those channels come back sending.
                try:
                    stored = json.loads(raw) if raw else None
                except (ValueError, TypeError, RecursionError):
                    return False
                return isinstance(stored, dict) and any(
                    bool(value) for value in stored.values())

            live = [r[0] for r in rows
                    if is_off(r[1]) and events_live(r[2])]
            for row_id in live:
                if "disabled_reason" in columns:
                    conn.execute(
                        "UPDATE notify_channels SET auto_disabled=1, "
                        "disabled_reason=:reason WHERE rowid=:id",
                        {"reason": _RESTORE_DISABLED_REASON,
                         "id": row_id})
                else:
                    conn.execute(
                        "UPDATE notify_channels SET auto_disabled=1 "
                        "WHERE rowid=:id", {"id": row_id})
            if live:
                counts["notify_channels_off"] = len(live)
    if "gotify_channels" in tables:
        columns = _columns(conn, "gotify_channels")
        toggles = [t for t in _GOTIFY_TOGGLES if t in columns]
        if "auto_disabled" in columns and toggles:
            # Toggle names are module constants; select * and
            # judge by name in Python, never interpolate SQL.
            cursor = conn.execute("SELECT rowid, * FROM gotify_channels")
            names = [d[0] for d in cursor.description]
            live = []
            for row in cursor.fetchall():
                record = dict(zip(names, row))
                if is_off(record.get("auto_disabled")) and any(
                        not is_off(record.get(t)) for t in toggles):
                    live.append(record["rowid"])
            for row_id in live:
                if "disabled_reason" in columns:
                    conn.execute(
                        "UPDATE gotify_channels SET auto_disabled=1, "
                        "disabled_reason=:reason WHERE rowid=:id",
                        {"reason": _RESTORE_DISABLED_REASON,
                         "id": row_id})
                else:
                    conn.execute(
                        "UPDATE gotify_channels SET auto_disabled=1 "
                        "WHERE rowid=:id", {"id": row_id})
            if live:
                counts["gotify_channels_off"] = len(live)


# Optional-column clears, applied only when the column exists.
_OPTIONAL_CLEARS: tuple[tuple[str, str, str], ...] = (
    ("workflows", "webhook_token",
     "UPDATE workflows SET webhook_token=NULL "
     "WHERE webhook_token IS NOT NULL"),
    ("workflows", "webhook_secret",
     "UPDATE workflows SET webhook_secret=NULL "
     "WHERE webhook_secret IS NOT NULL"),
    ("automations", "running_token",
     "UPDATE automations SET running_token=NULL, running_since=NULL "
     "WHERE running_token IS NOT NULL"),
    ("custom_agents", "mcp_enabled",
     "UPDATE custom_agents SET mcp_enabled=0 "
     "WHERE mcp_enabled NOT IN (0, '0', 'false', 'False')"),
    ("custom_agents", "share_token",
     "UPDATE custom_agents SET share_token=NULL, "
     "share_visibility='private' WHERE share_token IS NOT NULL"),
    # SB-08: restored share authority must not revive — agent
    # expiry and the whole note-share state clear with the token.
    ("custom_agents", "share_expires_at",
     "UPDATE custom_agents SET share_expires_at=NULL "
     "WHERE share_expires_at IS NOT NULL"),
    ("quick_notes", "share_token_hash",
     "UPDATE quick_notes SET share_token_hash=NULL, "
     "share_expires_at=NULL WHERE share_token_hash IS NOT NULL"),
    ("quick_notes", "share_snapshot_body",
     "UPDATE quick_notes SET share_snapshot_title=NULL, "
     "share_snapshot_body=NULL WHERE share_snapshot_body IS NOT NULL"),
    # RI-D: the trigger webhook secret clears with the switch-off,
    # so an old webhook address cannot fire a re-enabled trigger.
    ("run_triggers", "webhook_token_hash",
     "UPDATE run_triggers SET webhook_token_hash=NULL "
     "WHERE webhook_token_hash IS NOT NULL"),
)


def _quarantine_scheduled_runs(conn, tables, counts):
    """Round L: the owner's scheduled-runs switch is execution
    authority in the settings blob; a restored backup must not
    revive it (workflows/automations/triggers already come back
    off above — this closes the switch itself). Only an explicit
    on is counted/changed; damaged blobs are left untouched."""
    if "user_preferences" not in tables:
        return
    if "settings_json" not in _columns(conn, "user_preferences"):
        return
    rows = conn.execute(
        "SELECT user_id, settings_json FROM user_preferences").fetchall()
    for user_id, raw in rows:
        try:
            blob = json.loads(raw) if raw else None
        except (ValueError, TypeError, RecursionError):
            continue
        if not isinstance(blob, dict):
            continue
        stored = blob.get("scheduled_runs")
        changed = False
        if isinstance(stored, dict) and stored.get("enabled") is True:
            blob["scheduled_runs"] = {"enabled": False}
            counts["scheduled_runs_off"] = \
                counts.get("scheduled_runs_off", 0) + 1
            changed = True
        # RAJ-A: telling/night switches live in the same blob
        # — a restored backup must not revive proactive
        # speaking or overnight spend the owner switched off
        # after the backup. Other prefs (quiet hours, caps)
        # stay for review.
        for key, count_key in (("telling", "telling_off"),
                               ("night", "night_off")):
            section = blob.get(key)
            if isinstance(section, dict) \
                    and section.get("enabled") is True:
                blob[key] = {**section, "enabled": False}
                counts[count_key] = counts.get(count_key, 0) + 1
                changed = True
        # RAK-A: LAN/phone access is inbound authority in the
        # same blob — a restored backup must not revive it
        # (the reader judges truthiness, so any truthy
        # spelling is on). LAN_REQUIRE_TLS is kept: turning
        # the stricter requirement off would weaken, not
        # quarantine.
        if blob.get("LAN_ENABLED") or blob.get("LAN_ALLOW_HTTP"):
            blob["LAN_ENABLED"] = False
            blob["LAN_ALLOW_HTTP"] = False
            counts["lan_access_off"] = \
                counts.get("lan_access_off", 0) + 1
            changed = True
        # RAN-A: consent switches in the same blob — a restored
        # backup must not revive telemetry consent, custom CSS
        # or location sharing the owner switched off after the
        # backup. The CSS text / home location stay for review.
        for key, count_key in (
                ("analyticsOptIn", "analytics_opt_in_off"),
                ("customCssEnabled", "custom_css_off"),
                ("geolocationEnabled", "geolocation_off"),
                # RAN judge: opt-in auto web search, pixel-RAG
                # screenshot reading and voice auto-speak/
                # auto-send are consent/send switches too.
                # webSearchEnabled is default-on opt-out, so
                # it stays as the owner left it.
                ("autoWebSearchEnabled", "auto_web_search_off"),
                ("pixelRagEnabled", "pixel_rag_off"),
                ("voiceAutoSpeak", "voice_auto_speak_off"),
                ("voiceAutoSend", "voice_auto_send_off"),
                # RAO-A: file/mail fast-search indexing is a
                # default-off opt-in consent switch too.
                # Default-on memory/voice switches stay.
                ("filesFastSearch", "files_fast_search_off"),
                ("emailFastSearch", "email_fast_search_off"),
                # RAP-A: prompt autocomplete (default-off,
                # spends the system model) and auto-copy
                # (default-off clipboard overwrite) are
                # consent switches too. Default-on title/
                # memory switches stay.
                ("promptAutocomplete",
                 "prompt_autocomplete_off"),
                ("autoCopyResponse",
                 "auto_copy_response_off"),
                # RAQ-A: render-user-markdown (default-off)
                # is a consent switch too — restored on, the
                # owner's own messages render markdown links/
                # images again. Default-on title/tags/
                # follow-up switches stay.
                ("renderUserMarkdown",
                 "render_user_markdown_off"),
                # RAS-A: context compression (default-off,
                # rewrites tool output before sending) and
                # response cache (default-off, reuses stored
                # replies) are consent switches too.
                # Default-on title/memory switches stay.
                ("contextCompression",
                 "context_compression_off"),
                ("responseCache", "response_cache_off"),
                # RAW-A: insert-follow-up (plants generated
                # text in the composer) is a default-off
                # consent switch too. temporaryChatByDefault
                # and displayUsername stay (RAR/RAS pins).
                ("insertFollowUpToInput",
                 "insert_follow_up_off")):
            if blob.get(key) is True:
                blob[key] = False
                counts[count_key] = counts.get(count_key, 0) + 1
                changed = True
        # RAS judge: full-document upload mode is consent to
        # send whole documents; a restored backup must not
        # revive it (relevant-parts is the safe default).
        # RAU-A: a weakened approval gate is blanket-allow
        # authority in the same blob — requireApproval
        # emptied (write_file/run_bash no longer ask) or the
        # typed-decision threshold lowered revived past
        # quarantine while tool_permissions allow_always was
        # reset above. Restore the default gate strength;
        # extra entries the owner added stay, and default-on
        # title/memory switches stay as left.
        _gate = blob.get("requireApproval")
        _default_gate = ["write_file", "run_bash", "mcp_write"]
        _gate_weak = isinstance(_gate, list) and any(
            entry not in _gate for entry in _default_gate)
        _threshold = blob.get("decisionConfidenceThreshold")
        _threshold_weak = isinstance(_threshold, (int, float)) \
            and not isinstance(_threshold, bool) \
            and _threshold < 0.9
        if _gate_weak or _threshold_weak:
            if _gate_weak:
                blob["requireApproval"] = _default_gate + [
                    entry for entry in _gate
                    if entry not in _default_gate]
            if _threshold_weak:
                blob["decisionConfidenceThreshold"] = 0.9
            counts["approval_gate_restored"] = \
                counts.get("approval_gate_restored", 0) + 1
            changed = True
        # RAV-A: voice/graph engine base URLs repoint
        # speech/graph traffic (the settings sensitive-keys
        # twin); a restored backup must not revive them.
        if blob.get("voiceEngineBaseUrl") or \
                blob.get("graphServerBaseUrl"):
            blob["voiceEngineBaseUrl"] = ""
            blob["graphServerBaseUrl"] = ""
            counts["engine_urls_cleared"] = \
                counts.get("engine_urls_cleared", 0) + 1
            changed = True
        # RAW-A: agentMaxSteps above the default is spend
        # authority in the same blob (the approval-threshold
        # twin); a restored backup must not revive a higher
        # cap the owner lowered after the backup. At/below
        # the default stays as the owner left it.
        _steps = blob.get("agentMaxSteps")
        if isinstance(_steps, (int, float)) \
                and not isinstance(_steps, bool) \
                and _steps > 8:
            blob["agentMaxSteps"] = 8
            counts["agent_max_steps_restored"] = \
                counts.get("agent_max_steps_restored", 0) + 1
            changed = True
        # RAX-A: a weakened memory review (saved memory used
        # without the owner reviewing it first) is a lowered
        # human gate in the same blob (the requireApproval
        # twin), and web-search results / response-cache
        # retention above the default are spend/retention
        # authority (the agentMaxSteps twin). Restore the
        # default gate/caps; at/below the default and text
        # settings (placeholder/background image) stay as
        # the owner left them, for review.
        if blob.get("memoryReviewBeforeUse") is False:
            blob["memoryReviewBeforeUse"] = True
            counts["memory_review_restored"] = \
                counts.get("memory_review_restored", 0) + 1
            changed = True
        for _key, _default, _count_key in (
                ("webSearchMaxResults", 5,
                 "web_search_max_results_restored"),
                ("responseCacheTtlMinutes", 60,
                 "response_cache_ttl_restored"),
                # RAY-A: retrieval passages / reranker
                # passages / image width above the default
                # are context/spend/detail authority (the
                # agentMaxSteps twin); theme-token text
                # stays for review.
                ("retrievalTopK", 5,
                 "retrieval_top_k_restored"),
                ("retrievalRerankerTopK", 3,
                 "retrieval_reranker_top_k_restored"),
                ("imageMaxWidth", 1600,
                 "image_max_width_restored"),
                # RAZ-A: retrieval chunk size/overlap and
                # the full-text threshold above the default
                # are context/spend authority (the
                # retrievalTopK twin); separator text and
                # weight/hybrid tuning stay for review.
                ("chunkSize", 1200,
                 "chunk_size_restored"),
                ("chunkOverlap", 200,
                 "chunk_overlap_restored"),
                ("retrievalFullTextThreshold", 2000,
                 "retrieval_full_text_threshold_restored")):
            _value = blob.get(_key)
            if isinstance(_value, (int, float)) \
                    and not isinstance(_value, bool) \
                    and _value > _default:
                blob[_key] = _default
                counts[_count_key] = \
                    counts.get(_count_key, 0) + 1
                changed = True
        # RBA-A: a spend default mode, separator chunk
        # mode and a lowered large-paste threshold are
        # spend/context authority in the same blob (the
        # agentMaxSteps twin); a restored backup must not
        # revive them. profileBio/separator text stays
        # for review (the customCss precedent).
        if blob.get("defaultMode") in (
                "think", "analyze", "research"):
            blob["defaultMode"] = "chat"
            counts["default_mode_restored"] = \
                counts.get("default_mode_restored", 0) + 1
            changed = True
        if blob.get("chunkMode") == "separator":
            blob["chunkMode"] = "paragraph"
            counts["chunk_mode_restored"] = \
                counts.get("chunk_mode_restored", 0) + 1
            changed = True
        _paste = blob.get("pasteLargeTextThreshold")
        if isinstance(_paste, (int, float)) \
                and not isinstance(_paste, bool) \
                and _paste < 8000:
            blob["pasteLargeTextThreshold"] = 8000
            counts["paste_large_text_threshold_restored"] = \
                counts.get(
                    "paste_large_text_threshold_restored",
                    0) + 1
            changed = True
        if blob.get("defaultUploadMode") == "full":
            blob["defaultUploadMode"] = "relevant"
            counts["default_upload_mode_relevant"] = \
                counts.get("default_upload_mode_relevant", 0) + 1
            changed = True
        if changed:
            conn.execute(
                "UPDATE user_preferences SET settings_json=? "
                "WHERE user_id=?", (json.dumps(blob), user_id))


def _quarantine_engagement_approvals(conn, tables, counts):
    """RAA-G judge defer: an approved security-engagement plan
    is authority to run probe checks; a restored database must
    not revive it approved. The plan stays, back to planned —
    the owner re-approves the exact plan after a restore."""
    if "hunt_campaigns" not in tables:
        return
    if "scope_json" not in _columns(conn, "hunt_campaigns"):
        return
    rows = conn.execute(
        "SELECT rowid, scope_json FROM hunt_campaigns").fetchall()
    for rowid, raw in rows:
        try:
            scope = json.loads(raw) if raw else None
        except (ValueError, TypeError, RecursionError):
            continue
        if not isinstance(scope, dict):
            continue
        engagement = scope.get("engagement")
        # RAB-C: any status that is not plainly "planned" drops
        # back to planned (not only the exact "approved"
        # spelling), and a malformed engagement record is
        # removed whole — restored data keeps no authority in
        # any spelling.
        if engagement is not None and not isinstance(engagement, dict):
            scope.pop("engagement", None)
            conn.execute(
                "UPDATE hunt_campaigns SET scope_json=? "
                "WHERE rowid=?", (json.dumps(scope), rowid))
            counts["engagement_approvals_dropped"] = \
                counts.get("engagement_approvals_dropped", 0) + 1
        elif isinstance(engagement, dict) and \
                engagement.get("status") != "planned":
            engagement["status"] = "planned"
            engagement["approved_at"] = ""
            conn.execute(
                "UPDATE hunt_campaigns SET scope_json=? "
                "WHERE rowid=?", (json.dumps(scope), rowid))
            counts["engagement_approvals_dropped"] = \
                counts.get("engagement_approvals_dropped", 0) + 1


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def quarantine_authority_db(db_path: str | Path) -> dict[str, int]:
    """Quarantine live authority in the SQLite file at ``db_path``.

    Returns per-kind counts (only kinds that changed something).
    Raises ``FileNotFoundError``/``sqlite3.Error`` for a missing or
    unreadable file — the caller decides the plain wording; a
    restore that cannot be quarantined must not go live quietly.
    """
    path = Path(db_path)
    if not path.is_file():
        raise FileNotFoundError(f"database not found: {path}")
    now = datetime.now(UTC).isoformat()
    counts: dict[str, int] = {}
    conn = sqlite3.connect(str(path))
    try:
        tables = _tables(conn)
        with conn:  # one transaction: all quarantined or none
            for key, sql in _STATEMENTS:
                table = sql.split()[1] if sql.startswith("UPDATE") \
                    else sql.split()[2]
                if table not in tables:
                    continue
                # Old backups may lack a column a statement needs;
                # skip that kind rather than fail the whole restore.
                needed = {"revoked_at", "next_run", "decided_at",
                          "choice", "approval_policy", "used",
                          "status", "enabled", "next_fire_at",
                          "inverse_kind", "session_expires_at",
                          "session_granted_at",
                          "steps_since_approval", "error", "key",
                          "browser_automation_approved",
                          "browser_security_approved", "approved",
                          "settled_at"}
                referenced = needed & set(
                    sql.replace("=", " ").replace(",", " ").split())
                if referenced - _columns(conn, table):
                    continue
                cursor = conn.execute(sql, {"now": now})
                if cursor.rowcount and cursor.rowcount > 0:
                    counts[key] = counts.get(key, 0) + cursor.rowcount
            for table, column, clear_sql in _OPTIONAL_CLEARS:
                if table not in tables or column not in _columns(conn, table):
                    continue
                if table == "custom_agents" and column == "share_token" \
                        and "share_visibility" not in _columns(conn, table):
                    clear_sql = ("UPDATE custom_agents SET share_token=NULL "
                                 "WHERE share_token IS NOT NULL")
                if table == "automations" \
                        and "running_since" not in _columns(conn, table):
                    clear_sql = ("UPDATE automations SET running_token=NULL "
                                 "WHERE running_token IS NOT NULL")
                cursor = conn.execute(clear_sql)
                if cursor.rowcount and cursor.rowcount > 0:
                    key = f"{table}_{column}_cleared"
                    counts[key] = counts.get(key, 0) + cursor.rowcount
            _quarantine_notify_channels(conn, tables, counts)
            _quarantine_scheduled_runs(conn, tables, counts)
            _quarantine_engagement_approvals(conn, tables, counts)
    finally:
        conn.close()
    return counts


def plain_quarantine_summary(counts: dict[str, int]) -> str:
    """One plain sentence naming what was quarantined (or nothing)."""
    if not counts:
        return ("No live permissions came back with the restored "
                "data, so nothing needed switching off.")
    labels = {
        "workflows_off": "workflow(s) switched off",
        "automations_off": "automation(s) switched off",
        "personal_api_tokens_revoked": "personal API token(s) revoked",
        "paired_devices_revoked": "paired device(s) revoked",
        "pending_pairings_deleted": "pending pairing(s) removed",
        "auth_sessions_deleted": "sign-in session(s) ended",
        "phone_approval_tokens_deleted": "phone approval token(s) removed",
        "password_reset_tokens_used": "password reset token(s) cancelled",
        "agent_approvals_expired": "pending approval(s) expired",
        "hook_approvals_expired": "pending hook approval(s) expired",
        "tool_permissions_ask": "'allow always' permission(s) back to asking",
        "agents_automatic_reset": "agent(s) back from automatic approval",
        "mcp_servers_off": "MCP server(s) switched off",
        "openapi_servers_off": "imported tool server(s) switched off",
        "chat_shares_deleted": "public conversation link(s) removed",
        "chat_message_shares_deleted": "public message link(s) removed",
        "run_triggers_off": "scheduled/webhook trigger(s) switched off",
        "automation_integrations_off":
            "result-posting connection(s) switched off",
        "email_accounts_off": "email account(s) switched off",
        "caldav_accounts_off": "calendar sync account(s) switched off",
        "calendar_subscriptions_off":
            "private calendar subscription(s) switched off",
        "watched_folders_off": "watched folder/repo sync(s) switched off",
        "telemetry_configs_off": "telemetry export(s) switched off",
        "provider_keys_off":
            "provider connection(s) switched off (saved keys kept; "
            "turn them back on in Settings)",
        "embed_widgets_off": "public embed widget(s) switched off",
        "published_pages_revoked": "published page link(s) revoked",
        "folder_grants_revoked":
            "shared folder(s) no longer shared (share again in "
            "Settings if you still want Sangam to use them)",
        "folder_grant_undo_expired":
            "shared-folder undo entr(ies) expired",
        "engagement_approvals_dropped":
            "security-check plan approval(s) dropped "
            "(approve the plan again to run checks)",
        "computer_control_off":
            "computer control switched off (turn it on again in "
            "Settings if you still want it)",
        "computer_control_pending_cancelled":
            "computer-control approval(s) cancelled",
        "computer_control_undo_expired":
            "computer-control undo entr(ies) expired",
        "notify_channels_off": "notification channel(s) switched off",
        "scheduled_runs_off": "scheduled runs switched off",
        "telling_off": "telling switched off",
        "night_off": "night work switched off",
        "telling_events_acknowledged":
            "waiting telling(s) acknowledged",
        "proposal_approvals_dropped":
            "proposal approval(s) dropped "
            "(approve again to apply)",
        "gotify_channels_off": "Gotify channel(s) switched off",
        "durable_tasks_cancelled": "queued task(s) cancelled",
        "background_turns_cancelled":
            "queued background turn(s) cancelled",
        "night_items_cancelled": "queued night item(s) cancelled",
        "project_members_removed": "project member grant(s) removed",
        "artifact_mcp_bindings_removed":
            "artifact tool-binding consent record(s) removed",
        "media_jobs_cancelled": "waiting media job(s) cancelled",
        "workflow_runs_cancelled": "waiting workflow run(s) cancelled",
        "crawl_jobs_cancelled": "waiting crawl job(s) cancelled",
        "crew_runs_cancelled": "waiting crew run(s) cancelled",
        "eval_approvals_dropped":
            "eval approval(s) dropped (approve again to run)",
        "trained_models_deactivated":
            "trained model(s) no longer serving",
        "agent_runs_cancelled": "waiting agent run(s) cancelled",
        "research_jobs_cancelled":
            "waiting research job(s) cancelled",
        "automation_runs_cancelled":
            "waiting automation run(s) cancelled",
        "eval_suite_runs_cancelled":
            "waiting eval run(s) cancelled",
        "team_pipeline_runs_cancelled":
            "waiting team run(s) cancelled",
        "data_analysis_runs_cancelled":
            "waiting analysis run(s) cancelled",
        "workbench_runs_cancelled":
            "waiting workbench run(s) cancelled",
        "backup_runs_cancelled": "waiting backup run(s) cancelled",
        "security_runs_cancelled":
            "waiting security run(s) cancelled",
        "security_allowlist_removed":
            "security-check scope target(s) removed",
        "budget_reservations_settled":
            "budget hold(s) settled",
        "authority_undo_expired":
            "armed-work undo entr(ies) expired",
        "security_browser_approvals_dropped":
            "security-run browser approval(s) dropped "
            "(approve the run again to browse)",
        "analytics_opt_in_off": "analytics consent switched off",
        "custom_css_off": "custom CSS switched off",
        "geolocation_off": "location sharing switched off",
        "auto_web_search_off": "automatic web search switched off",
        "pixel_rag_off": "screenshot page reading switched off",
        "voice_auto_speak_off": "voice auto-speak switched off",
        "voice_auto_send_off": "voice auto-send switched off",
        "files_fast_search_off": "file indexing switched off",
        "email_fast_search_off": "mail indexing switched off",
        "security_catalog_off":
            "security tool enablement(s) switched off",
        "context_compression_off":
            "context compression switched off",
        "response_cache_off": "response cache switched off",
        "approval_gate_restored":
            "approval gate restored to asking",
        "engine_urls_cleared":
            "engine address(es) cleared",
        "memory_review_restored":
            "saved-memory review restored to asking first",
        "web_search_max_results_restored":
            "web-search results per search back to the default",
        "response_cache_ttl_restored":
            "saved-reply retention back to the default",
    }
    parts = [f"{count} {labels[key]}" for key, count in counts.items()
             if key in labels]
    extra = sum(count for key, count in counts.items() if key not in labels)
    if extra:
        parts.append(f"{extra} saved secret/link value(s) cleared")
    return ("For safety, restored permissions did not come back live: "
            + "; ".join(parts)
            + ". Review and turn back on only what you still want.")


def quarantine_report(counts: dict[str, int], *, reason: str) -> dict[str, Any]:
    return {"reason": reason, "counts": dict(counts),
            "summary": plain_quarantine_summary(counts)}
