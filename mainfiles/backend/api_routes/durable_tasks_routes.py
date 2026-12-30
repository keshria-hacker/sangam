"""
api_routes/durable_tasks_routes.py — P3-21 durable task queue API.

* Durable tasks: enqueue / list / get / cancel / retry
  (``/durable-tasks``) — the pi-durable task runtime: a queued task
  survives a restart, a claimed task interrupted by one is reconciled
  back to ``queued`` on startup, and a failed task retries with
  backoff until its attempts are exhausted.
* Document runtime: ``POST /durable-tasks/{id}/document-progress``
  checkpoints a ``document`` task's in-progress sections (the
  pi-durable document runtime — progress survives a restart and the
  worker resumes from the last checkpoint, never from scratch).

Sangam-native; no external product names in the API. There is no
claim endpoint on purpose: claiming is a worker-internal operation —
exposing it over HTTP would let any caller grab tasks.
"""
from backend.api_routes.common import router
from backend.auth import get_current_user
from backend.database import get_db
from backend.durable_tasks import (
    TASK_KINDS,
    TASK_STATUSES,
    cancel_task,
    enqueue_task,
    get_task,
    list_tasks,
    load_document_progress,
    retry_task,
    save_document_progress,
    task_out,
)
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession


class TaskIn(BaseModel):
    kind: str = "general"  # agent | document | general
    title: str = ""
    payload: dict = Field(default_factory=dict)
    max_attempts: int = Field(default=3, ge=1, le=10)


class DocumentProgressIn(BaseModel):
    sections: list[dict] = Field(default_factory=list)
    target_id: str | None = None
    title: str | None = None


@router.post("/durable-tasks", status_code=201)
async def create_durable_task(payload: TaskIn,
                              db: AsyncSession = Depends(get_db),
                              user=Depends(get_current_user)):
    if payload.kind not in TASK_KINDS:
        raise HTTPException(
            status_code=422, detail="That task type is not supported. "
            "Choose a real task type.")  # P51B60-B plain words
    try:
        row = await enqueue_task(
            db, user_id=user.id, kind=payload.kind, title=payload.title,
            payload=payload.payload, max_attempts=payload.max_attempts)
    except ValueError as exc:  # P33-STRESS: oversized payload
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return task_out(row)


@router.get("/durable-tasks")
async def list_durable_tasks(status: str | None = None,
                             kind: str | None = None,
                             limit: int = 100,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    if status is not None and status not in TASK_STATUSES:
        raise HTTPException(
            status_code=422, detail="That task status is not supported. "
            "Choose a real task status.")  # P51B60-B
    if kind is not None and kind not in TASK_KINDS:
        raise HTTPException(
            status_code=422, detail="That task type is not supported. "
            "Choose a real task type.")  # P51B60-B
    rows = await list_tasks(db, user_id=user.id, status=status,
                            kind=kind, limit=limit)
    return {"tasks": [task_out(r) for r in rows]}


@router.get("/durable-tasks/{task_id}")
async def get_durable_task(task_id: str,
                           db: AsyncSession = Depends(get_db),
                           user=Depends(get_current_user)):
    row = await get_task(db, task_id=task_id, user_id=user.id)
    if row is None:
        raise HTTPException(status_code=404, detail="task not found")
    return task_out(row)


@router.post("/durable-tasks/{task_id}/cancel")
async def cancel_durable_task(task_id: str,
                              db: AsyncSession = Depends(get_db),
                              user=Depends(get_current_user)):
    row = await get_task(db, task_id=task_id, user_id=user.id)
    if row is None:
        raise HTTPException(status_code=404, detail="task not found")
    if not await cancel_task(db, task_id=task_id, user_id=user.id):
        raise HTTPException(
            status_code=409,
            detail="This task cannot be cancelled now.")  # P51B52-B plain words
    row = await get_task(db, task_id=task_id, user_id=user.id)
    return task_out(row)


@router.post("/durable-tasks/{task_id}/retry")
async def retry_durable_task(task_id: str,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    row = await get_task(db, task_id=task_id, user_id=user.id)
    if row is None:
        raise HTTPException(status_code=404, detail="task not found")
    if not await retry_task(db, task_id=task_id, user_id=user.id):
        raise HTTPException(
            status_code=409,
            detail="This task cannot be retried now.")  # P51B52-B plain words
    row = await get_task(db, task_id=task_id, user_id=user.id)
    return task_out(row)


@router.post("/durable-tasks/{task_id}/document-progress")
async def save_durable_task_document_progress(
        task_id: str, payload: DocumentProgressIn,
        db: AsyncSession = Depends(get_db),
        user=Depends(get_current_user)):
    row = await get_task(db, task_id=task_id, user_id=user.id)
    if row is None:
        raise HTTPException(status_code=404, detail="task not found")
    if row.kind != "document":
        raise HTTPException(
            status_code=422,
            detail="document progress can only be saved on a document task")
    ok = await save_document_progress(
        db, task_id=task_id, user_id=user.id, sections=payload.sections,
        target_id=payload.target_id, title=payload.title)
    if not ok:
        raise HTTPException(status_code=409,
                            detail="could not save document progress")
    state = await load_document_progress(db, task_id=task_id, user_id=user.id)
    return {"task_id": task_id, "document_state": state or {}}
