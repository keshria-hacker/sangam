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
from typing import Any

from fastapi import Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, StrictBool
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


async def _settings(db: AsyncSession, user_id: str,
                    *, for_write: bool = False) -> dict:
    from ..settings_blob import SettingsBlobCorrupt, parse_settings_blob

    pref = await db.get(UserPreference, user_id)
    try:
        return parse_settings_blob(
            pref.settings_json if pref else None, for_write=for_write)
    except SettingsBlobCorrupt as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None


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
    force: StrictBool = False  # FIX50-B regenerate even if a custom title exists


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
    try:
        await db.commit()
    except Exception as exc:  # noqa: BLE001 — narrowed below
        # FIX49-E: deleting the chat while the title model was
        # still answering made this commit raise StaleDataError
        # (500 + Traceback). The chat is simply gone: plain 404.
        from sqlalchemy.orm.exc import StaleDataError
        if not isinstance(exc, StaleDataError):
            raise
        await db.rollback()
        raise HTTPException(status_code=404,
                            detail="Chat not found") from exc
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
            template = str(blob.get("autocompletePrompt") or "").strip()
            prompt = (template.replace("{{DRAFT}}", draft[-1500:])
                      if template else
                      "Continue this draft message the user is typing. Reply "
                      "with ONLY the continuation (max 25 words), no quotes, "
                      f"no preamble:\n\n{draft[-1500:]}")
            text = await _collect_completion(
                model_id,
                [{"role": "user", "content": prompt}],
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
    from ..settings_blob import settings_write_lock

    async with settings_write_lock(current_user.id):
        blob = await _settings(db, current_user.id, for_write=True)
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


# ------------------------------------------------- P8-PREF-1 personalization
from datetime import UTC, datetime  # noqa: E402


from ..personalization import (  # noqa: E402
    IMPORTABLE_SETTING_KEYS,
    IMPORTABLE_SETTING_LABELS,
    LABEL_KEYS,
    parse_folder_defaults,
    parse_label_overrides,
    parse_user_variables,
    sanitize_custom_css,
    scrub_settings_for_export,
    substitute_variables,
    validate_imported_setting,
)
from ..schema_migration import validate_settings  # noqa: E402


def _personalization_view(blob: dict) -> dict:
    css, removed = sanitize_custom_css(str(blob.get("customCss") or ""))
    return {
        "variables": parse_user_variables(blob.get("userVariables")),
        "label_overrides": parse_label_overrides(blob.get("labelOverrides")),
        "label_keys": list(LABEL_KEYS),
        "folder_defaults": parse_folder_defaults(blob.get("folderDefaults")),
        "custom_css": css, "custom_css_removed": removed,
        "custom_css_enabled": blob.get("customCssEnabled") is True,
        "follow_up_prompt": str(blob.get("followUpPrompt") or ""),
        "autocomplete_prompt": str(blob.get("autocompletePrompt") or ""),
        "web_search_provider": str(blob.get("webSearchProvider") or "auto"),
        "browser_voice_input": blob.get("browserVoiceInput") is True,
        "browser_voice_output": blob.get("browserVoiceOutput") is True,
        "geolocation_enabled": blob.get("geolocationEnabled") is True,
        "home_location": str(blob.get("homeLocation") or ""),
        "default_image_model": str(blob.get("defaultImageModel") or ""),
    }


@router.get("/user/personalization")
async def get_personalization(db: AsyncSession = Depends(get_db),
                              current_user=Depends(get_current_user)):
    return _personalization_view(await _settings(db, current_user.id))


class PersonalizationIn(BaseModel):
    variables: dict | None = None
    label_overrides: dict | None = None
    folder_defaults: dict | None = None
    custom_css: str | None = Field(default=None, max_length=20000)
    custom_css_enabled: StrictBool | None = None  # FIX48-B
    follow_up_prompt: str | None = Field(default=None, max_length=2000)
    autocomplete_prompt: str | None = Field(default=None, max_length=2000)
    web_search_provider: str | None = Field(default=None, max_length=32)
    browser_voice_input: StrictBool | None = None  # FIX48-B
    browser_voice_output: StrictBool | None = None  # FIX48-B
    geolocation_enabled: StrictBool | None = None  # FIX48-B
    home_location: str | None = Field(default=None, max_length=120)
    default_image_model: str | None = Field(default=None, max_length=200)


@router.put("/user/personalization")
async def put_personalization(payload: PersonalizationIn, request: Request,
                              db: AsyncSession = Depends(get_db),
                              current_user=Depends(get_current_user)):
    # FIX13-SEC: custom CSS executes in the owner's browser; a PAT
    # must not plant or enable it (the settings-blob guard's twin).
    # FIX24-SEC: the same twin covers the prompt-shaped fields
    # (persistent instruction injection), geolocation/home
    # location, voice input and the web-search provider — all
    # session-only in the settings blob, so this route must not
    # be the side door.
    from ..account_security import request_is_pat

    # RAS-A: a paired phone is not the owner session here
    # either — the settings-blob sensitive-keys guard already
    # treats it so; this route only checked for a PAT.
    _is_paired = getattr(getattr(request, "state", None),
                         "auth_kind", None) == "paired_device"
    if (request_is_pat(request) or _is_paired) and any(
            getattr(payload, field) is not None for field in (
                "custom_css", "custom_css_enabled",
                "follow_up_prompt", "autocomplete_prompt",
                "web_search_provider", "browser_voice_input",
                "geolocation_enabled", "home_location",
                # FIX27-SEC: variables/folder defaults are
                # substituted into the owner's prompts and the
                # default image model is spend routing — the
                # settings-blob guard's twin for these fields.
                "variables", "folder_defaults",
                "default_image_model",
                # FIX28-SEC: voice output is voiceAutoSpeak's
                # twin (Jarvis speaks aloud); input was already
                # session-only here, output was not.
                "browser_voice_output",
                # FIX29-SEC: label overrides rename Send/Settings
                # in the owner's UI — the settings-blob guard's
                # twin; this was the route's only unguarded field.
                "label_overrides")):
        raise HTTPException(
            status_code=403,
            detail="An API token cannot change custom CSS, "
                   "prompts, location or search/voice settings — "
                   "the owner must change them in a signed-in "
                   "session.")
    from ..settings_blob import settings_write_lock

    async with settings_write_lock(current_user.id):
        """Validated, owner-scoped; CSS is sanitized before it is stored
        and the response names anything removed — never silently."""
        blob = await _settings(db, current_user.id, for_write=True)
        removed: list[str] = []
        if payload.variables is not None:
            blob["userVariables"] = json.dumps(parse_user_variables(payload.variables))
        if payload.label_overrides is not None:
            blob["labelOverrides"] = json.dumps(parse_label_overrides(payload.label_overrides))
        if payload.folder_defaults is not None:
            blob["folderDefaults"] = json.dumps(parse_folder_defaults(payload.folder_defaults))
        if payload.custom_css is not None:
            blob["customCss"], removed = sanitize_custom_css(payload.custom_css)
        for field, key in (("custom_css_enabled", "customCssEnabled"),
                           ("browser_voice_input", "browserVoiceInput"),
                           ("browser_voice_output", "browserVoiceOutput"),
                           ("geolocation_enabled", "geolocationEnabled")):
            value = getattr(payload, field)
            if value is not None:
                blob[key] = bool(value)
        for field, key in (("follow_up_prompt", "followUpPrompt"),
                           ("autocomplete_prompt", "autocompletePrompt"),
                           ("home_location", "homeLocation"),
                           ("default_image_model", "defaultImageModel")):
            value = getattr(payload, field)
            if value is not None:
                blob[key] = value.strip()
        if payload.web_search_provider is not None:
            choice = payload.web_search_provider.strip().lower()
            if choice not in ("auto", "duckduckgo", "tavily", "brave", "searxng"):
                raise HTTPException(status_code=422, detail="Unknown search provider")
            blob["webSearchProvider"] = choice
        errors = validate_settings(blob)
        if errors:
            raise HTTPException(status_code=422,
                                detail=(f"Invalid settings for: {', '.join(errors)} — "
                                "those values are not allowed, so nothing was saved. "
                                "Pick a value from the list in Settings and try again."))
        await _save_settings(db, current_user.id, blob)
        return {**_personalization_view(blob), "css_removed": removed}
class PreviewIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


@router.post("/user/personalization/preview")
async def preview_personalization(payload: PreviewIn,
                                  db: AsyncSession = Depends(get_db),
                                  current_user=Depends(get_current_user)):
    blob = await _settings(db, current_user.id)
    rendered, missing = substitute_variables(payload.text, blob)
    return {"rendered": rendered, "missing": missing}


@router.get("/user/data-export")
async def export_my_data(db: AsyncSession = Depends(get_db),
                         current_user=Depends(get_current_user)):
    """Owner-scoped download: own settings (secret-like keys scrubbed),
    profile, and own chats+messages. Never the raw database file —
    that would carry other accounts and encrypted provider keys."""
    blob = await _settings(db, current_user.id)
    # P12-STRESS: long histories (10k+ chats/messages) used to load
    # every message into memory with one query per chat. Chat metadata
    # is listed once; messages stream from ONE joined query and the
    # JSON body is emitted in chunks, same shape as before.
    chats = list(await db.execute(select(
        Chat.id, Chat.title, Chat.model, Chat.group_name).where(
        Chat.owner_id == current_user.id).order_by(Chat.created_at, Chat.id)))
    head = {
        "format": "sangam-my-data", "version": 1,
        "exported_at": datetime.now(UTC).isoformat(),
        "username": current_user.username,
        "settings": scrub_settings_for_export(blob),
    }
    note = ("Provider keys and passwords are never included. "
            "Import restores settings/personalization; chats import "
            "through the chat import route.")
    rows = await db.stream(select(
        Message.chat_id, Message.role, Message.content, Message.created_at,
    ).join(Chat, Chat.id == Message.chat_id).where(
        Chat.owner_id == current_user.id,
    ).order_by(Chat.created_at, Chat.id, Message.created_at, Message.id,
               ).execution_options(yield_per=200))

    async def body():
        chunk = bytearray(
            (json.dumps(head, ensure_ascii=False)[:-1] + ',"chats":['
             ).encode("utf-8"))
        pending = iter(chats)
        current = next(pending, None)
        open_chat = False
        first_message = True

        def open_next(chat_row):
            meta = {"id": chat_row.id, "title": chat_row.title,
                    "model": chat_row.model,
                    "group_name": chat_row.group_name}
            return (json.dumps(meta, ensure_ascii=False)[:-1]
                    + ',"messages":[').encode("utf-8")

        async for row in rows:
            while current is not None and current.id != row.chat_id:
                if open_chat:
                    chunk.extend(b"]},")
                    open_chat = False
                else:
                    chunk.extend(open_next(current))
                    chunk.extend(b"]},")
                current = next(pending, None)
            if current is None:
                break
            if not open_chat:
                chunk.extend(open_next(current))
                open_chat = True
                first_message = True
            if not first_message:
                chunk.extend(b",")
            first_message = False
            chunk.extend(json.dumps(
                {"role": row.role, "content": row.content,
                 "created_at": str(row.created_at)},
                ensure_ascii=False).encode("utf-8"))
            if len(chunk) >= 64 * 1024:
                yield bytes(chunk)
                chunk.clear()
        while current is not None:
            if open_chat:
                chunk.extend(b"]},")
                open_chat = False
            else:
                chunk.extend(open_next(current))
                chunk.extend(b"]},")
            current = next(pending, None)
        if chunk.endswith(b","):
            del chunk[-1:]
        chunk.extend(b'],"note":')
        chunk.extend(json.dumps(note).encode("utf-8"))
        chunk.extend(b"}")
        yield bytes(chunk)

    # FIX7-SEC: the owner's whole data export — private, no-store.
    return StreamingResponse(body(), media_type="application/json", headers={
        "Content-Disposition": 'attachment; filename="sangam-my-data.json"',
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff"})


class DataImportIn(BaseModel):
    settings: dict
    # P51B124-A: the whole exported file may be posted back;
    # its format/version are checked here too, not only in
    # the browser — a newer-version or wrong-kind file used
    # to apply its settings anyway through the API.
    format: Any = None
    version: Any = None


@router.post("/user/data-import")
async def import_my_data(payload: DataImportIn,
                         db: AsyncSession = Depends(get_db),
                         current_user=Depends(get_current_user)):
    from ..settings_blob import settings_write_lock

    async with settings_write_lock(current_user.id):
        """Restore allowlisted settings only; anything else is reported,
        not silently applied. CSS is re-sanitized on the way in.

        P51B120-D: validate-first, plain. Everything is checked
        before anything is applied: an empty/unknown-only file
        used to return success with nothing restored, garbage
        JSON-text settings (pinned models, variables…) were
        "applied" over good values and then read back empty, a
        javascript: speech-engine address overwrote a working
        one, and size refusals echoed the raw setting name. A
        refused import now changes nothing and says so plainly."""
        if payload.format is not None \
                and payload.format != "sangam-my-data":
            raise HTTPException(
                status_code=422,
                detail="That file is not a Sangam my-data file. "
                       "Choose the sangam-my-data.json file you "
                       "downloaded here. Nothing was changed.")
        if payload.version is not None and (
                isinstance(payload.version, bool)
                or not isinstance(payload.version, int)
                or payload.version != 1):
            raise HTTPException(
                status_code=422,
                detail="That file was made by a different "
                       "version of Sangam. Update Sangam first, "
                       "then import it. Nothing was changed.")
        # P12-STRESS: importable non-schema keys (accountSystemPrompt,
        # userVariables, pinnedModels...) bypass validate_settings, so
        # an imported file could park megabytes in the settings blob
        # that every settings read then carries. Bound keys + sizes.
        if len(payload.settings) > 200:
            raise HTTPException(
                status_code=422,
                detail="That file has too many settings to restore. "
                       "Choose the sangam-my-data.json file you "
                       "downloaded here. Nothing was changed.")
        total_chars = 0
        for value in payload.settings.values():
            try:
                size = len(json.dumps(value))
            except (ValueError, RecursionError):
                raise HTTPException(
                    status_code=422,
                    detail="That file is damaged or is not a Sangam "
                           "my-data file. Nothing was changed.") from None
            total_chars += size
            if size > 100_000 or total_chars > 500_000:
                raise HTTPException(
                    status_code=422,
                    detail="That file is too large to restore here. "
                           "Choose the sangam-my-data.json file you "
                           "downloaded here. Nothing was changed.")
        candidates = {key: value for key, value in payload.settings.items()
                      if key in IMPORTABLE_SETTING_KEYS}
        # P51B124-A: skipped names never echo back — an unknown
        # key in a hand-edited file could be anything, and the
        # UI only ever showed the count. One plain entry per
        # skipped setting keeps that count honest.
        skipped = ["unknown setting" for key in payload.settings
                   if key not in IMPORTABLE_SETTING_KEYS]
        if not candidates:
            raise HTTPException(
                status_code=422,
                detail="That file has no settings Sangam can restore "
                       "here. Choose the sangam-my-data.json file "
                       "you downloaded here. Nothing was changed.")
        normalized: dict = {}
        bad_labels: list[str] = []
        for key, value in candidates.items():
            ok, clean = validate_imported_setting(key, value)
            if not ok:
                bad_labels.append(IMPORTABLE_SETTING_LABELS.get(key, key))
                continue
            if key == "customCss" and isinstance(clean, str):
                # P51B124-A: CSS that sanitising would change
                # (a loading/running rule, or over the size
                # cap) is not "applied" as an empty/different
                # stylesheet over the owner's good one — it is
                # skipped, the current CSS is kept, and the
                # count says so.
                sanitized, removed = sanitize_custom_css(clean)
                if removed or sanitized != clean.strip():
                    skipped.append(
                        IMPORTABLE_SETTING_LABELS["customCss"])
                    continue
                clean = sanitized
            normalized[key] = clean
        # Schema checks run on the normalized values (a pinned
        # model list in a hand-made file is stored in Sangam's
        # own text form, not refused for its shape alone).
        for key in validate_settings(normalized):
            bad_labels.append(IMPORTABLE_SETTING_LABELS.get(key, key))
        if bad_labels:
            raise HTTPException(
                status_code=422,
                detail=("Some settings in that file could not be "
                        f"restored ({', '.join(sorted(bad_labels))}) "
                        "— the file may be damaged or edited. "
                        "Nothing was changed."))
        if not normalized:
            raise HTTPException(
                status_code=422,
                detail="That file has no settings Sangam can "
                       "restore here. Choose the "
                       "sangam-my-data.json file you downloaded "
                       "here. Nothing was changed.")
        blob = await _settings(db, current_user.id, for_write=True)
        blob.update(normalized)
        await _save_settings(db, current_user.id, blob)
        return {"applied": sorted(normalized), "skipped": skipped,
                "applied_count": len(normalized),
                "skipped_count": len(skipped)}
