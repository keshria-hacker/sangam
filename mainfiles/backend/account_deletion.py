"""Delete one account and the data it owns (defect 13).

The sweep is metadata-driven so a new owner-scoped table is covered
the day it is added, instead of relying on a hand-kept list that
drifts: every table with a ``user_id``/``owner_id`` column loses the
rows owned by the deleting account, children that only exist through
an owned parent (messages, crawl pages, pipeline stages, ...) go
with that parent, and the user row itself goes last, all in one
transaction.

Legacy/shared rules (single-owner decision): rows with a NULL owner
are legacy data that predates ownership and stays readable by any
account, so they are NOT deleted -- they were never proven to belong
to this account, and deleting them could destroy another account's
history. The one exception is a NULL-owner chat inside a project
this account owns: it was only visible through that project, and
once the project is gone it would become legacy-visible to the next
account, leaking conversations this account controlled. Those chats
go with the project. A chat owned by a *different* account inside
the project survives (its project link is cleared by the FK).

Other accounts' rows are otherwise untouched. The only cross-account
rows removed are non-nullable children attached solely to a parent
this account owns (they cannot exist without that parent), and link
rows the FK cascade already removes (e.g. project memberships of a
deleted project).

What this does not reach, honestly: backups/exports the owner made,
server logs, and ownerless external-agent hook approvals (no owner
link exists to attribute them). Uploaded files, the avatar photo and
owned design-project folders are removed from disk after the database
commit; a file that cannot be removed is logged, not silently
claimed deleted.
"""
from __future__ import annotations

import asyncio
import shutil
from pathlib import Path

from loguru import logger
from sqlalchemy import delete as _delete
from sqlalchemy import select
from sqlalchemy import update as _update
from sqlalchemy.ext.asyncio import AsyncSession

_OWNER_COLS = ("user_id", "owner_id")

# Ownerless tables whose rows belong to an owned parent through a
# plain id column (no FK declared). parent table -> owner column.
_ID_LINKS = (
    # (table, column, parent_table)
    ("agent_approvals", "run_id", "agent_runs"),
    ("approach_reuses", "run_id", "agent_runs"),
    ("approach_reuses", "approach_id", "run_approaches"),
    ("embed_usage", "widget_id", "embed_widgets"),
    ("note_link_index", "notebook_id", "notebooks"),
    ("note_link_index", "source_note_id", "notebook_notes"),
)


def _owner_col(table):
    for name in _OWNER_COLS:
        if name in table.c:
            return table.c[name]
    return None


async def delete_account_data(db: AsyncSession, user) -> dict:  # noqa: PLR0912, PLR0915 — one transaction sweep, kept whole
    """Delete ``user`` and everything it owns. Commits once.

    Returns honest counts: rows deleted per table (only tables that
    lost rows), plus file-cleanup outcomes. Raises on failure with
    the transaction rolled back -- a half-deleted account is never
    reported as deleted.
    """
    from .database import Base, _register_models  # noqa: PLC0415 — registration imports

    _register_models()
    tables = {t.name: t for t in Base.metadata.sorted_tables}
    uid = user.id
    counts: dict[str, int] = {}

    def _note(name: str, rowcount) -> None:
        if rowcount:
            counts[name] = counts.get(name, 0) + int(rowcount)

    # Collect on-disk artefacts before their rows disappear.
    uploads = (await db.execute(
        select(tables["uploaded_files"].c.id,
               tables["uploaded_files"].c.stored_path)
        .where(tables["uploaded_files"].c.owner_id == uid))).all()
    design_ids = [r[0] for r in (await db.execute(
        select(tables["design_projects"].c.project_id)
        .where(tables["design_projects"].c.owner_id == uid))).all()]
    media_ids = [r[0] for r in (await db.execute(
        select(tables["chat_generated_media_ownership"].c.media_id)
        .where(tables["chat_generated_media_ownership"].c.owner_id
               == uid))).all()]

    chats = tables["chats"]
    projects = tables["projects"]
    owned_projects = select(projects.c.id).where(
        projects.c.user_id == uid)
    # Chats that die with this account: its own, plus NULL-owner
    # chats only visible through its projects (module docstring).
    dying_chats = select(chats.c.id).where(
        (chats.c.owner_id == uid)
        | (chats.c.owner_id.is_(None)
           & chats.c.project_id.in_(owned_projects)))

    try:
        # Detach surviving rows that point at owned parents through
        # a nullable, non-cascade FK (another account's task in this
        # account's project/goal, subtasks of a deleted parent):
        # clearing the pointer keeps their content, deleting the
        # parent then cannot fail on their FK. Owned rows are
        # detached too so a self-referential parent+child pair in
        # one DELETE statement cannot trip the FK mid-statement.
        for table in tables.values():
            for col in table.c:
                for fk in col.foreign_keys:
                    parent = fk.column.table
                    if fk.ondelete in ("CASCADE", "SET NULL"):
                        continue
                    if not col.nullable or parent.name == "users":
                        continue
                    p_owner = _owner_col(parent)
                    if p_owner is None and parent is not table:
                        continue
                    parent_ids = select(parent.c.id).where(
                        p_owner == uid) if p_owner is not None else None
                    if parent_ids is None:
                        continue
                    await db.execute(
                        _update(table)
                        .where(col.in_(parent_ids))
                        .values({col.name: None})
                        .execution_options(synchronize_session=False))

        # Ownerless id-linked children of owned parents, plus phone
        # approval tokens for those approvals (transitive).
        approvals = tables["agent_approvals"]
        owned_runs = select(tables["agent_runs"].c.id).where(
            tables["agent_runs"].c.user_id == uid)
        _note("phone_approval_tokens", (await db.execute(
            _delete(tables["phone_approval_tokens"]).where(
                tables["phone_approval_tokens"].c.approval_id.in_(
                    select(approvals.c.id).where(
                        approvals.c.run_id.in_(owned_runs))))
            .execution_options(synchronize_session=False))).rowcount)
        for name, column, parent_name in _ID_LINKS:
            parent = tables[parent_name]
            p_owner = _owner_col(parent)
            _note(name, (await db.execute(
                _delete(tables[name]).where(
                    tables[name].c[column].in_(
                        select(parent.c.id).where(p_owner == uid)))
                .execution_options(synchronize_session=False))).rowcount)

        # Main sweep, children before parents (reverse topological).
        for table in reversed(Base.metadata.sorted_tables):
            if table.name == "users":
                continue
            owner = _owner_col(table)
            if table.name == "chats":
                _note("chats", (await db.execute(
                    _delete(chats).where(chats.c.id.in_(dying_chats))
                    .execution_options(
                        synchronize_session=False))).rowcount)
                continue
            if owner is not None:
                _note(table.name, (await db.execute(
                    _delete(table).where(owner == uid)
                    .execution_options(
                        synchronize_session=False))).rowcount)
            # Non-cascade children of an owned parent cannot survive
            # it (cross-account rows attached only to this parent,
            # and ownerless children like crawl pages). Cascade FKs
            # are left to the database.
            for col in table.c:
                for fk in col.foreign_keys:
                    parent = fk.column.table
                    if fk.ondelete in ("CASCADE", "SET NULL"):
                        continue
                    if parent.name == "users" or col.nullable:
                        continue
                    p_owner = _owner_col(parent)
                    if p_owner is None:
                        continue
                    _note(table.name, (await db.execute(
                        _delete(table).where(col.in_(
                            select(parent.c.id).where(p_owner == uid)))
                        .execution_options(
                            synchronize_session=False))).rowcount)

        # Generated-media blobs claimed by this account: delete the
        # blob only when no surviving message still references it
        # (a surviving reference keeps the bytes for its owner; the
        # ownership row already went with the account above).
        if media_ids:
            refs = tables["chat_media_references"]
            _note("chat_generated_media", (await db.execute(
                _delete(tables["chat_generated_media"]).where(
                    tables["chat_generated_media"].c.id.in_(media_ids),
                    ~tables["chat_generated_media"].c.id.in_(
                        select(refs.c.media_id)))
                .execution_options(synchronize_session=False))).rowcount)

        _note("users", (await db.execute(
            _delete(tables["users"]).where(
                tables["users"].c.id == uid)
            .execution_options(synchronize_session=False))).rowcount)
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    files_removed, files_failed = await _remove_files(
        uploads, design_ids, uid)
    return {
        "rows_deleted": counts,
        "total_rows_deleted": sum(counts.values()),
        "files_removed": files_removed,
        "files_failed": files_failed,
    }


async def _remove_files(uploads, design_ids, uid) -> tuple[int, int]:  # noqa: PLR0915 — one cleanup pass
    """Best-effort disk cleanup after the DB commit.

    Upload bytes only under the upload store (a stored_path pointing
    outside it is never followed), search chunks for each upload,
    the avatar photo, and owned design folders. Failures are counted
    and logged; the account is already gone either way.
    """
    from .config import settings  # noqa: PLC0415 — call-time settings

    removed = failed = 0
    upload_root = Path(settings.UPLOAD_DIR).resolve()

    def _delete_saved_memories() -> bool:
        # Saved memories live in the vector store keyed by user_id
        # metadata, not in a database table (memory/store.py).
        try:
            from .memory.store import _bump_mutation_version, _get_collection  # noqa: PLC0415 — lazy: vector store

            _get_collection().delete(where={"user_id": uid})
            _bump_mutation_version()
        except Exception:
            logger.warning(
                "Account deletion: saved-memory cleanup failed")
            return False
        return True

    if await asyncio.to_thread(_delete_saved_memories):
        removed += 1
    else:
        failed += 1

    def _unlink_upload(stored_path: str) -> bool:
        if not stored_path:
            return True  # URL-ingested row: no original bytes
        path = Path(stored_path)
        if not path.is_absolute():
            path = upload_root / path
        path = path.resolve()
        if upload_root not in path.parents and path != upload_root:
            logger.warning(
                "Account deletion: upload path outside the upload "
                "store was not followed")
            return False
        path.unlink(missing_ok=True)
        return True

    for file_id, stored_path in uploads:
        try:
            from .rag import delete_document_chunks  # noqa: PLC0415 — lazy: vector store

            await asyncio.to_thread(delete_document_chunks, file_id)
            ok = await asyncio.to_thread(_unlink_upload, stored_path)
        except OSError:
            ok = False
        removed, failed = removed + bool(ok), failed + (not ok)

    def _remove_avatar_and_designs() -> tuple[int, int]:
        ok = bad = 0
        avatar_dir = upload_root / "avatars"
        for ext in ("png", "jpg", "gif", "webp"):
            candidate = avatar_dir / f"{uid}.{ext}"
            if not candidate.exists():
                continue
            try:
                candidate.unlink()
                ok += 1
            except OSError:
                bad += 1
        # Design folders live at <workspace root>/designs/<id>
        # (code_agent_routes serve/claim precedent).
        from .tools.builtin import _get_workspace_root  # noqa: PLC0415 — lazy, avoids cycle

        designs_root = (_get_workspace_root() / "designs").resolve()
        for project_id in design_ids:
            if not str(project_id).replace("-", "").replace(
                    "_", "").isalnum():
                bad += 1
                continue
            target = (designs_root / str(project_id)).resolve()
            if designs_root not in target.parents:
                bad += 1
                continue
            try:
                shutil.rmtree(target, ignore_errors=False)
                ok += 1
            except FileNotFoundError:
                ok += 1
            except OSError:
                bad += 1
        return ok, bad

    ok, bad = await asyncio.to_thread(_remove_avatar_and_designs)
    return removed + ok, failed + bad
