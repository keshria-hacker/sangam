"""api_routes/chat_perfection_routes.py — Phase 8 P8-CHAT-1.

  PATCH /chats/{id}/messages/{mid}          edit an assistant reply (version kept)
  POST  /chats/{id}/messages/{mid}/restore  restore an earlier version
  POST  /chats/{id}/side-ask                ephemeral side chat (not saved)
  POST  /chats/{id}/multi-ask               same prompt, 2-4 models, tabbed
  POST  /chats/{id}/append-exchange         keep a side/multi answer in chat
  POST  /chat/code-run                      run a Python code block (sandbox)
  GET   /chat/export-folder?group_name=    folder (group) export as zip
  POST  /user/profile/avatar                upload avatar photo (owner-only)
  GET   /user/profile/avatar                own avatar photo
  DELETE /user/profile/avatar               remove avatar photo

Owner-scoped throughout via visible_chat_scope; another account's chat is
a plain 404. Side/multi answers are never saved unless the user explicitly
keeps one via append-exchange.
"""
from __future__ import annotations

import ast
import asyncio
import io
import json
import re
import zipfile
from datetime import UTC, datetime, timedelta

from fastapi import Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import func, literal_column, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .. import llm
from ..auth import get_current_user
from ..chat_depth import _collect_completion
from ..conditional_json import conditional_json
from ..chat_perfection import (
    AVATAR_MAX_BYTES, message_versions,
    parse_generation, push_version, render_chat_text, replace_code_block,
    validate_avatar,
)
from ..config import settings
from ..json_store import atomic_write_bytes
from ..database import AsyncSessionLocal, get_db
from ..models import Chat, Message, UserPreference
from .common import content_disposition, router, visible_chat_scope


async def _visible_chat(db: AsyncSession, chat_id: str, user_id: str) -> Chat:
    chat = await db.scalar(select(Chat).where(
        Chat.id == chat_id, visible_chat_scope(user_id)))
    if chat is None:
        raise HTTPException(status_code=404, detail="Chat not found")
    return chat


def _require_unlocked(chat: Chat) -> None:
    """P8-CHAT-2 locked chat: read-only until unlocked (423)."""
    if getattr(chat, "locked", False):
        raise HTTPException(
            status_code=423,
            detail="This chat is locked. Unlock it to make changes.")


async def _assistant_message(db: AsyncSession, chat: Chat, message_id: str) -> Message:
    message = await db.get(Message, message_id)
    if message is None or message.chat_id != chat.id or message.role != "assistant":
        raise HTTPException(status_code=404, detail="Message not found")
    return message


def _message_out(message: Message) -> dict:
    generation = parse_generation(message.generation_json)
    return {"id": message.id, "content": message.content, "model": message.model,
            "edited_at": generation.get("edited_at"),
            "versions": message_versions(generation)}


async def _collect_own_session(model_id: str, messages: list[dict],
                               user_id: str) -> str:
    """One completion on its OWN session (FIX15-BACKEND).

    Multi-ask/drafts run legs in parallel with asyncio.gather;
    sharing the request session across legs is concurrent use of
    one AsyncSession, which SQLAlchemy forbids — legs failed
    intermittently with session-state errors instead of answers.
    The compare route already gives each leg its own session."""
    async with AsyncSessionLocal() as leg_db:
        return await _collect_completion(
            model_id, messages, leg_db, user_id)


def _plain_model_error(exc: Exception) -> str:
    """Provider error text, secret-scrubbed (FIX15-BACKEND: the
    side/multi/draft/rewrite paths returned raw provider text,
    credentialed URLs included; compare already sanitised)."""
    raw = llm.sanitize_error(str(exc))[:500]
    # FIX20-BACKEND: circuit-breaker jargon reached the person
    # verbatim on side/multi/draft/rewrite failures.
    if "circuit breaker" in raw.lower():
        return ("That model kept failing, so Sangam is pausing "
                "it for a short while. Wait a moment, or pick "
                "another model and try again.")
    return raw


async def _write_message(db: AsyncSession, chat: Chat, message: Message,
                         *, content: str | None, generation: dict,
                         model: str | None = None) -> None:
    """Conditional message write (FIX15-BACKEND).

    Edit/restore/rewrite/favourite read the row, then wrote it
    back unconditionally: a concurrent change in between (an
    edit landing while a rewrite was generating) was overwritten
    and its version lost. The write now only lands on the exact
    content+generation read; the loser gets a plain 409 and
    nothing is clobbered."""
    old_content, old_generation = message.content, message.generation_json
    values: dict = {"generation_json": json.dumps(generation)}
    if content is not None:
        values["content"] = content
    if model is not None:
        values["model"] = model
    result = await db.execute(
        update(Message)
        .where(Message.id == message.id,
               Message.chat_id == chat.id,
               Message.content.is_(None) if old_content is None
               else Message.content == old_content,
               Message.generation_json.is_(None)
               if old_generation is None
               else Message.generation_json == old_generation)
        .values(**values)
        .execution_options(synchronize_session=False))
    if result.rowcount != 1:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This reply changed while you were working on "
                   "it. Reload the chat and try again.")
    if content is not None:
        message.content = content
    message.generation_json = values["generation_json"]
    if model is not None:
        message.model = model
    chat.updated_at = datetime.now(UTC)
    await db.commit()


# ------------------------------------------------- edit / restore versions
class EditMessageIn(BaseModel):
    content: str | None = Field(default=None, min_length=1, max_length=100_000)
    code_block_index: int | None = Field(default=None, ge=0, le=200)
    code: str | None = Field(default=None, max_length=100_000)


@router.patch("/chats/{chat_id}/messages/{message_id}")
async def edit_assistant_message(chat_id: str, message_id: str,
                                 payload: EditMessageIn,
                                 db: AsyncSession = Depends(get_db),
                                 current_user=Depends(get_current_user)):
    """Edit an assistant reply (whole message, or one fenced code block).
    The previous text is kept as a version — editing never destroys it."""
    chat = await _visible_chat(db, chat_id, current_user.id)
    _require_unlocked(chat)
    message = await _assistant_message(db, chat, message_id)
    if payload.code_block_index is not None:
        if payload.code is None:
            raise HTTPException(status_code=422, detail="code is required with code_block_index")
        new_content = replace_code_block(message.content or "",
                                         payload.code_block_index, payload.code)
        if new_content is None:
            raise HTTPException(status_code=422, detail="That code block no longer exists. Reload the chat.")
    elif payload.content is not None:
        # FIX20-BACKEND: whitespace-only edit blanked the reply.
        if not payload.content.strip():
            raise HTTPException(
                status_code=422,
                detail="The edited reply cannot be blank.")
        new_content = payload.content
    else:
        raise HTTPException(status_code=422, detail="Provide content, or code_block_index + code.")
    if new_content == message.content:
        return _message_out(message)
    generation = push_version(parse_generation(message.generation_json),
                              content=message.content or "",
                              model=message.model, reason="edited")
    generation["edited_at"] = datetime.now(UTC).isoformat()
    await _write_message(db, chat, message, content=new_content,
                         generation=generation)
    return _message_out(message)


class RestoreVersionIn(BaseModel):
    version_index: int = Field(ge=0, le=50)


@router.post("/chats/{chat_id}/messages/{message_id}/restore")
async def restore_message_version(chat_id: str, message_id: str,
                                  payload: RestoreVersionIn,
                                  db: AsyncSession = Depends(get_db),
                                  current_user=Depends(get_current_user)):
    """Make an earlier version current; the outgoing text becomes a
    version too, so restore is itself undoable."""
    chat = await _visible_chat(db, chat_id, current_user.id)
    _require_unlocked(chat)
    message = await _assistant_message(db, chat, message_id)
    generation = parse_generation(message.generation_json)
    versions = message_versions(generation)
    if payload.version_index >= len(versions):
        raise HTTPException(status_code=422, detail="That version no longer exists. Reload the chat.")
    chosen = versions[payload.version_index]
    if not isinstance(chosen, dict) \
            or not isinstance(chosen.get("content"), str):
        raise HTTPException(
            status_code=422,
            detail="That saved version could not be read, so "
                   "nothing was restored. Reload the chat.")
    generation = push_version(generation, content=message.content or "",
                              model=message.model, reason="restored")
    generation.pop("edited_at", None)
    await _write_message(db, chat, message, content=chosen["content"],
                         generation=generation,
                         model=chosen.get("model") or None)
    return _message_out(message)


# ------------------------------------------------------------ side / multi
class SideAskIn(BaseModel):
    question: str = Field(min_length=1, max_length=8000)
    message_id: str | None = Field(default=None, max_length=12)
    model: str | None = Field(default=None, max_length=200)


async def _recent_context(db: AsyncSession, chat: Chat,
                          anchor_id: str | None) -> list[dict]:
    messages = list(await db.scalars(
        select(Message).where(Message.chat_id == chat.id)
        .order_by(Message.created_at.desc(), Message.id.desc()).limit(12)))
    messages.reverse()
    context = [{"role": m.role, "content": (m.content or "")[:4000]}
               for m in messages if m.role in ("user", "assistant")]
    if anchor_id:
        anchor = next((m for m in messages if m.id == anchor_id), None)
        if anchor is not None and all(c["content"] != (anchor.content or "")[:4000]
                                      for c in context):
            context.append({"role": anchor.role,
                            "content": (anchor.content or "")[:8000]})
    return context


def _resolve(model_id: str | None, chat: Chat) -> str:
    candidate = (model_id or chat.model or "").strip()
    if not candidate or not llm._resolve_model(candidate):
        raise HTTPException(status_code=422,
                            detail="Choose an available model first.")
    return candidate


@router.post("/chats/{chat_id}/side-ask")
async def side_ask(chat_id: str, payload: SideAskIn,
                   db: AsyncSession = Depends(get_db),
                   current_user=Depends(get_current_user)):
    """Ask a side question about this chat. The exchange is NOT saved;
    keep it explicitly via append-exchange."""
    # FIX20-BACKEND: a blank side question spent a model call
    # answering nothing.
    if not payload.question.strip():
        raise HTTPException(status_code=422,
                            detail="Type a question first.")
    chat = await _visible_chat(db, chat_id, current_user.id)
    model_id = _resolve(payload.model, chat)
    context = await _recent_context(db, chat, payload.message_id)
    messages = [
        {"role": "system", "content":
         "You are answering a side question about the conversation below. "
         "Answer directly and briefly; do not continue the main thread."},
        *context,
        {"role": "user", "content": payload.question},
    ]
    try:
        answer = await _collect_completion(model_id, messages, db, current_user.id)
    except Exception as exc:  # noqa: BLE001 — surface a plain failure
        raise HTTPException(
            status_code=502,
            detail=f"The model did not answer: "
                   f"{_plain_model_error(exc)}") from exc
    if not answer:
        raise HTTPException(status_code=502, detail="The model returned an empty answer.")
    return {"answer": answer, "model": model_id, "saved": False}


class MultiAskIn(BaseModel):
    content: str = Field(min_length=1, max_length=32000)
    models: list[str] = Field(min_length=2, max_length=4)


@router.post("/chats/{chat_id}/multi-ask")
async def multi_ask(chat_id: str, payload: MultiAskIn,
                    db: AsyncSession = Depends(get_db),
                    current_user=Depends(get_current_user)):
    """Ask the same prompt of 2-4 models in parallel; tabbed answers,
    none saved until one is kept. A failing model is reported in its
    tab, never sinks the others."""
    if not payload.content.strip():
        raise HTTPException(status_code=422,
                            detail="Type a question first.")
    chat = await _visible_chat(db, chat_id, current_user.id)
    model_ids = list(dict.fromkeys(m.strip() for m in payload.models if m.strip()))
    if len(model_ids) < 2:
        raise HTTPException(status_code=422, detail="Choose at least two different models.")
    for model_id in model_ids:
        _resolve(model_id, chat)
    context = await _recent_context(db, chat, None)

    async def ask(model_id: str) -> dict:
        try:
            answer = await _collect_own_session(
                model_id,
                [*context, {"role": "user", "content": payload.content}],
                current_user.id)
            return {"model": model_id, "answer": answer,
                    "error": None if answer else "The model returned an empty answer."}
        except Exception as exc:  # noqa: BLE001 — per-tab failure
            return {"model": model_id, "answer": "",
                    "error": _plain_model_error(exc)}

    results = await asyncio.gather(*(ask(m) for m in model_ids))
    return {"results": results, "saved": False}


class AppendExchangeIn(BaseModel):
    question: str = Field(min_length=1, max_length=32000)
    answer: str = Field(min_length=1, max_length=100_000)
    model: str | None = Field(default=None, max_length=200)


@router.post("/chats/{chat_id}/append-exchange")
async def append_exchange(chat_id: str, payload: AppendExchangeIn,
                          db: AsyncSession = Depends(get_db),
                          current_user=Depends(get_current_user)):
    """Keep a side/multi exchange in the chat as a normal user+assistant
    pair, marked in generation_json as kept from a side panel."""
    # FIX20-BACKEND: blank pairs were saved into history, where
    # they later ride into model context as empty turns.
    if not payload.question.strip() or not payload.answer.strip():
        raise HTTPException(
            status_code=422,
            detail="Both the question and the answer need text "
                   "to keep them in this chat.")
    chat = await _visible_chat(db, chat_id, current_user.id)
    _require_unlocked(chat)
    now = datetime.now(UTC)
    user_msg = Message(chat_id=chat.id, role="user", content=payload.question,
                       model=payload.model, created_at=now)
    assistant_msg = Message(
        chat_id=chat.id, role="assistant", content=payload.answer,
        model=payload.model, created_at=now + timedelta(milliseconds=1),
        generation_json=json.dumps({"kept_from": "side-panel"}))
    db.add_all([user_msg, assistant_msg])
    chat.updated_at = now
    await db.commit()
    return {"user_message_id": user_msg.id,
            "assistant_message_id": assistant_msg.id}


# ---------------------------------------------------------------- code run
class CodeRunIn(BaseModel):
    # FIX44-B: an unknown field was silently ignored
    # (a typo'd field looked like it worked) — plain 422.
    model_config = ConfigDict(extra="forbid")
    language: str = Field(default="python", max_length=32)
    code: str = Field(min_length=1, max_length=20000)
    engine: str | None = Field(default=None, max_length=20)


@router.get("/chat/code-execution/admin")
async def code_execution_admin(current_user=Depends(get_current_user)):
    """Code-execution admin (P8-MISC-1 C28): Run enable, engine
    (sandbox|jupyter), timeout, Jupyter auth state. Operator
    settings; the Jupyter token is never returned. Pyodide is not
    bundled — the sandbox covers in-app Python."""
    return {
        "enabled": bool(settings.CODE_EXECUTION_ENABLED),
        "engine": settings.CODE_EXECUTION_ENGINE,
        "engines": [
            {"id": "sandbox", "label": "Sangam sandbox",
             "available": True,
             "note": ("Restricted Python in a separate process: no "
                      "filesystem, network or tools. Not a container "
                      "or OS sandbox.")},
            {"id": "jupyter", "label": "Jupyter server (yours)",
             "available": bool(settings.JUPYTER_BASE_URL),
             "note": ("Runs with your Jupyter server's full "
                      "privileges — not Sangam's sandbox."
                      if settings.JUPYTER_BASE_URL else
                      # P51B10-B: env-var names are not a next
                      # step a customer can take.
                      "Add your Jupyter server in Settings to "
                      "enable it.")},
            {"id": "pyodide", "label": "Pyodide (in-browser)",
             "available": False,
             "note": "Not bundled; the sandbox engine covers Python."},
        ],
        "timeout_s": settings.CODE_EXECUTION_TIMEOUT_S,
        "jupyter_configured": bool(settings.JUPYTER_BASE_URL),
        "jupyter_token_set": bool(settings.JUPYTER_TOKEN),
    }


def _repl_echo_transform(code: str) -> str:
    """P51B21-H: show a trailing bare expression's value, REPL-style.

    Small models answer "print(6*7) exactly" with a bare ``6*7``
    block; Run then showed "(no output)" and the customer saw a
    broken feature (E2E J07, 3/3 runs). The Jupyter engine already
    echoes the last expression; the sandbox now matches: a final
    non-constant expression statement is assigned to ``result``,
    which the panel already renders as "Result: …". Anything else
    (prints, assignments, a trailing string) runs unchanged.
    """
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code
    if not tree.body:
        return code
    last = tree.body[-1]
    if not isinstance(last, ast.Expr) \
            or isinstance(last.value, ast.Constant):
        return code
    segment = ast.get_source_segment(code, last)
    if not segment:
        return code
    lines = code.splitlines()
    head = "\n".join(lines[:last.lineno - 1])
    tail = "\n".join(lines[last.end_lineno:])
    indent = " " * last.col_offset
    rewritten = f"{indent}result = ({segment.strip()})"
    return "\n".join(part for part in (head, rewritten, tail) if part)


@router.post("/chat/code-run")
async def run_code_block(payload: CodeRunIn,
                         current_user=Depends(get_current_user)):
    """Run a Python code block. Engine: admin setting, overridable
    per request (sandbox|jupyter). Sandbox = programmatic sandbox,
    zero approved tools. Jupyter = the user's configured server
    (full privileges there, stated in admin). Disabled = 404."""
    if not settings.CODE_EXECUTION_ENABLED:
        raise HTTPException(
            status_code=404,
            detail="Code execution is disabled by the operator "
                   "(CODE_EXECUTION_ENABLED=false).")
    # FIX41-F: models label blocks python3/py3 too — same Python.
    # P51B6-B: models label blocks "Python 3" / "python3.11" —
    # same Python, refused as a foreign language.
    if not re.fullmatch(
            r"(?:python\s*3(?:\.\d+)?|python|py3?(?:\.\d+)?)?",
            payload.language.strip().lower()):
        raise HTTPException(
            status_code=422,
            detail=(f"This Run button runs Python only, not "
                    f"{payload.language}. Copy the code to run it "
                    "in that language's own tool."))
    engine = (payload.engine or settings.CODE_EXECUTION_ENGINE or "sandbox").lower()
    timeout = max(1, min(int(settings.CODE_EXECUTION_TIMEOUT_S or 10), 120))
    if engine == "jupyter":
        from ..jupyter_engine import JupyterError, run_jupyter
        try:
            result = await run_jupyter(payload.code, timeout_s=timeout)
        except JupyterError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return {**result, "engine": "jupyter"}
    if engine != "sandbox":
        raise HTTPException(
            status_code=422,
            detail=f"Unknown code engine {engine!r}. Use sandbox or jupyter.")
    from ..programmatic_tools import (
        ProgrammaticError, plain_code_run_problem, run_programmatic)
    # FIX41-B: syntax-check before Run and explain plainly — a
    # truncated small-model file or a pygame/class/input program
    # gets what is wrong + the next step, not a bare sandbox error.
    problem = plain_code_run_problem(payload.code)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    try:
        result = await run_programmatic(
            _repl_echo_transform(payload.code), [],
                                        owner_id=current_user.id,
                                        timeout=timeout)
    except ProgrammaticError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"ok": bool(result.get("ok")), "output": result.get("output") or "",
            "result": result.get("result"), "error": result.get("error"),
            "duration_ms": result.get("duration_ms"), "engine": "sandbox"}


# ------------------------------------------------------------ folder export
def _folder_zip(chats, by_chat) -> bytes:
    """Render + deflate the folder archive (CPU work, threadpool)."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for chat_id, title, model, created_at in chats:
            pairs = by_chat.get(chat_id, [])
            safe = "".join(c if c.isalnum() or c in "-_" else "-"
                           for c in (title or "chat"))[:60].strip("-_") or "chat"
            stem = f"{safe}-{chat_id}"
            created = created_at.isoformat() if created_at else ""
            archive.writestr(f"{stem}.txt",
                             render_chat_text(title, model, created, pairs))
            md = [f"# {title or 'Chat'}", ""]
            for role, content in pairs:
                md += [f"## {'**You**' if role == 'user' else '**Assistant**'}",
                       "", content, ""]
            archive.writestr(f"{stem}.md", "\n".join(md).rstrip() + "\n")
    return buffer.getvalue()


@router.get("/chat/export-folder")
async def export_folder(group_name: str = Query(min_length=1, max_length=80),
                        db: AsyncSession = Depends(get_db),
                        current_user=Depends(get_current_user)):
    """Export every visible chat in a folder (group) as a zip of
    Markdown + plain-text transcripts."""
    # FIX9-SPEED: narrow columns (was full Chat/Message entities,
    # every message column for up to 500 chats) and the render +
    # deflate runs in a threadpool (was on the event loop, stalling
    # chat and phone polls for the whole archive build).
    chats = (await db.execute(select(
        Chat.id, Chat.title, Chat.model, Chat.created_at).where(
        Chat.group_name == group_name, visible_chat_scope(current_user.id))
        .order_by(Chat.updated_at.desc()).limit(500))).all()
    if not chats:
        raise HTTPException(status_code=404, detail="No chats in that folder.")
    # P9-BACKEND: one messages query for the whole folder (was one
    # per chat, up to 500).
    by_chat: dict[str, list] = {}
    for chat_id, role, content in (await db.execute(
            select(Message.chat_id, Message.role, Message.content).where(
                Message.chat_id.in_([c[0] for c in chats]),
                Message.role.in_(("user", "assistant")))
            .order_by(Message.created_at, Message.id))).all():
        by_chat.setdefault(chat_id, []).append((role, content or ""))
    body = await asyncio.to_thread(
        _folder_zip, [tuple(c) for c in chats], by_chat)
    safe_folder = "".join(c if c.isalnum() or c in "-_" else "-"
                          for c in group_name)[:60].strip("-_") or "folder"
    return Response(body, media_type="application/zip", headers={
        "Content-Disposition": content_disposition(f"sangam-{safe_folder}.zip"),
        "Cache-Control": "no-store"})


# ------------------------------------------------------------------- avatar
def _avatar_dir():
    path = settings.UPLOAD_DIR / "avatars"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _avatar_file(user_id: str):
    for ext in ("png", "jpg", "gif", "webp"):
        candidate = _avatar_dir() / f"{user_id}.{ext}"
        if candidate.is_file():
            return candidate
    return None


async def _set_avatar_marker(db: AsyncSession, user_id: str, value: str) -> None:
    from ..settings_blob import settings_write_lock

    async with settings_write_lock(user_id):
        pref = await db.get(UserPreference, user_id)
        if pref is None:
            pref = UserPreference(user_id=user_id)
            db.add(pref)
        from ..settings_blob import SettingsBlobCorrupt, parse_settings_blob

        # Fail closed on a corrupt blob instead of wiping all settings
        # to set one marker (P9-STRESS).
        try:
            blob = parse_settings_blob(pref.settings_json, for_write=True)
        except SettingsBlobCorrupt as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from None
        blob["profileAvatar"] = value
        pref.settings_json = json.dumps(blob)
        await db.commit()
@router.post("/user/profile/avatar")
async def upload_avatar(file: UploadFile = File(...),
                        db: AsyncSession = Depends(get_db),
                        current_user=Depends(get_current_user)):
    """Upload an avatar photo. Magic-byte validated (PNG/JPEG/GIF/WebP,
    no SVG), 2 MB cap, stored outside the settings blob; the profile
    marker becomes "photo"."""
    data = await file.read(AVATAR_MAX_BYTES + 1)
    validated = validate_avatar(data)
    if validated is None:
        raise HTTPException(
            status_code=422,
            detail="Choose a PNG, JPEG, GIF or WebP photo up to 2 MB.")
    ext, _media = validated
    # P19-PERF: write the new photo atomically first, then remove a
    # differently-extensioned old one — the old order deleted the
    # existing photo before writing, so a disk-full left no avatar.
    existing = _avatar_file(current_user.id)
    target = _avatar_dir() / f"{current_user.id}.{ext}"
    # FIX10-PERF: fsync'd write off the event loop.
    await asyncio.to_thread(atomic_write_bytes, target, data)
    if existing is not None and existing != target:
        existing.unlink(missing_ok=True)
    await _set_avatar_marker(db, current_user.id, "photo")
    return {"profileAvatar": "photo"}


@router.get("/user/profile/avatar")
async def get_avatar(current_user=Depends(get_current_user)):
    path = _avatar_file(current_user.id)
    if path is None:
        raise HTTPException(status_code=404, detail="No avatar photo.")
    media = {"png": "image/png", "jpg": "image/jpeg",
             "gif": "image/gif", "webp": "image/webp"}[path.suffix[1:]]
    # FIX10-PERF: FileResponse streams from a threadpool; the old
    # read_bytes loaded up to 2 MB on the event loop on every
    # profile render (no-store, so it is fetched often).
    return FileResponse(path, media_type=media,
                        headers={"Cache-Control": "private, no-store",
                                 "X-Content-Type-Options": "nosniff"})


@router.delete("/user/profile/avatar")
async def delete_avatar(db: AsyncSession = Depends(get_db),
                        current_user=Depends(get_current_user)):
    path = _avatar_file(current_user.id)
    if path is not None:
        path.unlink(missing_ok=True)
    await _set_avatar_marker(db, current_user.id, "")
    return {"profileAvatar": ""}


# ------------------------------------------------- P8-CHAT-2 remainder
@router.get("/chats/{chat_id}/overview")
async def chat_overview(chat_id: str, db: AsyncSession = Depends(get_db),
                        current_user=Depends(get_current_user)):
    """Conversation overview map: one card per message plus branch
    parent/children so the user can jump or switch branches."""
    from ..chat_remainder import excerpt

    # FIX21-SPEED: light columns + SQL JSON counts. Before, every
    # message row was hydrated whole (content, generation versions
    # with full old replies, citations/tool/artifacts blobs) and
    # each blob JSON-parsed in Python for a count and two flags —
    # 500 long messages cost seconds on the event loop. The
    # excerpt reads a 4,000-char prefix: if that already collapses
    # past 160 chars the card is exact; the rare message that is
    # almost all whitespace past the prefix is fetched whole.
    chat = (await db.execute(select(
        Chat.id, Chat.title, Chat.model, Chat.locked, Chat.summary,
        Chat.key_topics, Chat.parent_chat_id,
        Chat.forked_from_message_id).where(
        Chat.id == chat_id,
        visible_chat_scope(current_user.id)))).first()
    if chat is None:
        raise HTTPException(status_code=404, detail="Chat not found")

    def _list_count(column: str):
        # Nested CASE: AND/OR do not guarantee short-circuit, and
        # json_type() raises on malformed JSON.
        return literal_column(
            f"CASE WHEN json_valid(messages.{column}) THEN "
            f"CASE WHEN json_type(messages.{column}) = 'array' "
            f"THEN json_array_length(messages.{column}) ELSE 0 END "
            "ELSE 0 END")

    generation = "messages.generation_json"
    favourite = literal_column(
        f"CASE WHEN coalesce(json_valid({generation}), 0) = 0 THEN 0 "
        f"WHEN json_type({generation}) <> 'object' THEN 0 "
        f"WHEN json_type({generation}, '$.favourite') IS NULL "
        f"OR json_type({generation}, '$.favourite') "
        "IN ('false', 'null') THEN 0 "
        f"WHEN json_type({generation}, '$.favourite') "
        "IN ('array', 'object') THEN CASE WHEN (SELECT count(*) "
        f"FROM json_each({generation}, '$.favourite')) > 0 "
        "THEN 1 ELSE 0 END "
        f"WHEN json_type({generation}, '$.favourite') = 'text' "
        f"THEN CASE WHEN length(json_extract({generation}, "
        "'$.favourite')) > 0 THEN 1 ELSE 0 END "
        f"ELSE CASE WHEN json_extract({generation}, "
        "'$.favourite') != 0 THEN 1 ELSE 0 END END")
    versions = literal_column(
        f"CASE WHEN coalesce(json_valid({generation}), 0) = 0 THEN 0 "
        f"WHEN json_type({generation}) <> 'object' THEN 0 "
        f"WHEN json_type({generation}, '$.versions') "
        "IN ('array', 'object') THEN (SELECT count(*) "
        f"FROM json_each({generation}, '$.versions')) "
        f"WHEN json_type({generation}, '$.versions') = 'text' "
        f"THEN length(json_extract({generation}, '$.versions')) "
        "ELSE 0 END")
    rows = (await db.execute(
        select(
            Message.id, Message.role,
            func.substr(Message.content, 1, 4000).label("prefix"),
            func.length(Message.content).label("content_len"),
            Message.model, Message.feedback,
            favourite.label("favourite"), versions.label("versions"),
            _list_count("citations_json").label("citations"),
            _list_count("tool_calls_json").label("tool_calls"),
            _list_count("artifacts_json").label("artifacts"),
            literal_column("messages.media_json IS NOT NULL "
                 "AND messages.media_json <> ''").label("has_media"),
            Message.created_at,
        ).where(Message.chat_id == chat.id)
        .order_by(Message.created_at, Message.id))).all()
    excerpts = [excerpt(row.prefix or "") for row in rows]
    need_full = [row.id for row, card in zip(rows, excerpts, strict=True)
                 if (row.content_len or 0) > 4000
                 and not card.endswith("…")]
    if need_full:
        full = dict((await db.execute(select(
            Message.id, Message.content).where(
            Message.id.in_(need_full)))).all())
        excerpts = [
            excerpt(full[row.id]) if row.id in full else card
            for row, card in zip(rows, excerpts, strict=True)]
    children = (await db.execute(select(
        Chat.id, Chat.title, Chat.forked_from_message_id).where(
        Chat.parent_chat_id == chat.id,
        visible_chat_scope(current_user.id))
        .order_by(Chat.created_at).limit(50))).all()
    parent = None
    if chat.parent_chat_id:
        prow = (await db.execute(select(Chat.id, Chat.title).where(
            Chat.id == chat.parent_chat_id,
            visible_chat_scope(current_user.id)))).first()
        if prow is not None:
            parent = {"id": prow.id, "title": prow.title}
    return {
        "chat_id": chat.id, "title": chat.title, "model": chat.model,
        "locked": bool(chat.locked),
        "summary": chat.summary, "key_topics": chat.key_topics,
        "parent": parent,
        "forked_from_message_id": chat.forked_from_message_id,
        "branches": [{"id": c.id, "title": c.title,
                      "forked_from_message_id": c.forked_from_message_id}
                     for c in children],
        "cards": [{
            "index": i,
            "message_id": row.id,
            "role": row.role,
            "excerpt": card,
            "model": row.model,
            "favourite": bool(row.favourite),
            "feedback": row.feedback,
            "versions": int(row.versions or 0),
            "citations": int(row.citations or 0),
            "tool_calls": int(row.tool_calls or 0),
            "artifacts": int(row.artifacts or 0),
            "has_media": bool(row.has_media),
            "created_at": row.created_at.isoformat()
            if row.created_at else None,
        } for i, (row, card) in enumerate(zip(rows, excerpts, strict=True))],
    }


class LockIn(BaseModel):
    locked: StrictBool  # FIX50-B


@router.post("/chats/{chat_id}/lock")
async def set_chat_lock(chat_id: str, payload: LockIn,
                        db: AsyncSession = Depends(get_db),
                        current_user=Depends(get_current_user)):
    """Lock (read-only) or unlock a chat. Unlocking is always allowed."""
    chat = await _visible_chat(db, chat_id, current_user.id)
    chat.locked = payload.locked
    await db.commit()
    return {"chat_id": chat.id, "locked": bool(chat.locked)}


class FavouriteIn(BaseModel):
    favourite: StrictBool  # FIX50-B


@router.post("/chats/{chat_id}/messages/{message_id}/favourite")
async def set_message_favourite(chat_id: str, message_id: str,
                                payload: FavouriteIn,
                                db: AsyncSession = Depends(get_db),
                                current_user=Depends(get_current_user)):
    chat = await _visible_chat(db, chat_id, current_user.id)
    _require_unlocked(chat)
    message = await db.get(Message, message_id)
    if message is None or message.chat_id != chat.id:
        raise HTTPException(status_code=404, detail="Message not found")
    generation = parse_generation(message.generation_json)
    generation["favourite"] = payload.favourite
    await _write_message(db, chat, message, content=None,
                         generation=generation)
    return {"message_id": message.id, "favourite": payload.favourite}


class RewriteIn(BaseModel):
    style: str = Field(min_length=1, max_length=32)
    model: str | None = Field(default=None, max_length=200)


@router.post("/chats/{chat_id}/messages/{message_id}/rewrite")
async def rewrite_message(chat_id: str, message_id: str, payload: RewriteIn,
                          db: AsyncSession = Depends(get_db),
                          current_user=Depends(get_current_user)):
    """Response control: shorter/longer/simpler/casual/professional.
    The previous text stays as a version — never silently destroyed."""
    from ..chat_remainder import REWRITE_STYLES

    instruction = REWRITE_STYLES.get(payload.style.strip().lower())
    if instruction is None:
        raise HTTPException(
            status_code=422,
            detail="That rewrite style is not supported. Choose how the reply should change.")  # P51B67-B
    chat = await _visible_chat(db, chat_id, current_user.id)
    _require_unlocked(chat)
    message = await _assistant_message(db, chat, message_id)
    model_id = _resolve(payload.model, chat)
    try:
        answer = await _collect_completion(model_id, [
            {"role": "system", "content":
             "You rewrite one reply. Return only the rewritten reply, "
             "with no preamble or explanation."},
            {"role": "user", "content":
             f"{instruction}\n\n---\n{message.content or ''}"},
        ], db, current_user.id)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=502,
            detail=f"The model did not answer: "
                   f"{_plain_model_error(exc)}") from exc
    if not answer:
        raise HTTPException(status_code=502,
                            detail="The model returned an empty rewrite.")
    generation = push_version(parse_generation(message.generation_json),
                              content=message.content or "",
                              model=message.model,
                              reason=f"rewrite:{payload.style}")
    await _write_message(db, chat, message, content=answer,
                         generation=generation, model=model_id)
    return _message_out(message)


class DraftsIn(BaseModel):
    count: int = Field(default=3, ge=2, le=3)
    model: str | None = Field(default=None, max_length=200)


@router.post("/chats/{chat_id}/messages/{message_id}/drafts")
async def message_drafts(chat_id: str, message_id: str, payload: DraftsIn,
                         db: AsyncSession = Depends(get_db),
                         current_user=Depends(get_current_user)):
    """Multiple drafts of a reply to pick from. Nothing is saved;
    applying a draft goes through the version-preserving edit."""
    chat = await _visible_chat(db, chat_id, current_user.id)
    message = await _assistant_message(db, chat, message_id)
    model_id = _resolve(payload.model, chat)
    # FIX20-BACKEND: only the newest 13 rows can matter (12 of
    # context + the target); loading the whole chat made drafts
    # slower and heavier the longer the chat grew.
    messages = list(await db.scalars(
        select(Message).where(Message.chat_id == chat.id)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(13)))
    messages.reverse()
    prior = [m for m in messages if m.id != message.id]
    context = [{"role": m.role, "content": (m.content or "")[:4000]}
               for m in prior[-12:] if m.role in ("user", "assistant")]
    if not context or context[-1]["role"] != "user":
        context.append({"role": "user",
                        "content": "Write the reply again, differently."})

    async def draft(n: int) -> dict:
        try:
            answer = await _collect_own_session(model_id, [
                {"role": "system", "content":
                 f"Write draft {n + 1} of the reply: a genuinely "
                 "different take, same facts. Return only the reply."},
                *context], current_user.id)
            return {"draft": answer,
                    "error": None if answer else "Empty draft."}
        except Exception as exc:  # noqa: BLE001 — per-draft failure
            return {"draft": "", "error": _plain_model_error(exc)}

    results = await asyncio.gather(
        *(draft(i) for i in range(payload.count)))
    return {"drafts": results, "model": model_id, "saved": False}


class MessagePairIn(BaseModel):
    user_content: str = Field(min_length=1, max_length=32000)
    assistant_content: str = Field(min_length=1, max_length=100_000)


@router.post("/chats/{chat_id}/message-pair", status_code=201)
async def add_message_pair(chat_id: str, payload: MessagePairIn,
                           db: AsyncSession = Depends(get_db),
                           current_user=Depends(get_current_user)):
    """Generate message pair: a manual placeholder exchange, labelled
    model="manual" so it never masquerades as a model reply."""
    if not payload.user_content.strip() \
            or not payload.assistant_content.strip():
        raise HTTPException(
            status_code=422,
            detail="Both messages need text.")
    chat = await _visible_chat(db, chat_id, current_user.id)
    _require_unlocked(chat)
    now = datetime.now(UTC)
    user_msg = Message(chat_id=chat.id, role="user",
                       content=payload.user_content, created_at=now)
    assistant_msg = Message(
        chat_id=chat.id, role="assistant",
        content=payload.assistant_content, model="manual",
        created_at=now + timedelta(milliseconds=1),
        generation_json=json.dumps({"manual_pair": True}))
    db.add_all([user_msg, assistant_msg])
    chat.updated_at = now
    await db.commit()
    return {"user_message_id": user_msg.id,
            "assistant_message_id": assistant_msg.id}


class BackgroundCommandIn(BaseModel):
    command: str = Field(min_length=1, max_length=2000)
    confirm_ask: StrictBool = False  # FIX45-B
    resume_with_model: StrictBool = False  # FIX48-B
    model: str | None = Field(default=None, max_length=200)


@router.post("/chats/{chat_id}/background-command", status_code=202)
async def start_background_command_route(
        chat_id: str, payload: BackgroundCommandIn,
        db: AsyncSession = Depends(get_db),
        current_user=Depends(get_current_user)):
    """Run a user-typed command in the background; the result returns
    to this chat. Approval tiers: allow runs, ask needs confirm_ask
    after seeing the reason (409), block never runs (403). The model
    resumes only when resume_with_model was chosen up front."""
    from ..chat_remainder import job_out, start_background_command
    from ..run_guardrails import classify_shell_command

    chat = await _visible_chat(db, chat_id, current_user.id)
    _require_unlocked(chat)
    command = payload.command.strip()
    if not command:
        raise HTTPException(status_code=422, detail="Type a command first.")
    verdict = classify_shell_command(command)
    if verdict.tier == "block":
        raise HTTPException(status_code=403, detail={
            "tier": "block", "rule_id": verdict.rule_id,
            "reason": verdict.reason,
            "recovery_hint": verdict.recovery_hint})
    if verdict.tier == "ask" and not payload.confirm_ask:
        raise HTTPException(status_code=409, detail={
            "tier": "ask", "rule_id": verdict.rule_id,
            "reason": verdict.reason,
            "recovery_hint": verdict.recovery_hint,
            "message": "This needs your explicit confirmation."})
    resume_model = _resolve(payload.model, chat) \
        if payload.resume_with_model else None
    job = start_background_command(
        chat_id=chat.id, user_id=current_user.id, command=command,
        tier=verdict.tier, resume_model=resume_model)
    return job_out(job)


@router.get("/chats/{chat_id}/background-command/{job_id}")
async def background_command_status(
        chat_id: str, job_id: str, request: Request = None,
        db: AsyncSession = Depends(get_db),
        current_user=Depends(get_current_user)):
    from ..chat_remainder import get_job, job_out

    chat = await _visible_chat(db, chat_id, current_user.id)
    job = get_job(job_id, chat.id, current_user.id)
    if job is None:
        raise HTTPException(status_code=404,
                            detail="Background command not found")
    # FIX50-D: 1.5 s poll; an unchanged running answer is
    # 304/0 B, any status/error change ships whole at once.
    return conditional_json(request, job_out(job))
