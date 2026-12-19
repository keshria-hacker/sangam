"""Inferable auto-adoption for legacy ownership (Phase 3, dry-run first).

Legacy migration Phase 3 (SG-0094 / SG-0147;
``docs/planning/LEGACY_OWNERSHIP_MIGRATION_PLAN.md`` Phase 3).
Operator tool, not a server route: there is no admin role in Sangam,
and adoption writes ownership for *other* accounts (the inferred
owner), so it must never be an authenticated-user endpoint. The
operator runs it against a **copy** of the production database —
never the live file — after a backup, exactly as the plan §4
requires. There is no production database in this clone.

Audit-first definitions — what counts as *inferable* for adoption
is deliberately stricter than the inventory's per-category counts
in ``legacy_inventory.py`` in two places, and the dry-run report
says so. The inventory counts a row once per category; adoption
must never guess between two owners:

* ``uploaded_files`` — adoptable iff ``owner_id`` is NULL, the row
  is linked via ``project_files`` to at least one project whose
  ``user_id`` is non-NULL, and **all** such linked projects resolve
  to exactly one distinct user. A row linked to projects of two
  different owners is ambiguous and is listed under ``excluded``
  (reason ``ambiguous_multiple_project_owners``), never adopted —
  the inventory counts it as inferable, adoption does not.
* ``chats`` — adoptable iff ``owner_id`` is NULL, ``project_id``
  is set, and that project's ``user_id`` is non-NULL. One project
  per chat, so there is no ambiguity to guard.
* ``chat_generated_media`` — adoptable iff the blob has at least
  one referencing chat (via ``chat_media_references`` ->
  ``Message`` -> ``Chat``), **no** referencing chat has a direct
  owner, and every referencing chat's effective owner (direct
  ``Chat.owner_id``, else its project's ``Project.user_id``)
  resolves to exactly one distinct user. Excluded shapes, each
  with its reason: unreferenced (``unreferenced`` — prunable only,
  never claimable), any referencing chat ownerless
  (``ownerless_referencing_chat`` — claim the chat first, Phase 2),
  effective owners disagreeing (``ambiguous_multiple_owners`` —
  the inventory counts multi-direct-owner blobs as inferable,
  adoption does not), any direct owner present
  (``already_effectively_owned`` — the inventory calls these
  *known*, not inferable; recording an ownership row for them
  would also change serve behaviour for a later fork, so the
  Phase 2 claim endpoint remains the path for those), and an
  existing ``chat_generated_media_ownership`` row
  (``already_claimed``).

Not adoptable rows (no owner column to write, or no chain the
inventory computes) — they are never in ``adoptable`` and never
touched, but the dry-run reports what adoption *implies* for them:

* ``messages`` — no owner column; a message's effective owner is
  its chat's. Adopting a chat adopts its messages' effective
  ownership with it. Reported as ``inherits.messages_in_adopted_chats``.
* ``Message.file_ids`` chat attachments — references, not rows;
  adopting the referenced ``UploadedFile`` adopts the attachment.
  Reported as ``inherits.attachments_referencing_adopted_files``.
* ``project_files`` / ``project_documents`` /
  ``project_saved_replies`` link rows — no owner column; they
  inherit their project's owner already.
* ``uploads/media/`` sidecars — the inventory computes no chain
  for them (``inferable`` is always 0); a sidecar's owner can
  only be claimed explicitly (Phase 2).
* ``design_projects`` — the inventory computes no chain
  (``inferable`` is always 0); no adoption.
* ``provider_keys`` — global keys, out of migration scope.

Dry-run report shape (``dry_run`` command, read-only — the
database is opened ``mode=ro`` and nothing is written; the
inventory batch's SHA-256 non-mutation proof applies here too):

* ``adoptable`` — one entry per adoptable row: ``row_id``,
  ``category``, ``inferred_owner``, ``inference_chain`` (the
  structured FK chain) and ``inference`` (the same chain as one
  human-readable string), so an operator can review exactly
  which rows would be adopted and by whom.
* ``excluded`` — every legacy row that was considered and not
  adopted: ``row_id``, ``category``, ``reason``, ``detail``.
* ``inherits`` / ``summary`` — counts per category and the two
  inheritance counts above.

Adoption (``adopt`` command) is a separate, explicit,
operator-invoked action — it never runs as part of a dry-run:

1. It requires ``--report`` (a dry-run JSON file) **and**
   ``--confirm``. It recomputes the dry-run from the live database
   and refuses (changing nothing) unless the recomputed adoptable
   set — (category, row_id, inferred_owner) — matches the report
   exactly, so a stale or hand-edited report cannot adopt rows
   the operator never reviewed.
2. It runs as a **single transaction**: the audit rows are written
   **first**, then the owner writes, then one commit. The audit
   record for each row goes to the codebase's only audit table,
   ``security_audit`` (action ``legacy.adoption``,
   ``run_id`` carrying the row id, ``user_id`` the inferred
   owner), and its summary records the pre-adoption owner (NULL)
   and the full inference chain — that is the rollback record.
   Any failure rolls the whole transaction back, so no row is
   adopted without its audit row and no partial adoption exists.
3. Owner writes: ``UPDATE uploaded_files/chats SET owner_id`` for
   those categories; for ``chat_generated_media`` an
   ``INSERT`` into ``chat_generated_media_ownership`` (the blob
   has no owner column and its bytes are never altered — the
   Phase 2 claim's record, reused here).

Rollback (``rollback`` command) takes the adoption result JSON
the ``adopt`` command wrote (``--adoption``) plus ``--confirm``,
and is also one transaction, audit-first (action
``legacy.adoption.rollback``): for each adopted row it restores
``owner_id`` to NULL — for generated media it deletes the
ownership row — **only where the current owner is still the
adopted owner**. A row whose owner changed after adoption (e.g.
a later explicit claim) is reported under ``skipped`` and left
alone, never blindly NULLed. Rollback is therefore exactly
``UPDATE ... SET owner_id = NULL`` for exactly the adopted rows,
as the plan requires.

Safety: the tool refuses a database path that resolves to the
live ``history/sangam.db`` (run against a copy, per plan §4).
No enforcement change, no quarantine, no deletion, no guessed
owners. The Phase 1 follow-up (owner delete leaving a dangling
notebook ``NotebookSource``) is untouched.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path

ADOPT_ACTION = "legacy.adoption"
ROLLBACK_ACTION = "legacy.adoption.rollback"

CATEGORIES = ("uploaded_files", "chats", "chat_generated_media")


class AdoptionError(Exception):
    """Refusal to adopt/roll back: nothing was written."""


def _now_sql() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S.%f")


def _audit_id() -> str:
    return f"sa-{uuid.uuid4().hex[:12]}"


def file_sha256(path: str | Path) -> str:
    # FIX35-D: streamed — read_bytes() held the whole file (a
    # database copy) in memory to hash it. Digest identical.
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _refuse_live_db(db_path: Path) -> None:
    parts = db_path.resolve().parts
    if len(parts) >= 2 and parts[-2] == "history" and parts[-1] == "sangam.db":
        raise AdoptionError(
            "refusing to run against the live database history/sangam.db; "
            "run against a copy, per LEGACY_OWNERSHIP_MIGRATION_PLAN.md §4"
        )


def _has_table(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()
    return row is not None


def _connect_ro(db_path: Path) -> sqlite3.Connection:
    if not db_path.is_file():
        raise FileNotFoundError(f"database not found: {db_path}")
    return sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)


def _project_owners(conn: sqlite3.Connection, project_ids) -> dict:
    """Map each project id to its owning user (None when ownerless/missing)."""
    owners: dict = {}
    for project_id in project_ids:
        row = conn.execute(
            "SELECT user_id FROM projects WHERE id = ?", (project_id,)
        ).fetchone()
        owners[project_id] = row[0] if row else None
    return owners


def _inferable_uploaded_files(conn: sqlite3.Connection) -> tuple[list, list]:
    adoptable, excluded = [], []
    if not _has_table(conn, "uploaded_files"):
        return adoptable, excluded
    has_links = _has_table(conn, "project_files") and _has_table(conn, "projects")
    for (row_id,) in conn.execute(
        "SELECT id FROM uploaded_files WHERE owner_id IS NULL ORDER BY id"
    ).fetchall():
        if not has_links:
            excluded.append({
                "row_id": row_id, "category": "uploaded_files",
                "reason": "unknown_no_project_link",
                "detail": "no project_files/projects tables to infer an owner from",
            })
            continue
        links = conn.execute(
            "SELECT DISTINCT project_id FROM project_files WHERE file_id = ?",
            (row_id,),
        ).fetchall()
        owners = _project_owners(conn, [r[0] for r in links])
        distinct = sorted({o for o in owners.values() if o is not None})
        if not distinct:
            excluded.append({
                "row_id": row_id, "category": "uploaded_files",
                "reason": "unknown_no_project_link",
                "detail": "no project_files link to a project with an owner",
            })
        elif len(distinct) > 1:
            excluded.append({
                "row_id": row_id, "category": "uploaded_files",
                "reason": "ambiguous_multiple_project_owners",
                "detail": (
                    "linked projects resolve to more than one owner: "
                    + ", ".join(
                        f"{pid} -> {owners[pid]}" for pid in sorted(owners)
                    )
                ),
            })
        else:
            owner = distinct[0]
            chain = [
                {
                    "via": "project_files",
                    "project_id": pid,
                    "project_owner": owners[pid],
                }
                for pid in sorted(owners)
            ]
            adoptable.append({
                "row_id": row_id,
                "category": "uploaded_files",
                "inferred_owner": owner,
                "inference_chain": chain,
                "inference": (
                    f"uploaded_files {row_id} --project_files--> "
                    + ", ".join(
                        f"projects {pid} (user_id {owners[pid]})"
                        for pid in sorted(owners)
                    )
                ),
            })
    return adoptable, excluded


def _inferable_chats(conn: sqlite3.Connection) -> tuple[list, list]:
    adoptable, excluded = [], []
    if not _has_table(conn, "chats"):
        return adoptable, excluded
    has_projects = _has_table(conn, "projects")
    for row_id, project_id in conn.execute(
        "SELECT id, project_id FROM chats WHERE owner_id IS NULL ORDER BY id"
    ).fetchall():
        if project_id is None or not has_projects:
            excluded.append({
                "row_id": row_id, "category": "chats",
                "reason": "unknown_no_project",
                "detail": "chat has no project to infer an owner from",
            })
            continue
        owner = _project_owners(conn, [project_id]).get(project_id)
        if owner is None:
            excluded.append({
                "row_id": row_id, "category": "chats",
                "reason": "unknown_no_project",
                "detail": f"project {project_id} has no owner (or no row)",
            })
            continue
        adoptable.append({
            "row_id": row_id,
            "category": "chats",
            "inferred_owner": owner,
            "inference_chain": [{
                "via": "project",
                "project_id": project_id,
                "project_owner": owner,
            }],
            "inference": (
                f"chats {row_id} --project_id--> "
                f"projects {project_id} (user_id {owner})"
            ),
        })
    return adoptable, excluded


def _inferable_generated_media(conn: sqlite3.Connection) -> tuple[list, list]:
    adoptable, excluded = [], []
    if not _has_table(conn, "chat_generated_media"):
        return adoptable, excluded
    has_refs = (
        _has_table(conn, "chat_media_references")
        and _has_table(conn, "messages")
        and _has_table(conn, "chats")
    )
    has_ownership = _has_table(conn, "chat_generated_media_ownership")
    for (media_id,) in conn.execute(
        "SELECT id FROM chat_generated_media ORDER BY id"
    ).fetchall():
        if has_ownership:
            claimed = conn.execute(
                "SELECT owner_id FROM chat_generated_media_ownership WHERE media_id = ?",
                (media_id,),
            ).fetchone()
            if claimed is not None:
                excluded.append({
                    "row_id": media_id, "category": "chat_generated_media",
                    "reason": "already_claimed",
                    "detail": f"ownership row already records owner {claimed[0]}",
                })
                continue
        if not has_refs:
            excluded.append({
                "row_id": media_id, "category": "chat_generated_media",
                "reason": "unreferenced",
                "detail": "no chat_media_references/messages/chats tables to infer from",
            })
            continue
        chat_rows = conn.execute(
            """SELECT DISTINCT c.id, c.owner_id, c.project_id
               FROM chat_media_references r
               JOIN messages m ON m.id = r.message_id
               JOIN chats c ON c.id = m.chat_id
               WHERE r.media_id = ? ORDER BY c.id""",
            (media_id,),
        ).fetchall()
        if not chat_rows:
            excluded.append({
                "row_id": media_id, "category": "chat_generated_media",
                "reason": "unreferenced",
                "detail": "no referencing chat; prunable only via prune_generated_media, never adoptable",
            })
            continue
        owners = _project_owners(
            conn, [r[2] for r in chat_rows if r[2] is not None]
        )
        effective: dict[str, str | None] = {}
        chain = []
        for chat_id, direct_owner, project_id in chat_rows:
            if direct_owner is not None:
                effective[chat_id] = direct_owner
                source = "chat.owner_id"
            elif project_id is not None:
                effective[chat_id] = owners.get(project_id)
                source = "project.user_id"
            else:
                effective[chat_id] = None
                source = "none"
            chain.append({
                "via": "chat_media_references",
                "chat_id": chat_id,
                "effective_owner": effective[chat_id],
                "owner_source": source,
                "project_id": project_id,
            })
        if any(owner is None for owner in effective.values()):
            ownerless = sorted(c for c, o in effective.items() if o is None)
            excluded.append({
                "row_id": media_id, "category": "chat_generated_media",
                "reason": "ownerless_referencing_chat",
                "detail": (
                    "referencing chat(s) with no effective owner: "
                    + ", ".join(ownerless)
                    + "; claim the chat first (Phase 2)"
                ),
            })
            continue
        distinct = sorted(set(effective.values()))
        if len(distinct) > 1:
            excluded.append({
                "row_id": media_id, "category": "chat_generated_media",
                "reason": "ambiguous_multiple_owners",
                "detail": (
                    "referencing chats resolve to more than one owner: "
                    + ", ".join(f"{c} -> {o}" for c, o in sorted(effective.items()))
                ),
            })
            continue
        if any(row[1] is not None for row in chat_rows):
            excluded.append({
                "row_id": media_id, "category": "chat_generated_media",
                "reason": "already_effectively_owned",
                "detail": (
                    "at least one referencing chat already has a direct owner "
                    f"({distinct[0]}); inventory class: known, not inferable; "
                    "use the Phase 2 claim endpoint to record ownership"
                ),
            })
            continue
        owner = distinct[0]
        adoptable.append({
            "row_id": media_id,
            "category": "chat_generated_media",
            "inferred_owner": owner,
            "inference_chain": chain,
            "inference": (
                f"chat_generated_media {media_id} --chat_media_references--> "
                + ", ".join(
                    f"chats {c} (effective owner {o} via {s})"
                    for c, o, s in (
                        (step["chat_id"], step["effective_owner"],
                         step["owner_source"]) for step in chain
                    )
                )
            ),
        })
    return adoptable, excluded


def compute_dry_run(db_path: str | Path) -> dict:
    """Compute the dry-run report. Read-only; changes nothing."""
    db_path = Path(db_path)
    _refuse_live_db(db_path)
    conn = _connect_ro(db_path)
    try:
        adoptable: list[dict] = []
        excluded: list[dict] = []
        for fn in (_inferable_uploaded_files, _inferable_chats,
                   _inferable_generated_media):
            rows, skipped = fn(conn)
            adoptable.extend(rows)
            excluded.extend(skipped)
        adoptable.sort(key=lambda r: (r["category"], r["row_id"]))
        excluded.sort(key=lambda r: (r["category"], r["row_id"]))
        adopted_chat_ids = {
            r["row_id"] for r in adoptable if r["category"] == "chats"
        }
        adopted_file_ids = {
            r["row_id"] for r in adoptable if r["category"] == "uploaded_files"
        }
        messages_inheriting = 0
        if adopted_chat_ids and _has_table(conn, "messages"):
            placeholders = ",".join("?" * len(adopted_chat_ids))
            messages_inheriting = conn.execute(
                f"SELECT COUNT(*) FROM messages WHERE chat_id IN ({placeholders})",
                tuple(sorted(adopted_chat_ids)),
            ).fetchone()[0]
        attachments_referencing = 0
        if adopted_file_ids and _has_table(conn, "messages"):
            for (file_ids,) in conn.execute(
                "SELECT file_ids FROM messages "
                "WHERE file_ids IS NOT NULL AND file_ids != ''"
            ).fetchall():
                referenced = {p.strip() for p in file_ids.split(",") if p.strip()}
                attachments_referencing += len(referenced & adopted_file_ids)
        summary = {
            category: {
                "adoptable": sum(1 for r in adoptable if r["category"] == category),
                "excluded": sum(1 for r in excluded if r["category"] == category),
            }
            for category in CATEGORIES
        }
        summary["total_adoptable"] = len(adoptable)
        summary["total_excluded"] = len(excluded)
        return {
            "db_path": str(db_path),
            "dry_run": True,
            "generated_at": datetime.now(UTC).isoformat(),
            "adoptable": adoptable,
            "excluded": excluded,
            "inherits": {
                "messages_in_adopted_chats": messages_inheriting,
                "attachments_referencing_adopted_files": attachments_referencing,
            },
            "summary": summary,
        }
    finally:
        conn.close()


def _adoptable_key(report: dict) -> list[tuple]:
    return sorted(
        (r["category"], r["row_id"], r["inferred_owner"])
        for r in report.get("adoptable", [])
    )


def _ensure_audit_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS security_audit (
            id VARCHAR(32) PRIMARY KEY,
            run_id VARCHAR(32),
            user_id VARCHAR(64),
            action VARCHAR(128),
            summary TEXT,
            poc_reference TEXT,
            created_at DATETIME)"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS chat_generated_media_ownership (
            media_id VARCHAR(12) PRIMARY KEY,
            owner_id VARCHAR(64),
            claimed_at DATETIME)"""
    )


def _insert_audit(conn: sqlite3.Connection, *, run_id: str, user_id: str,
                  action: str, summary: str) -> None:
    conn.execute(
        "INSERT INTO security_audit "
        "(id, run_id, user_id, action, summary, poc_reference, created_at) "
        "VALUES (?, ?, ?, ?, ?, '', ?)",
        (_audit_id(), run_id, user_id, action, summary[:2000], _now_sql()),
    )


def adopt_database(db_path: str | Path, report: dict,
                   *, confirm: bool = False) -> dict:
    """Adopt exactly the rows in a reviewed dry-run report.

    Refuses (changing nothing) without ``confirm``, without a
    dry-run report, or when the recomputed adoptable set differs
    from the report. Otherwise one transaction: audit rows first,
    then the owner writes, then a single commit.
    """
    db_path = Path(db_path)
    _refuse_live_db(db_path)
    if not confirm:
        raise AdoptionError("refusing to adopt without --confirm (explicit operator action)")
    if not isinstance(report, dict) or not report.get("dry_run"):
        raise AdoptionError("adoption requires a dry-run report (dry_run: true)")
    fresh = compute_dry_run(db_path)
    if _adoptable_key(fresh) != _adoptable_key(report):
        raise AdoptionError(
            "dry-run report no longer matches the database; "
            "re-run dry-run and review the new report before adopting"
        )
    rows = fresh["adoptable"]
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("BEGIN IMMEDIATE")
        try:
            _ensure_audit_tables(conn)
            # Audit first: every row's pre-adoption owner (NULL) and
            # inference chain are recorded before any owner is set.
            for row in rows:
                _insert_audit(
                    conn,
                    run_id=row["row_id"],
                    user_id=row["inferred_owner"],
                    action=ADOPT_ACTION,
                    summary=(
                        f"Legacy adoption: {row['category']} {row['row_id']} "
                        f"owner NULL -> {row['inferred_owner']}; "
                        f"inference: {row['inference']}. "
                        "Rollback: UPDATE ... SET owner_id = NULL for this row."
                    ),
                )
            for row in rows:
                if row["category"] in ("uploaded_files", "chats"):
                    table = row["category"]
                    cur = conn.execute(
                        f"UPDATE {table} SET owner_id = ? "
                        "WHERE id = ? AND owner_id IS NULL",
                        (row["inferred_owner"], row["row_id"]),
                    )
                    if cur.rowcount != 1:
                        raise AdoptionError(
                            f"adopted row changed during adoption: "
                            f"{row['category']} {row['row_id']}"
                        )
                else:
                    conn.execute(
                        "INSERT INTO chat_generated_media_ownership "
                        "(media_id, owner_id, claimed_at) VALUES (?, ?, ?)",
                        (row["row_id"], row["inferred_owner"], _now_sql()),
                    )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    finally:
        conn.close()
    return {
        "db_path": str(db_path),
        "dry_run": False,
        "adopted": rows,
        "adopted_at": datetime.now(UTC).isoformat(),
        "audit_action": ADOPT_ACTION,
    }


def rollback_database(db_path: str | Path, adoption: dict,
                      *, confirm: bool = False) -> dict:
    """Roll back exactly the rows one adoption adopted.

    One transaction, audit-first (action ``legacy.adoption.rollback``).
    A row is restored only while its current owner is still the
    adopted owner; a row whose owner changed since adoption is
    reported under ``skipped`` and left alone.
    """
    db_path = Path(db_path)
    _refuse_live_db(db_path)
    if not confirm:
        raise AdoptionError("refusing to roll back without --confirm (explicit operator action)")
    if not isinstance(adoption, dict) or not adoption.get("adopted"):
        raise AdoptionError("rollback requires an adoption result (adopted rows)")
    rows = adoption["adopted"]
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("BEGIN IMMEDIATE")
        try:
            _ensure_audit_tables(conn)
            rolled_back: list[dict] = []
            skipped: list[dict] = []
            for row in rows:
                if row["category"] in ("uploaded_files", "chats"):
                    current = conn.execute(
                        f"SELECT owner_id FROM {row['category']} WHERE id = ?",
                        (row["row_id"],),
                    ).fetchone()
                    if current is None or current[0] != row["inferred_owner"]:
                        skipped.append({
                            **row,
                            "reason": "owner changed since adoption; left alone",
                        })
                        continue
                else:
                    current = conn.execute(
                        "SELECT owner_id FROM chat_generated_media_ownership "
                        "WHERE media_id = ?",
                        (row["row_id"],),
                    ).fetchone()
                    if current is None or current[0] != row["inferred_owner"]:
                        skipped.append({
                            **row,
                            "reason": "ownership row changed since adoption; left alone",
                        })
                        continue
                # Audit first, then the restoring write, per row.
                _insert_audit(
                    conn,
                    run_id=row["row_id"],
                    user_id=row["inferred_owner"],
                    action=ROLLBACK_ACTION,
                    summary=(
                        f"Legacy adoption rollback: {row['category']} "
                        f"{row['row_id']} owner {row['inferred_owner']} -> NULL; "
                        f"adoption inference was: {row['inference']}."
                    ),
                )
                if row["category"] in ("uploaded_files", "chats"):
                    conn.execute(
                        f"UPDATE {row['category']} SET owner_id = NULL "
                        "WHERE id = ? AND owner_id = ?",
                        (row["row_id"], row["inferred_owner"]),
                    )
                else:
                    conn.execute(
                        "DELETE FROM chat_generated_media_ownership "
                        "WHERE media_id = ? AND owner_id = ?",
                        (row["row_id"], row["inferred_owner"]),
                    )
                rolled_back.append(row)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    finally:
        conn.close()
    return {
        "db_path": str(db_path),
        "dry_run": False,
        "rolled_back": rolled_back,
        "skipped": skipped,
        "rolled_back_at": datetime.now(UTC).isoformat(),
        "audit_action": ROLLBACK_ACTION,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Legacy ownership Phase 3: dry-run first, then explicit adoption."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    dry = sub.add_parser("dry-run", help="read-only report of inferable rows")
    dry.add_argument("db", help="path to the SQLite database file (opened read-only)")
    dry.add_argument("--output", default=None, help="write JSON report to this file")

    adopt = sub.add_parser("adopt", help="adopt exactly the rows in a reviewed dry-run report")
    adopt.add_argument("db", help="path to the SQLite database file")
    adopt.add_argument("--report", required=True, help="dry-run JSON report to adopt")
    adopt.add_argument("--confirm", action="store_true",
                       help="explicit operator confirmation; without it adoption is refused")
    adopt.add_argument("--output", default=None, help="write adoption result JSON to this file")

    rollback = sub.add_parser("rollback", help="restore exactly the rows one adoption adopted")
    rollback.add_argument("db", help="path to the SQLite database file")
    rollback.add_argument("--adoption", required=True,
                          help="adoption result JSON to roll back")
    rollback.add_argument("--confirm", action="store_true",
                          help="explicit operator confirmation; without it rollback is refused")
    rollback.add_argument("--output", default=None, help="write rollback result JSON to this file")

    args = parser.parse_args(argv)
    try:
        if args.command == "dry-run":
            report = compute_dry_run(args.db)
            text = json.dumps(report, indent=2, sort_keys=True)
            if args.output:
                Path(args.output).write_text(text + "\n", encoding="utf-8")
            print(text)
        elif args.command == "adopt":
            report = json.loads(Path(args.report).read_text(encoding="utf-8"))
            result = adopt_database(args.db, report, confirm=args.confirm)
            text = json.dumps(result, indent=2, sort_keys=True)
            if args.output:
                Path(args.output).write_text(text + "\n", encoding="utf-8")
            print(text)
        else:
            adoption = json.loads(Path(args.adoption).read_text(encoding="utf-8"))
            result = rollback_database(args.db, adoption, confirm=args.confirm)
            text = json.dumps(result, indent=2, sort_keys=True)
            if args.output:
                Path(args.output).write_text(text + "\n", encoding="utf-8")
            print(text)
    except (AdoptionError, FileNotFoundError, ValueError, OSError) as exc:
        print(f"legacy_adoption: refused: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
