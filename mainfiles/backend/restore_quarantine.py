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
- MCP/OpenAPI tool servers: disabled until re-approved.

Content (chats, notes, files, the workflows themselves) is kept.
Only authority is quarantined. Every table/column is checked for
existence first, so an old backup missing newer tables quarantines
what it has instead of failing the restore. Counts are returned
for the plain record the caller writes; no secret values are read.
"""
from __future__ import annotations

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
    ("agents_automatic_reset",
     "UPDATE custom_agents SET approval_policy='default' "
     "WHERE approval_policy='automatic'"),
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
)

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
                          "status", "enabled", "next_fire_at"}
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
