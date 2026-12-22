"""Project plans with persistent checkpoints and revision-checked edits."""

from datetime import UTC, datetime

from backend.auth import get_current_user
from backend.database import get_db
from backend.models import ProjectPlanItem
from backend.schemas import MAX_PROJECT_PLAN_ITEMS, ProjectPlanId, ProjectPlanIn
from fastapi import Depends, HTTPException, Query, Response
from pydantic import Field
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.single_call_once import (
    KeyedIn,
    PreEffectRefusal,
    rollback_on_error,
    run_create_once,
)

from .common import router
from ..project_access import _owned_project, lock_owned_project


class PlanItemCreate(ProjectPlanIn, KeyedIn):
    """P46-AUTO-AGENT: create carries the intent key; edit and
    snapshot import keep the plain ProjectPlanIn shape."""


class PlanItemEdit(ProjectPlanIn):
    revision: int = Field(ge=1)


def _item_out(item: ProjectPlanItem) -> dict:
    return {
        "id": item.id,
        "kind": item.kind,
        "title": item.title,
        "state": item.state,
        "checkpoint": item.checkpoint,
        "milestone_id": item.milestone_id,
        "revision": item.revision,
    }


async def _validate_milestone(db: AsyncSession, project_id: str, payload: ProjectPlanIn) -> None:
    if payload.milestone_id is None:
        return
    if payload.kind != "task" or not await db.scalar(select(ProjectPlanItem.id).where(
        ProjectPlanItem.id == payload.milestone_id,
        ProjectPlanItem.project_id == project_id,
        ProjectPlanItem.kind == "milestone",
    )):
        raise HTTPException(status_code=422, detail="Choose a milestone in this project.")


async def _read_for_write(db: AsyncSession, project_id: str, item_id: str, revision: int) -> ProjectPlanItem:
    item = await db.scalar(select(ProjectPlanItem).where(
        ProjectPlanItem.id == item_id, ProjectPlanItem.project_id == project_id,
    ))
    if item is None:
        raise HTTPException(status_code=404, detail="Project plan item not found.")
    if item.revision != revision:
        raise HTTPException(status_code=409, detail="This plan item changed. Reload the plan before editing.")
    return item


@router.get("/projects/{project_id}/plan")
async def get_project_plan(project_id: ProjectPlanId, response: Response,
                           db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    await _owned_project(db, project_id, user.id)
    items = list(await db.scalars(select(ProjectPlanItem).where(ProjectPlanItem.project_id == project_id)
                                  .order_by(ProjectPlanItem.created_at, ProjectPlanItem.id)))
    tasks = [item for item in items if item.kind == "task"]
    completed = [item for item in tasks if item.state == "done"]
    active = next((item for item in tasks if item.state == "in_progress"), None)
    upcoming = active or next((item for item in tasks if item.state == "todo"), None)
    last = max(completed, key=lambda item: (item.completed_at or item.created_at, item.id), default=None)
    response.headers["Cache-Control"] = "no-store"
    return {
        "items": [_item_out(item) for item in items],
        "done": len(completed),
        "next_task": _item_out(upcoming) if upcoming else None,
        "last_completed": _item_out(last) if last else None,
    }


@router.post("/projects/{project_id}/plan", status_code=201)
async def create_plan_item(project_id: ProjectPlanId, payload: PlanItemCreate,
                           db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """P46-AUTO-AGENT: one claimed intent per plan-item create —
    a retry used to duplicate the item (and eat the 500 cap).
    Cap/milestone refusals are pre-effect and burn no intent;
    exact title/checkpoint ride shown_once, the stored replay
    is secret-scrubbed. Edit/delete keep their revision CAS."""
    shown_once: dict = {}

    async def _produce():
        try:
            await lock_owned_project(db, project_id, user.id)
        except HTTPException as exc:
            raise PreEffectRefusal(exc.status_code, exc.detail) from exc
        count = await db.scalar(
            select(func.count()).select_from(ProjectPlanItem).where(
                ProjectPlanItem.project_id == project_id,
            ))
        if count >= MAX_PROJECT_PLAN_ITEMS:
            raise PreEffectRefusal(
                422, f"This project already has {MAX_PROJECT_PLAN_ITEMS} plan items.")
        try:
            await _validate_milestone(db, project_id, payload)
        except HTTPException as exc:
            raise PreEffectRefusal(exc.status_code, exc.detail) from exc
        item = ProjectPlanItem(
            project_id=project_id,
            **payload.model_dump(exclude={"idempotency_key"}),
            completed_at=datetime.now(UTC) if payload.state == "done" else None)
        db.add(item)
        await db.flush()
        result = _item_out(item)
        await db.commit()
        shown_once.update(result)
        return result

    return await run_create_once(
        user.id, scope=f"project-plan-create:{project_id}",
        label="project plan item", kind="project",
        key=payload.idempotency_key, produce=rollback_on_error(db, _produce),
        shown_once=shown_once)


@router.put("/projects/{project_id}/plan/{item_id}")
async def edit_plan_item(project_id: ProjectPlanId, item_id: ProjectPlanId, payload: PlanItemEdit,
                         db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    await lock_owned_project(db, project_id, user.id)
    item = await _read_for_write(db, project_id, item_id, payload.revision)
    if payload.kind != item.kind:
        raise HTTPException(status_code=422, detail="Create a new item to change its type.")
    await _validate_milestone(db, project_id, payload)
    if item.state != payload.state:
        item.completed_at = datetime.now(UTC) if payload.state == "done" else None
    item.title, item.state = payload.title, payload.state
    item.checkpoint, item.milestone_id = payload.checkpoint, payload.milestone_id
    item.revision += 1
    result = _item_out(item)
    await db.commit()
    return result


@router.delete("/projects/{project_id}/plan/{item_id}", status_code=204)
async def delete_plan_item(project_id: ProjectPlanId, item_id: ProjectPlanId, revision: int = Query(ge=1),
                           db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    await lock_owned_project(db, project_id, user.id)
    item = await _read_for_write(db, project_id, item_id, revision)
    if item.kind == "milestone":
        await db.execute(update(ProjectPlanItem).where(
            ProjectPlanItem.project_id == project_id, ProjectPlanItem.milestone_id == item_id,
        ).values(milestone_id=None, revision=ProjectPlanItem.revision + 1))
    await db.delete(item)
    await db.commit()
