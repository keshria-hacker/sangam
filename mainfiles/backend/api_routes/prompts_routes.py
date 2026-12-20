"""
api_routes/prompts_routes.py — personal prompt library (SG-0722, D-WF2-5).

The caller's own saved prompts: create, list (search + category
filter), read, update, delete, and "use" (returns the body for
insertion into Chat and bumps use_count). Owner-scoped everywhere:
another account's prompt is a 404, never a leak. The static
PROMPT_TEMPLATES in the Library frontend stay as starter templates;
this module is the personal manager built on top of them.
"""
import json

from fastapi import Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import get_db
from ..models import SavedPrompt
from ..prompt_variables import parse_variables, render_prompt
from .common import router

MAX_PROMPT_TITLE = 200
MAX_PROMPT_BODY = 100_000
MAX_PROMPT_CATEGORY = 64
MAX_PROMPT_TAGS = 20


class PromptIn(BaseModel):
    title: str = Field(min_length=1, max_length=MAX_PROMPT_TITLE)
    body: str = Field(min_length=1, max_length=MAX_PROMPT_BODY)
    category: str | None = Field(default=None, max_length=MAX_PROMPT_CATEGORY)
    tags: list[str] | None = None


def _tags_out(prompt: SavedPrompt) -> list[str]:
    try:
        tags = json.loads(prompt.tags) if prompt.tags else []
    except (ValueError, TypeError):
        tags = []
    return [t for t in tags if isinstance(t, str)]


def _out(prompt: SavedPrompt) -> dict:
    return {
        "id": prompt.id,
        "title": prompt.title,
        "body": prompt.body,
        "category": prompt.category or "general",
        "tags": _tags_out(prompt),
        "use_count": int(prompt.use_count or 0),
        "variables": parse_variables(prompt.body),
        "created_at": prompt.created_at.isoformat() if prompt.created_at else None,
        "updated_at": prompt.updated_at.isoformat() if prompt.updated_at else None,
    }


def _clean_tags(tags: list[str] | None) -> list[str]:
    cleaned = []
    for tag in tags or []:
        tag = str(tag).strip()[:32]
        if tag and tag not in cleaned:
            cleaned.append(tag)
        if len(cleaned) >= MAX_PROMPT_TAGS:
            break
    return cleaned


def _clean_prompt(payload: PromptIn) -> tuple[str, str]:
    """FIX21-BACKEND: whitespace-only title/body saved a blank,
    unusable prompt (min_length counts spaces). Refuse plainly."""
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=422,
                            detail="Enter a prompt title.")
    if not payload.body.strip():
        raise HTTPException(status_code=422,
                            detail="Write the prompt text first.")
    return title, payload.body


async def _get_owned(prompt_id: str, user_id: str, db: AsyncSession) -> SavedPrompt:
    prompt = await db.get(SavedPrompt, prompt_id)
    if not prompt or prompt.user_id != user_id:
        raise HTTPException(status_code=404, detail="Prompt not found")
    return prompt


@router.get("/prompts")
async def list_prompts(q: str | None = Query(default=None, max_length=200),
                       category: str | None = Query(default=None, max_length=MAX_PROMPT_CATEGORY),
                       db: AsyncSession = Depends(get_db),
                       current_user=Depends(get_current_user)):
    """List the caller's saved prompts, newest first.

    ``q`` matches title, body, or tags (case-insensitive substring);
    ``category`` is an exact match.
    """
    # FIX42-E: light list — cards show body[:160]; Use/Copy/Edit
    # load the chosen prompt whole from the detail route. Every
    # row used to haul/ship its body whole (100 KB cap, unbounded
    # count; 100 prompts in the bench: 5.52 MB) and parse its
    # variables. body is the 161-char preview (the +1 keeps the
    # card ellipsis exact), body_truncated says when it is not
    # the whole prompt, variables are omitted, not emptied.
    from sqlalchemy import func as _func
    stmt = select(
        SavedPrompt.id, SavedPrompt.title,
        _func.substr(SavedPrompt.body, 1, 161).label("body"),
        (_func.length(_func.coalesce(SavedPrompt.body, "")) > 160)
        .label("body_truncated"),
        SavedPrompt.category, SavedPrompt.tags,
        SavedPrompt.use_count, SavedPrompt.created_at,
        SavedPrompt.updated_at).where(
        SavedPrompt.user_id == current_user.id)
    if category:
        stmt = stmt.where(SavedPrompt.category == category.strip())
    if q:
        # FIX25-SEC: escape LIKE wildcards — a search for "%" or
        # "_" matched every saved prompt instead of the literal
        # text (the runs-search precedent, FIX24-SEC).
        escaped = (q.strip().lower().replace("\\", "\\\\")
                   .replace("%", "\\%").replace("_", "\\_"))
        needle = f"%{escaped}%"
        from sqlalchemy import func
        stmt = stmt.where(or_(
            func.lower(SavedPrompt.title).like(needle, escape="\\"),
            func.lower(SavedPrompt.body).like(needle, escape="\\"),
            func.lower(SavedPrompt.tags).like(needle, escape="\\"),
        ))
    rows = (await db.execute(stmt.order_by(
        SavedPrompt.updated_at.desc(), SavedPrompt.id.desc()))).all()
    return {"prompts": [{
        "id": r.id, "title": r.title, "body": r.body or "",
        "body_truncated": bool(r.body_truncated),
        "category": r.category or "general",
        "tags": _tags_out(r), "use_count": int(r.use_count or 0),
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    } for r in rows]}


@router.post("/prompts", status_code=201)
async def create_prompt(payload: PromptIn, db: AsyncSession = Depends(get_db),
                        current_user=Depends(get_current_user)):
    """Save a prompt to the caller's library."""
    title, body = _clean_prompt(payload)
    prompt = SavedPrompt(
        user_id=current_user.id,
        title=title,
        body=body,
        category=(payload.category or "general").strip() or "general",
        tags=json.dumps(_clean_tags(payload.tags)),
    )
    db.add(prompt)
    await db.commit()
    await db.refresh(prompt)
    return _out(prompt)


@router.get("/prompts/{prompt_id}")
async def get_prompt(prompt_id: str, db: AsyncSession = Depends(get_db),
                     current_user=Depends(get_current_user)):
    return _out(await _get_owned(prompt_id, current_user.id, db))


@router.put("/prompts/{prompt_id}")
async def update_prompt(prompt_id: str, payload: PromptIn,
                        db: AsyncSession = Depends(get_db),
                        current_user=Depends(get_current_user)):
    prompt = await _get_owned(prompt_id, current_user.id, db)
    prompt.title, prompt.body = _clean_prompt(payload)
    prompt.category = (payload.category or "general").strip() or "general"
    prompt.tags = json.dumps(_clean_tags(payload.tags))
    await db.commit()
    await db.refresh(prompt)
    return _out(prompt)


@router.delete("/prompts/{prompt_id}")
async def delete_prompt(prompt_id: str, db: AsyncSession = Depends(get_db),
                        current_user=Depends(get_current_user)):
    prompt = await _get_owned(prompt_id, current_user.id, db)
    # FIX24-E2E: saved-prompt delete had no undo at all.
    from ..undo_journal import journal_add, prompt_snapshot
    entry = await journal_add(
        db, current_user.id, action="delete_prompt",
        surface="work.prompts",
        label=f"Deleted saved prompt '{prompt.title}'",
        inverse_kind="prompt_restore",
        payload={"mode": "recreate",
                 "prompt": prompt_snapshot(prompt)},
        actor="user")
    await db.delete(prompt)
    await db.commit()
    out = {"ok": True}
    if entry is not None:
        out["undo_journal_id"] = entry.id
    return out


class PromptRenderIn(BaseModel):
    body: str = Field(min_length=1, max_length=MAX_PROMPT_BODY)
    values: dict[str, str] | None = None


class PromptUseIn(BaseModel):
    values: dict[str, str] | None = None


@router.post("/prompts/render")
async def render_prompt_body(payload: PromptRenderIn,
                             current_user=Depends(get_current_user)):
    """Render ``{{variables}}`` in an ad-hoc body (templates, preview).

    Stateless: nothing is stored and no use is counted. Missing
    required variables are named, never silently left or invented.
    """
    # P51B21-B: a spaces-only body rendered "successfully" as
    # spaces; creating the same prompt already refuses plainly.
    if not payload.body.strip():
        raise HTTPException(status_code=422,
                            detail="Write the prompt text first.")
    rendered, missing = render_prompt(payload.body, payload.values)
    return {"body": rendered, "variables": parse_variables(payload.body),
            "missing": missing}


@router.post("/prompts/{prompt_id}/use")
async def use_prompt(prompt_id: str, payload: PromptUseIn | None = None,
                     db: AsyncSession = Depends(get_db),
                     current_user=Depends(get_current_user)):
    """Record one "Use in chat" insertion and return the rendered body.

    ``{{variable}}`` placeholders are filled from ``values`` (defaults
    apply when a value is absent); a missing required variable is a
    422 naming it and does not count as a use. The frontend prefills
    a new chat with the returned body; nothing is sent until the
    user submits the chat.
    """
    prompt = await _get_owned(prompt_id, current_user.id, db)
    rendered, missing = render_prompt(
        prompt.body, payload.values if payload else None)
    if missing:
        raise HTTPException(
            status_code=422,
            detail="Fill in the prompt variables first: " + ", ".join(missing))
    # FIX21-BACKEND: read-modify-write lost concurrent uses (two
    # taps both read N, both wrote N+1). One atomic increment.
    from sqlalchemy import func, update

    await db.execute(
        update(SavedPrompt)
        .where(SavedPrompt.id == prompt.id,
               SavedPrompt.user_id == current_user.id)
        .values(use_count=func.coalesce(SavedPrompt.use_count, 0) + 1)
        .execution_options(synchronize_session=False))
    await db.commit()
    await db.refresh(prompt)
    return {"id": prompt.id, "title": prompt.title, "body": rendered,
            "variables": parse_variables(prompt.body),
            "use_count": prompt.use_count}
