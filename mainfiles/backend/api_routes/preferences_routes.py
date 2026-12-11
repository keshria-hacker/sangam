"""api_routes/preferences_routes.py — Phase 7 P7-11b.

  POST /chats/{id}/auto-title-tags   system-model title + tags (heuristic fallback)
  POST /composer/complete            ghost Tab completion (model or heuristic)
  GET  /user/profile                 display name / bio / avatar + username
  PUT  /user/profile                 update profile (settings-backed)
  GET  /knowledge/retrieval-tuning   resolved tuning values
  POST /knowledge/retrieval-preview  score sample docs with the tuning

Owner-scoped throughout; another account's chat is a plain 404.
"""
from __future__ import annotations

import json

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import llm
from ..auth import get_current_user
from ..chat_depth import _collect_completion
from ..database import get_db
from ..models import Chat, Message, UserPreference
from ..preferences import (
    clean_profile,
    heuristic_ghost,
    heuristic_tags,
    heuristic_title,
    parse_pinned_models,
    parse_quick_actions,
    parse_title_tags,
    preview_retrieval,
    resolve_retrieval_tuning,
    sanitize_ghost,
)
from .common import router, visible_chat_scope


async def _settings(db: AsyncSession, user_id: str) -> dict:
    pref = await db.get(UserPreference, user_id)
    try:
        blob = json.loads(pref.settings_json) if pref and pref.settings_json else {}
    except (ValueError, TypeError):
        blob = {}
    return blob if isinstance(blob, dict) else {}


async def _save_settings(db: AsyncSession, user_id: str, blob: dict) -> None:
    pref = await db.get(UserPreference, user_id)
    if pref is None:
        pref = UserPreference(user_id=user_id)
        db.add(pref)
    pref.settings_json = json.dumps(blob)
    await db.commit()


def _system_model(blob: dict, fallback: str | None) -> str:
    """Per-task system model setting wins, then the caller's model."""
    candidate = str(blob.get("systemModel") or "").strip() or (fallback or "")
    return candidate if candidate and llm._resolve_model(candidate) else ""


# ---------------------------------------------------------- title + tags
class AutoTitleTagsIn(BaseModel):
    model: str | None = Field(default=None, max_length=200)
    force: bool = False  # regenerate even if a custom title exists


@router.post("/chats/{chat_id}/auto-title-tags")
async def auto_title_tags(chat_id: str, payload: AutoTitleTagsIn,
                          db: AsyncSession = Depends(get_db),
                          current_user=Depends(get_current_user)):
    """Generate the chat title + tags with the system model; heuristic
    fallback labelled by source. Respects the title/tags toggles unless
    ``force`` (the explicit Regenerate action)."""
    chat = await db.scalar(select(Chat).where(
        Chat.id == chat_id, visible_chat_scope(current_user.id)))
    if chat is None:
        raise HTTPException(status_code=404, detail="Chat not found")
    blob = await _settings(db, current_user.id)
    want_title = payload.force or blob.get("titleAutoGeneration", True) is not False
    want_tags = payload.force or blob.get("tagsAutoGeneration", True) is not False
    if not want_title and not want_tags:
        return {"title": chat.title, "tags": [], "source": "disabled",
                "title_source": "disabled", "tags_source": "disabled"}
    messages = list(await db.scalars(
        select(Message).where(Message.chat_id == chat.id)
        .order_by(Message.created_at, Message.id).limit(12)))
    first_user = next((m.content for m in messages if m.role == "user"), "")
    convo = "\n".join(f"{m.role}: {(m.content or '')[:600]}" for m in messages)[:6000]
    title: str | None = None
    tags: list[str] = []
    source = "heuristic"
    model_id = _system_model(blob, payload.model or chat.model)
    if model_id and convo.strip():
        template = str(blob.get("titleTagsPrompt") or "").strip() or (
            "Name this conversation. Reply with ONLY JSON: "
            '{"title": "short specific title, max 8 words", '
            '"tags": ["3-6", "lowercase-topic-tags"]}')
        try:
            text = await _collect_completion(
                model_id, [{"role": "user",
                            "content": f"{template}\n\nConversation:\n{convo}"}],
                db, current_user.id)
            title, tags = parse_title_tags(text)
            if title or tags:
                source = "model"
        except Exception:  # noqa: BLE001 — heuristic fallback below
            title, tags = None, []
    if want_title:
        # Never overwrite a custom title without force: only the
        # auto-created titles (default, first-message prefix, or the
        # heuristic itself) are replaceable (P7-19 surfaces milestone).
        current = (chat.title or "").strip()
        replaceable = (
            payload.force or not current or current == "New chat"
            or current == first_user[:60].strip()
            or current == heuristic_title(first_user))
        if replaceable:
            chat.title = title or heuristic_title(first_user)
    if want_tags:
        tags = tags or heuristic_tags(convo or first_user)
        chat.key_topics = ",".join(tags)[:500] or None
    else:
        tags = [t for t in (chat.key_topics or "").split(",") if t]
    await db.commit()
    return {"title": chat.title, "tags": tags, "source": source,
            "model": model_id or None}


# ------------------------------------------------------------ ghost text
class CompleteIn(BaseModel):
    draft: str = Field(min_length=1, max_length=4000)
    model: str | None = Field(default=None, max_length=200)
    chat_id: str | None = Field(default=None, max_length=64)


@router.post("/composer/complete")
async def composer_complete(payload: CompleteIn,
                            db: AsyncSession = Depends(get_db),
                            current_user=Depends(get_current_user)):
    """Ghost completion for the composer draft. Off unless the user
    enabled prompt autocomplete (cost guard); heuristic fallback is
    labelled, never passed off as a model."""
    blob = await _settings(db, current_user.id)
    if blob.get("promptAutocomplete") is not True:
        return {"completion": "", "source": "disabled"}
    draft = payload.draft
    if len(draft.strip()) < 4:
        return {"completion": "", "source": "too-short"}
    model_id = _system_model(blob, payload.model)
    if model_id:
        try:
            text = await _collect_completion(
                model_id,
                [{"role": "user", "content":
                  "Continue this draft message the user is typing. Reply "
                  "with ONLY the continuation (max 25 words), no quotes, "
                  f"no preamble:\n\n{draft[-1500:]}"}],
                db, current_user.id)
            completion = sanitize_ghost(draft, text)
            if completion:
                return {"completion": completion, "source": "model",
                        "model": model_id}
        except Exception:  # noqa: BLE001 — heuristic fallback below
            pass
    return {"completion": heuristic_ghost(draft), "source": "heuristic"}


# ---------------------------------------------------------------- profile
class ProfileIn(BaseModel):
    displayName: str = Field(default="", max_length=200)
    profileBio: str = Field(default="", max_length=2000)
    profileAvatar: str = Field(default="", max_length=32)


@router.get("/user/profile")
async def get_profile(db: AsyncSession = Depends(get_db),
                      current_user=Depends(get_current_user)):
    blob = await _settings(db, current_user.id)
    profile = clean_profile(blob)
    return {**profile, "username": current_user.username,
            "defaultModel": str(blob.get("defaultModel") or ""),
            "pinnedModels": parse_pinned_models(blob.get("pinnedModels")),
            "quickActions": parse_quick_actions(blob.get("customQuickActions"))}


@router.put("/user/profile")
async def put_profile(payload: ProfileIn,
                      db: AsyncSession = Depends(get_db),
                      current_user=Depends(get_current_user)):
    blob = await _settings(db, current_user.id)
    blob.update(clean_profile(payload.model_dump()))
    await _save_settings(db, current_user.id, blob)
    return {**clean_profile(blob), "username": current_user.username}


# --------------------------------------------------------- retrieval tune
@router.get("/knowledge/retrieval-tuning")
async def get_retrieval_tuning(db: AsyncSession = Depends(get_db),
                               current_user=Depends(get_current_user)):
    blob = await _settings(db, current_user.id)
    return {"tuning": resolve_retrieval_tuning(blob),
            "ragTemplate": str(blob.get("ragTemplate") or "")}


class RetrievalPreviewIn(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    documents: list[dict] = Field(default_factory=list, max_length=50)
    tuning: dict | None = None  # unsaved panel values to preview with


@router.post("/knowledge/retrieval-preview")
async def post_retrieval_preview(payload: RetrievalPreviewIn,
                                 db: AsyncSession = Depends(get_db),
                                 current_user=Depends(get_current_user)):
    blob = await _settings(db, current_user.id)
    if payload.tuning:
        blob = {**blob, **payload.tuning}
    tuning = resolve_retrieval_tuning(blob)
    docs = [{"id": str(d.get("id") or ""), "title": str(d.get("title") or ""),
             "text": str(d.get("text") or "")[:20000]}
            for d in payload.documents if isinstance(d, dict)]
    return {"tuning": tuning,
            "results": preview_retrieval(payload.query, docs, tuning)}
