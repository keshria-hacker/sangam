"""api_routes/artifact_kv_routes.py — artifact KV storage API (P7-11).

Owner-scoped key-value storage per artifact, so an HTML mini-app
(tracker, journal, leaderboard) keeps state between opens:

  GET    /artifacts/{id}/kv            list entries (prefix/limit)
  GET    /artifacts/{id}/kv/entry?key= one entry (404 when absent)
  PUT    /artifacts/{id}/kv/entry?key= set {value}
  DELETE /artifacts/{id}/kv/entry?key= delete one (idempotent)
  POST   /artifacts/{id}/kv/batch      atomic get/set/delete batch
  DELETE /artifacts/{id}/kv            clear all of this artifact's keys

Security: every route first proves the artifact belongs to the
caller (another account's artifact is a plain 404). The sandboxed
preview never calls these directly — it has an opaque origin and no
credentials; the parent page mediates via postMessage and binds the
artifact id itself (frontend/js/shared/artifact_kv_bridge.js), so
artifact code cannot name another artifact or account. Keys/values
are validated and capped in backend/artifact_kv.py.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import delete as sa_delete
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..artifact_kv import (
    LIMITS,
    MAX_KEYS_PER_ARTIFACT,
    MAX_TOTAL_BYTES,
    KVValidationError,
    artifact_kv_write_lock,
    decode_value,
    encode_value,
    validate_key,
)
from ..auth import get_current_user
from ..database import get_db
from ..models import Artifact, ArtifactKVEntry
from .common import router

MAX_BATCH_OPS = 50


class KVSetIn(BaseModel):
    value: Any = None


class KVBatchOp(BaseModel):
    op: str = Field(pattern=r"^(get|set|delete)$")
    key: str = Field(max_length=128)
    value: Any = None


class KVBatchIn(BaseModel):
    operations: list[KVBatchOp] = Field(min_length=1, max_length=MAX_BATCH_OPS)


async def _owned_artifact(artifact_id: str, user_id: str,
                          db: AsyncSession) -> Artifact:
    artifact = await db.get(Artifact, artifact_id)
    if artifact is None or artifact.user_id != user_id:
        raise HTTPException(status_code=404, detail="That document could not be found. "
            "It may have been deleted.")
    return artifact


def _entry_out(entry: ArtifactKVEntry) -> dict:
    return {
        "key": entry.key,
        "value": decode_value(entry.value_json),
        "bytes": entry.value_bytes,
        "updated_at": entry.updated_at.isoformat() if entry.updated_at else None,
    }


async def _totals(artifact_id: str, db: AsyncSession) -> tuple[int, int]:
    row = (await db.execute(
        select(func.count(), func.coalesce(func.sum(ArtifactKVEntry.value_bytes), 0))
        .where(ArtifactKVEntry.artifact_id == artifact_id))).one()
    return int(row[0]), int(row[1])


async def _apply_set(artifact: Artifact, user_id: str, key: str, value: Any,
                     db: AsyncSession) -> ArtifactKVEntry:
    """Validate + upsert one entry, enforcing per-artifact caps.

    Raises HTTPException(422) on any cap/schema violation; the caller
    decides whether to commit (batch = all-or-nothing).
    """
    try:
        validate_key(key)
        text, size = encode_value(value)
    except KVValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    existing = (await db.execute(select(ArtifactKVEntry).where(
        ArtifactKVEntry.artifact_id == artifact.id,
        ArtifactKVEntry.key == key))).scalar_one_or_none()
    count, total = await _totals(artifact.id, db)
    if existing is None and count >= MAX_KEYS_PER_ARTIFACT:
        raise HTTPException(
            status_code=422,
            detail=f"This artifact already holds {MAX_KEYS_PER_ARTIFACT} keys, "
                   "the per-artifact limit. Delete a key first.")
    new_total = total - (existing.value_bytes if existing else 0) + size
    if new_total > MAX_TOTAL_BYTES:
        raise HTTPException(
            status_code=422,
            detail=f"Artifact storage would exceed {MAX_TOTAL_BYTES} bytes "
                   f"(currently {total}). Delete or shrink a value first.")
    if existing is None:
        existing = ArtifactKVEntry(
            artifact_id=artifact.id, user_id=user_id, key=key,
            value_json=text, value_bytes=size)
        db.add(existing)
    else:
        existing.value_json = text
        existing.value_bytes = size
        existing.updated_at = datetime.now(UTC)
    await db.flush()
    return existing


@router.get("/artifacts/{artifact_id}/kv")
async def list_artifact_kv(
    artifact_id: str,
    prefix: str = Query(default="", max_length=128),
    limit: int = Query(default=256, ge=1, le=256),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    artifact = await _owned_artifact(artifact_id, current_user.id, db)
    # SB-07: reserved consent keys (mcp:*) are never listed through
    # the generic KV surface — they are not artifact state.
    stmt = select(ArtifactKVEntry).where(
        ArtifactKVEntry.artifact_id == artifact.id,
        ~ArtifactKVEntry.key.like("mcp:%"))
    if prefix:
        # Escape LIKE wildcards in the caller's prefix.
        escaped = prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(ArtifactKVEntry.key.like(f"{escaped}%", escape="\\"))
    rows = (await db.execute(
        stmt.order_by(ArtifactKVEntry.key).limit(limit))).scalars().all()
    count, total = await _totals(artifact.id, db)
    return {
        "entries": [_entry_out(r) for r in rows],
        "count": count,
        "total_bytes": total,
        "limits": LIMITS,
    }


@router.get("/artifacts/{artifact_id}/kv/entry")
async def get_artifact_kv_entry(
    artifact_id: str,
    key: str = Query(max_length=128),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    artifact = await _owned_artifact(artifact_id, current_user.id, db)
    try:
        validate_key(key)
    except KVValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    entry = (await db.execute(select(ArtifactKVEntry).where(
        ArtifactKVEntry.artifact_id == artifact.id,
        ArtifactKVEntry.key == key))).scalar_one_or_none()
    if entry is None:
        raise HTTPException(status_code=404, detail="Key not found")
    return _entry_out(entry)


@router.put("/artifacts/{artifact_id}/kv/entry")
async def set_artifact_kv_entry(
    artifact_id: str,
    payload: KVSetIn,
    key: str = Query(max_length=128),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    artifact = await _owned_artifact(artifact_id, current_user.id, db)
    # P34-STRESS: serialise check-then-write per artifact.
    async with artifact_kv_write_lock(artifact.id):
        entry = await _apply_set(
            artifact, current_user.id, key, payload.value, db)
        await db.commit()
        await db.refresh(entry)
        count, total = await _totals(artifact.id, db)
        return {**_entry_out(entry), "count": count,
                "total_bytes": total}


@router.delete("/artifacts/{artifact_id}/kv/entry")
async def delete_artifact_kv_entry(
    artifact_id: str,
    key: str = Query(max_length=128),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    artifact = await _owned_artifact(artifact_id, current_user.id, db)
    try:
        validate_key(key)
    except KVValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    async with artifact_kv_write_lock(artifact.id):
        result = await db.execute(sa_delete(ArtifactKVEntry).where(
            ArtifactKVEntry.artifact_id == artifact.id,
            ArtifactKVEntry.key == key))
        await db.commit()
        return {"ok": True, "deleted": bool(result.rowcount)}


@router.delete("/artifacts/{artifact_id}/kv")
async def clear_artifact_kv(
    artifact_id: str,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    artifact = await _owned_artifact(artifact_id, current_user.id, db)
    async with artifact_kv_write_lock(artifact.id):
        # SB-07: clear-all clears artifact state only; reserved
        # consent keys (mcp:bindings) survive — artifact code must
        # not be able to wipe (or plant) the owner's consent record.
        result = await db.execute(sa_delete(ArtifactKVEntry).where(
            ArtifactKVEntry.artifact_id == artifact.id,
            ~ArtifactKVEntry.key.like("mcp:%")))
        await db.commit()
        return {"ok": True, "deleted": int(result.rowcount or 0)}


@router.post("/artifacts/{artifact_id}/kv/batch")
async def batch_artifact_kv(
    artifact_id: str,
    payload: KVBatchIn,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """Atomic batch: every op applies or none does (one transaction)."""
    artifact = await _owned_artifact(artifact_id, current_user.id, db)
    async with artifact_kv_write_lock(artifact.id):
        # FIX13-PERF: one preload + one totals aggregate for the whole
        # batch, caps tracked in memory, one flush at the end
        # (measured: 50 sets were 152 queries — select + totals +
        # flush per op). Sequential semantics are unchanged: a get
        # sees an earlier set/delete in the same batch, cap checks
        # run in op order, and any refusal rolls everything back.
        keys = list(dict.fromkeys(op.key for op in payload.operations))
        entries: dict[str, ArtifactKVEntry | None] = {k: None for k in keys}
        for row in (await db.execute(select(ArtifactKVEntry).where(
                ArtifactKVEntry.artifact_id == artifact.id,
                ArtifactKVEntry.key.in_(keys)))).scalars().all():
            entries[row.key] = row
        count, total = await _totals(artifact.id, db)
        fresh: set[int] = set()       # entries created by this batch
        pending_delete: set[str] = set()
        results: list[dict] = []
        try:
            for op in payload.operations:
                try:
                    validate_key(op.key)
                except KVValidationError as exc:
                    raise HTTPException(status_code=422, detail=str(exc)) from exc
                entry = entries[op.key]
                if op.op == "get":
                    results.append({
                        "op": "get", "key": op.key, "found": entry is not None,
                        "value": decode_value(entry.value_json) if entry else None,
                    })
                elif op.op == "set":
                    try:
                        text, size = encode_value(op.value)
                    except KVValidationError as exc:
                        raise HTTPException(
                            status_code=422, detail=str(exc)) from exc
                    if entry is None and count >= MAX_KEYS_PER_ARTIFACT:
                        raise HTTPException(
                            status_code=422,
                            detail=f"This artifact already holds "
                                   f"{MAX_KEYS_PER_ARTIFACT} keys, "
                                   "the per-artifact limit. "
                                   "Delete a key first.")
                    new_total = total - (entry.value_bytes if entry else 0) + size
                    if new_total > MAX_TOTAL_BYTES:
                        raise HTTPException(
                            status_code=422,
                            detail=f"Artifact storage would exceed "
                                   f"{MAX_TOTAL_BYTES} bytes "
                                   f"(currently {total}). "
                                   "Delete or shrink a value first.")
                    if entry is None:
                        if op.key in pending_delete:
                            # Recreate-after-delete in one batch: flush
                            # the pending delete first so the unique
                            # (artifact, key) index never sees both rows.
                            await db.flush()
                            pending_delete.clear()
                        entry = ArtifactKVEntry(
                            artifact_id=artifact.id,
                            user_id=current_user.id, key=op.key,
                            value_json=text, value_bytes=size)
                        db.add(entry)
                        fresh.add(id(entry))
                        entries[op.key] = entry
                        count += 1
                    else:
                        entry.value_json = text
                        entry.value_bytes = size
                        entry.updated_at = datetime.now(UTC)
                    total = new_total
                    results.append({"op": "set", "key": op.key,
                                    "bytes": size})
                else:  # delete
                    if entry is None:
                        results.append({"op": "delete", "key": op.key,
                                        "deleted": False})
                        continue
                    if id(entry) in fresh:
                        db.expunge(entry)  # never reached the database
                        fresh.discard(id(entry))
                    else:
                        await db.delete(entry)
                        pending_delete.add(op.key)
                    entries[op.key] = None
                    count -= 1
                    total -= entry.value_bytes
                    results.append({"op": "delete", "key": op.key,
                                    "deleted": True})
        except HTTPException:
            await db.rollback()
            raise
        await db.commit()
        return {"results": results, "count": count, "total_bytes": total}
