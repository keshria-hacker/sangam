"""
api_routes/memory_v2_routes.py — Batch 4: Memory V2.

Routes (mounted under /api by main.py; importing this module registers
the handlers on the shared router AND the graph/transcript tables on
Base.metadata):

  POST   /memory/extract                  LLM fact extraction (on-demand only)
  GET    /memory/entities                 list entities
  GET    /memory/entities/{name}/timeline entity timeline (open + closed)
  POST   /memory/entities/extract         LLM extraction + entity/relation upsert
  POST   /memory/transcripts              store a verbatim message (no cap)
  GET    /memory/transcripts              list transcripts, newest first
  PUT    /memory/{memory_id}              PATCH-style memory update
  POST   /memory/reflect                  synthesize over recalled memories

Honest limits (see also memory/extract_llm.py):
- LLM extraction IS wired into chat: after a streamed reply,
  chat_stream_routes.py runs extract_from_turn_llm_background over
  the turn (heuristic auto-extraction stays the fallback when no
  model is configured). The on-demand endpoints below remain
  available for explicit extraction.
- Reflect / transforms return 503 when no model is configured — never
  a canned fake reflection.
- The entities/extract heuristic fallback extracts Capitalized phrases
  only and says so in the response; it never pretends to be LLM output.
"""
from __future__ import annotations

from typing import Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import get_db
from ..memory import extract_llm
from ..reflection import parse_reflection
from backend.single_call_once import KeyedIn, PreEffectRefusal, run_create_once
from ..memory.retrieval import recall
from ..memory.store import update_memory
from ..memory.graph import (
    MemoryEntity,
    add_relation,
    entity_out,
    entity_timeline,
    list_entities,
    relation_out,
    upsert_entity,
)
from ..memory.transcripts import (
    MemoryTranscript,
    list_transcript_previews,
    save_transcript,
    transcript_out,
)
from .common import router
from .memory_access import require_visible_memory, visible_memory_filters

# Re-exported so api.py's import block (and tests) can reference them.
__all__ = [
    "extract_memory_llm",
    "list_memory_entities",
    "get_entity_timeline",
    "extract_entities",
    "create_transcript",
    "list_transcript_rows",
    "reflect_memories",
    "update_memory_endpoint",
]


async def _resolve_text(
    db: AsyncSession, user_id: str, text: str, transcript_id: str | None
) -> str:
    """Explicit text wins; otherwise load the transcript's full text."""
    if text.strip():
        return text.strip()
    if transcript_id:
        row = await db.get(MemoryTranscript, transcript_id)
        if not row or row.user_id != user_id:
            raise HTTPException(status_code=404, detail="Transcript not found")
        return row.text or ""
    return ""


class ExtractIn(KeyedIn):
    # RAH-E: unknown/misspelt keys refuse plainly
    # instead of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    text: str = ""
    chat_id: str = ""
    transcript_id: str | None = None


async def _run_extraction(  # noqa: PLR0913 — the two endpoints' options
    # (chat threading, entity upsert, heuristic fallback) are the
    # function's whole job; splitting them would re-create the duplication.
    db: AsyncSession, user_id: str, text: str, transcript_id: str | None,
    chat_id: str = "", *, upsert_entities: bool, heuristic_fallback: bool,
) -> dict:
    """One LLM-extraction implementation for both on-demand endpoints
    (REF-11, D-REF-11-A2).

    Resolves the text (explicit text wins, else the transcript's full
    text), calls ``extract_facts_llm`` exactly once, and — when
    ``upsert_entities`` — upserts the returned entities/relations into
    the graph. When no model is configured and ``heuristic_fallback``
    is set, Capitalized phrases are upserted instead and the result
    says so (never fake LLM output). Returns the full result
    (facts/entities/relations/saved/model_used/recipient, plus
    ``fallback`` when the heuristic ran); the two handlers only shape
    this into their existing response contracts, which differ — the
    facts endpoint returns the facts list, the entities endpoint
    returns upserted entities/relations — so neither path subsumes
    the other and both keep resolving.
    """
    resolved = await _resolve_text(db, user_id, text, transcript_id)
    if not resolved:
        raise HTTPException(status_code=422, detail="Write some text or pick a recording first.")
    result = await extract_llm.extract_facts_llm(
        resolved, db, chat_id=chat_id, user_id=user_id)
    if not result["model_used"]:
        if not heuristic_fallback:
            return result
        names = extract_llm.extract_capitalized_entities(resolved)
        entities = []
        for name in names:
            row = await upsert_entity(db, user_id, name, kind="other")
            entities.append(entity_out(row))
        await db.commit()
        return {
            **result, "entities": entities, "relations": [],
            "fallback": "heuristic-capitalized",
            "note": ("No model is configured, so entities were extracted "
                     "heuristically (Capitalized phrases only) — this is "
                     "not LLM output."),
        }
    if not upsert_entities:
        return result
    entities: dict[str, dict] = {}
    for ent in result["entities"]:
        row = await upsert_entity(db, user_id, ent["name"], kind=ent["kind"])
        entities[row.name] = entity_out(row)
    relations = []
    for rel in result["relations"]:
        # Subjects/objects become entities too, so timelines resolve.
        for side in (rel["subject"], rel["object"]):
            if side not in entities:
                row = await upsert_entity(db, user_id, side, kind="other")
                entities[row.name] = entity_out(row)
        row = await add_relation(
            db, user_id, rel["subject"], rel["predicate"], rel["object"])
        relations.append(relation_out(row))
    await db.commit()
    return {**result, "entities": list(entities.values()), "relations": relations}


@router.post("/memory/extract")
async def extract_memory_llm(
    payload: ExtractIn, db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """On-demand LLM fact extraction. Saves facts as semantic memories
    and returns them. No model -> empty facts + model_used=false.

    P41-AUTO-AGENT: one spend + one saved-fact set per intent,
    budget-reserved before the claim. Empty/missing-transcript
    refusals are pre-claim. With no model resolved nothing can
    spend or save, so the legacy empty answer runs unclaimed
    (linking a model and retrying the same intent then works)."""
    if not payload.text.strip() and not payload.transcript_id:
        raise HTTPException(
            status_code=422, detail="Write some text or pick a recording first.")
    from backend.llm import default_model_id  # noqa: PLC0415

    model = await default_model_id(db, user_id=user.id)
    shown_once: dict = {}

    async def _produce():
        # Transcript resolution inside the claim (P41): a replay
        # answers even if the transcript was later deleted; a
        # first-run miss is pre-effect, intent released.
        try:
            resolved = await _resolve_text(
                db, user.id, payload.text, payload.transcript_id)
        except HTTPException as exc:
            raise PreEffectRefusal(
                exc.status_code, str(exc.detail)) from exc
        if not resolved:
            raise PreEffectRefusal(
                422, "Write some text or pick a recording first.")
        result = await _run_extraction(
            db, user.id, resolved, None,
            chat_id=payload.chat_id, upsert_entities=False,
            heuristic_fallback=False)
        out = {
            "facts": result["facts"], "entities": result["entities"],
            "relations": result["relations"], "saved": result["saved"],
            "model_used": result["model_used"],
            "recipient": result.get("recipient"),
        }
        shown_once.update(out)
        return out

    if not model:
        try:
            return await _produce()
        except PreEffectRefusal as exc:
            # Unclaimed path: the refusal is the answer (404 unknown
            # transcript / 422 empty), never a 500 (Phase 41 seam).
            raise HTTPException(status_code=exc.status_code,
                                detail=exc.detail) from exc
    return await run_create_once(
        user.id, scope="memory-extract", label="memory extraction",
        kind="memory", key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once, status_code=200,
        text=payload.text or payload.transcript_id or "",
        model_id=model, output_tokens=2000)


@router.get("/memory/entities")
async def list_memory_entities(
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    rows = await list_entities(db, user.id)
    return {"entities": [entity_out(r) for r in rows]}


@router.get("/memory/entities/{name}/timeline")
async def get_entity_timeline(
    name: str, db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    from sqlalchemy import select

    entity = (await db.execute(
        select(MemoryEntity).where(
            MemoryEntity.user_id == user.id, MemoryEntity.name == name)
    )).scalars().first()
    if entity is None:
        raise HTTPException(status_code=404, detail="Entity not found")
    rows = await entity_timeline(db, user.id, name)
    return {"entity": entity_out(entity),
            "relations": [relation_out(r) for r in rows]}


class EntitiesExtractIn(KeyedIn):
    # RAH-E: unknown/misspelt keys refuse plainly
    # instead of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    text: str = ""
    transcript_id: str | None = None


@router.post("/memory/entities/extract")
async def extract_entities(
    payload: EntitiesExtractIn, db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """LLM extraction + entity/relation upsert. Without a configured
    model, falls back to Capitalized-phrase entities only and says so
    (``fallback: "heuristic-capitalized"``) — never fake LLM output.

    P41-AUTO-AGENT: one spend/upsert per intent (heuristic path
    claims too, budget only when a model is resolved)."""
    if not payload.text.strip() and not payload.transcript_id:
        raise HTTPException(
            status_code=422, detail="Write some text or pick a recording first.")
    from backend.llm import default_model_id  # noqa: PLC0415

    model = await default_model_id(db, user_id=user.id)
    shown_once: dict = {}

    async def _produce():
        # Transcript resolution inside the claim (P41): a replay
        # answers even if the transcript was later deleted; a
        # first-run miss is pre-effect, intent released.
        try:
            resolved = await _resolve_text(
                db, user.id, payload.text, payload.transcript_id)
        except HTTPException as exc:
            raise PreEffectRefusal(
                exc.status_code, str(exc.detail)) from exc
        if not resolved:
            raise PreEffectRefusal(
                422, "Write some text or pick a recording first.")
        result = await _run_extraction(
            db, user.id, resolved, None,
            upsert_entities=True, heuristic_fallback=True)
        if not result["model_used"]:
            out = {
                "entities": result["entities"], "relations": [],
                "fallback": "heuristic-capitalized",
                "note": ("No model is configured, so entities were extracted "
                         "heuristically (Capitalized phrases only) — this is "
                         "not LLM output."),
                "model_used": False,
                "recipient": None,
            }
        else:
            out = {"entities": result["entities"],
                   "relations": result["relations"],
                   "saved_facts": result["saved"], "model_used": True,
                   "recipient": result.get("recipient")}
        shown_once.update(out)
        return out

    return await run_create_once(
        user.id, scope="memory-entities-extract",
        label="entity extraction", kind="memory",
        key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once, status_code=200,
        text=payload.text or payload.transcript_id or "",
        model_id=model, output_tokens=2000)


class TranscriptIn(BaseModel):
    # RAH-E: unknown/misspelt keys refuse plainly
    # instead of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    chat_id: str = Field(min_length=1, max_length=64)
    role: Literal["user", "assistant"]
    text: str = Field(min_length=1)


@router.post("/memory/transcripts", status_code=201)
async def create_transcript(
    payload: TranscriptIn, db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Store one verbatim message. Full text — deliberately NO cap."""
    row = await save_transcript(
        db, user.id, payload.chat_id, payload.role, payload.text)
    await db.commit()
    await db.refresh(row)
    return transcript_out(row)


@router.get("/memory/transcripts")
async def list_transcript_rows(
    chat_id: str = "", limit: int = 50,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    rows = await list_transcript_previews(
        db, user.id, chat_id=chat_id, limit=limit)
    return {"transcripts": rows}


@router.get("/memory/transcripts/{transcript_id}")
async def get_transcript_row(
    transcript_id: str,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    """FIX42-E: one verbatim transcript whole (the list is a
    preview). Another account's row is the same 404 as missing."""
    row = await db.get(MemoryTranscript, transcript_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status_code=404,
                            detail="Transcript not found")
    return transcript_out(row)


class MemoryUpdateIn(BaseModel):
    # RAH-E: unknown/misspelt keys refuse plainly
    # instead of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    content: str | None = None
    importance: float | None = Field(default=None, ge=0.0, le=1.0)
    room: str | None = Field(default=None, max_length=64)
    drawer: str | None = Field(default=None, max_length=64)
    # P14-CAPABILITY: kind/scope are editable (they were create-only,
    # so a mis-filed memory meant forget + re-teach). Literal types
    # 422 unknown values instead of silently coercing them.
    kind: Literal["episodic", "semantic", "procedural"] | None = None
    scope: Literal["personal", "project", "chat"] | None = None
    project_id: str | None = Field(default=None, max_length=32)
    chat_id: str | None = Field(default=None, max_length=64)


@router.put("/memory/{memory_id}")
async def update_memory_endpoint(
    memory_id: str, payload: MemoryUpdateIn,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    """PATCH-style update: absent fields keep old values. 404 if absent.

    P13-CAPABILITY: a content edit runs the same defense scan as
    create (P8-MEM-1) — this path used to bypass it, so a secret
    could be edited into a memory that create would have refused.
    Blank content is a 422, not a silent keep-the-old-text.

    P14-CAPABILITY: kind and scope can change too. Scope is a
    privacy boundary, so the create rules apply unchanged: project
    scope needs a project the caller owns (else the same 404 as a
    missing project), chat scope needs a chat the caller can see
    (missing chat_id 422, invisible chat 404), and moving to
    personal clears the project link. Nothing is widened silently:
    the new scope is exactly the one the caller asked for.
    """
    current = await require_visible_memory(db, user.id, memory_id)
    if payload.scope == "project":
        project_id = payload.project_id or current.project_id
        from sqlalchemy import select as _select

        from ..models import Project

        owned = await db.scalar(_select(Project.id).where(
            Project.id == project_id, Project.user_id == user.id))
        if not owned:
            raise HTTPException(status_code=404, detail="Project not found")
    if payload.scope == "chat" or payload.chat_id:
        # A supplied chat_id is validated even without a scope
        # change: pointing a memory at an invisible chat would make
        # it unreachable, never a silent side effect.
        chat_id = payload.chat_id or current.chat_id
        if not chat_id:
            raise HTTPException(
                status_code=422,
                detail="chat scope needs a chat_id")
        from sqlalchemy import select as _select

        from ..models import Chat

        visible = await db.scalar(_select(Chat.id).where(
            Chat.id == chat_id, Chat.visible_to(user.id)))
        if not visible:
            raise HTTPException(status_code=404, detail="Chat not found")
    elif payload.project_id and payload.scope is None \
            and current.scope == "project":
        # Re-pointing a project memory at another project obeys the
        # same ownership rule even when scope itself is unchanged.
        from sqlalchemy import select as _select

        from ..models import Project

        owned = await db.scalar(_select(Project.id).where(
            Project.id == payload.project_id, Project.user_id == user.id))
        if not owned:
            raise HTTPException(status_code=404, detail="Project not found")
    content = payload.content
    if content is not None:
        if not content.strip():
            raise HTTPException(
                status_code=422,
                detail="Write the memory first. "
                       "Use Forget to remove it instead.")
        from ..memory.defense import scan_text

        scan = scan_text(content)
        if scan["action"] == "block":
            raise HTTPException(status_code=422, detail={
                "code": "memory_defense_block",
                "message": "This looks like a secret, so it was not saved.",
                "patterns": [f["pattern"] for f in scan["findings"]],
            })
        content = scan["redacted_text"]
    # SAFE-0 Batch 2 provenance refresh: an owner content edit
    # becomes owner-stated text — the old extraction quote must
    # not vouch for words it never contained.
    provenance = {}
    if content is not None and content.strip() != current.content:
        provenance = {"origin": "manual", "source_quote": content.strip(),
                      "source_message_id": "", "confidence": 1.0}
    updated = await update_memory(
        memory_id, content=content, importance=payload.importance,
        room=payload.room, drawer=payload.drawer, kind=payload.kind,
        scope=payload.scope, project_id=payload.project_id,
        chat_id=payload.chat_id, **provenance)
    if updated is None:
        raise HTTPException(status_code=500, detail="Could not update memory")
    from ..undo_journal import journal_add, memory_snapshot

    entry = await journal_add(
        db, user.id, action="memory_edit", surface="memory",
        label=f"Edited memory: {current.content[:80]}",
        inverse_kind="memory_restore",
        payload={"memory": memory_snapshot(current),
                 "expected_content": updated.content},
        actor="user")
    await db.commit()
    return {
        "undo_entry_id": entry.id if entry is not None else None,
        "origin": updated.origin, "status": updated.status,
        "id": updated.id, "content": updated.content,
        "kind": updated.kind.value, "importance": round(updated.importance, 3),
        "chat_id": updated.chat_id, "access_count": updated.access_count,
        "created_at": updated.created_at.isoformat(),
        "room": updated.room, "drawer": updated.drawer,
        "scope": updated.scope, "project_id": updated.project_id,
    }


REFLECT_SYSTEM = (
    "You synthesize over recalled memories. Return ONLY a JSON object "
    "with exactly these keys: "
    '"observations": [{"text": string, "evidence": [memory ids]}], '
    '"mental_model": string, "open_questions": [strings]. '
    "Every observation MUST cite evidence ids from the memories given, "
    "and nowhere else. Do not invent memories, ids, or facts. If the "
    "memories do not support a claim, say so in an open question."
)


# SG-0592 (D-CQ-8): the parser used to be duplicated here, byte-identical
# to reflection.parse_reflection; the shared function is the single home.
_parse_reflection = parse_reflection


class ReflectIn(KeyedIn):
    # RAH-E: unknown/misspelt keys refuse plainly
    # instead of being silently dropped.
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1)
    top_k: int = Field(default=5, ge=1, le=20)


@router.post("/memory/reflect")
async def reflect_memories(
    payload: ReflectIn, db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """Reason over recalled memories + entity timelines. READ-ONLY:
    the synthesis is returned with evidence ids, proof counts, and
    trend — it is never written back as a memory (writing a reflection
    polluted recall with its own synthesis). No model configured ->
    503 with a plain message, never a canned reflection.

    P41-AUTO-AGENT: one spend per intent, budget-reserved before
    the claim (corrupt caps fail closed); no-model is a pre-effect
    refusal so the intent is not burned."""
    from ..reflection import reflect_read_only

    scope = await visible_memory_filters(db, user.id, include_installation=False)
    records = await recall(payload.query, top_k=payload.top_k, touch=False, **scope)
    from ..memory.trust import memory_data_block

    memory_lines = [memory_data_block(records, label="Recalled memories")] \
        if records else []
    # Entity timeline context for entities named in the query.
    timeline_lines: list[str] = []
    for entity in await list_entities(db, user.id):
        if entity.name.lower() in payload.query.lower():
            for rel in await entity_timeline(db, user.id, entity.name):
                window = (f"{rel.valid_from.isoformat()} -> "
                          f"{rel.valid_to.isoformat() if rel.valid_to else 'open'}")
                timeline_lines.append(
                    f"- {rel.subject} {rel.predicate} {rel.object} [{window}]")
    context = "\n".join(memory_lines) if memory_lines else "(no memories recalled)"
    if timeline_lines:
        context += "\nEntity timelines:\n" + "\n".join(timeline_lines)
    shown_once: dict = {}

    async def _produce():
        try:
            raw = await extract_llm.complete_text(
                db,
                [{"role": "system", "content": REFLECT_SYSTEM},
                 {"role": "user",
                  "content": f"Query: {payload.query}\n\nMemories:\n{context}"}],
                max_tokens=2000,
                user_id=user.id,
            )
        except Exception as exc:  # noqa: BLE001 — provider failure is a 503, not fake content
            from backend.contracts import redact_error_message  # noqa: PLC0415
            from backend.run_history import scrub_replay_value  # noqa: PLC0415

            raise HTTPException(
                status_code=503,
                detail="No reflection available: model call failed ("
                       + scrub_replay_value(
                           redact_error_message(str(exc))) + ")"
            ) from exc
        if raw is None:
            raise PreEffectRefusal(
                503, "No model is configured, so reflection is unavailable.")
        result = reflect_read_only(
            [{"id": r.id, "created_at": r.created_at} for r in records], raw)
        if result is None:
            raise HTTPException(
                status_code=503,
                detail="Model output could not be parsed as a reflection; nothing was stored.")
        shown_once.update(result)
        return result

    from backend.llm import default_model_id  # noqa: PLC0415

    return await run_create_once(
        user.id, scope="memory-reflect", label="reflection",
        kind="memory", key=payload.idempotency_key, produce=_produce,
        shown_once=shown_once, status_code=200,
        text=payload.query + context[:6000],
        model_id=await default_model_id(db, user_id=user.id),
        output_tokens=2000)
