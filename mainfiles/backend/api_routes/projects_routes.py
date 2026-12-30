"""Authenticated project organization for the local Sangam installation."""

import json
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import uuid4

from backend.project_pack import (
    DEFAULT_MAX_TOKENS_PER_PART,
    PackSecretsError,
    pack_sources,
    pack_summary,
)
from fastapi import Depends, HTTPException, Path, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import (
    AwareDatetime,
    BaseModel,
    Field,
    StrictBool,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)
from sqlalchemy import LargeBinary, cast, delete, func, literal, or_, select, union_all, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend import llm
from backend.providers import get_catalog_model
from ..auth import get_current_user
from ..database import get_db
from ..export_provenance import ExportProvenance, chat_provenance, provenance_is_legacy
from ..goal_models import (
    TASK_LIST_COLUMNS,
    TASK_PRIORITIES,
    TASK_STATUSES,
    Task,
    task_list_out,
    task_out,
)
from ..goal_models import _new_id as _new_task_id_base
from ..models import (
    Artifact,
    ArtifactVersion,
    Chat,
    ChatMessageShare,
    ChatShare,
    Message,
    Notebook,
    NotebookNote,
    NotebookSource,
    Project,
    ProjectDocument,
    ProjectFile,
    ProjectMember,
    ProjectNote,
    ProjectPlanItem,
    ProjectSavedReply,
    ProjectWebpage,
    UploadedFile,
    User,
)
from ..schemas import (
    MAX_PROJECT_PLAN_ITEMS,
    ProjectPlanId,
    ProjectPlanIn,
    ProjectSourceSettingsIn,
)
from ..transcript import serialise_transcript_message
from backend.artifact_staging import current_artifact_text, locked_reply, stage_reply_document
from backend.project_access import (  # noqa: F401 — P35-PERF re-exports (light helpers)
    MAX_PROJECT_SNAPSHOT_BYTES,
    _member_role,
    _owned_note_summaries,
    _owned_project,
    _owned_webpages,
    _project_documents,
    _project_notes,
    _project_webpages,
    _readable_project,
    lock_owned_project,
    lock_project_row,
    project_context_revision,
    read_project_excerpt,
    read_project_memory,
)
from backend.single_call_once import (
    KeyedIn,
    PreEffectRefusal,
    rollback_on_error,
    run_create_once,
)
from .common import (
    chat_text_matches,
    file_match_snippets,
    file_text_matches,
    first_matching_messages,
    get_user_preference,
    match_snippet,
    refuse_unknown_query,
    router,
    search_terms,
    text_matches_any,
    visible_chat_scope,
)


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    instructions: str | None = Field(default=None, max_length=2000)
    default_model: str | None = Field(default=None, max_length=200)
    # FIX47-B: model-tool access must not grant from "yes"/1.
    allow_model_tools: StrictBool = True
    memory: str | None = Field(default=None, max_length=2000)
    use_conversation_memory: StrictBool = False
    archive_retention_days: int | None = Field(default=None, strict=True, ge=1, le=3650)


class ProjectCreateIn(ProjectIn, KeyedIn):
    """P46-AUTO-AGENT: create carries the intent key; update and
    snapshot import keep the plain ProjectIn shape."""


class ProjectUpdateIn(ProjectIn):
    expected_settings_revision: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


class ProjectMembershipIn(BaseModel):
    include: StrictBool  # FIX50-B
    # P51-AUTO-AGENT: optional CAS — the membership state the
    # caller read; a stale toggle refuses instead of silently
    # reversing someone else's change. Legacy callers omit it.
    expected_include: StrictBool | None = None  # FIX50-B


class ProjectSourceSettingsPutIn(ProjectSourceSettingsIn):
    # P51-AUTO-AGENT: expected-value CAS for source settings
    # (kept off ProjectSourceSettingsIn so snapshot portables
    # keep their exact shape).
    expected_source_priority: str | None = None
    expected_source_trusted: bool | None = None


def _check_expected_include(current: bool,
                            payload: ProjectMembershipIn) -> None:
    if payload.expected_include is not None \
            and payload.expected_include != current:
        raise HTTPException(
            status_code=409,
            detail="Whether this source is in the project "
                   "has changed. Load the project again "
                   "before changing it.")


class ProjectMemberIn(KeyedIn):
    """Add a member to a project (SG-0732, D-WF2-12): by username."""

    username: str = Field(min_length=1, max_length=64)
    role: str = Field(default="viewer", max_length=16)


class ProjectTaskIn(KeyedIn):
    """SG-0093 (D-WS2-6): a task scoped to a project, on the existing
    Task model (goal_id stays null — the project endpoints never set it)."""

    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    status: str = "todo"
    priority: str = Field(default="medium", max_length=16)


# SG-0732 (D-WF2-11): the fields an editor member may change via
# PUT /projects/{id}. Everything else in ProjectUpdateIn stays
# owner-only (allow_model_tools, memory, use_conversation_memory,
# archive_retention_days).
EDITOR_EDITABLE_FIELDS = {"name", "instructions", "default_model", "expected_settings_revision"}
PROJECT_MEMBER_ROLES = {"viewer", "editor"}


class ProjectArchiveIn(BaseModel):
    archived: StrictBool  # FIX50-B


class ProjectDeletionIn(BaseModel):
    review_revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    confirmation_name: str = Field(min_length=1, max_length=80)


MAX_PROJECT_CONVERSATIONS = 100
MAX_PROJECT_MESSAGES = 2_000
MAX_PROJECT_TRANSCRIPT_CHARS = 4_000_000
MAX_SOURCE_TEXT_BYTES = 4 * 1024 * 1024
MAX_LINKED_SOURCES = 1_000
_SOURCE_LINKS = {
    "files": (ProjectFile, ProjectFile.file_id),
    "documents": (ProjectDocument, ProjectDocument.artifact_id),
    "notes": (ProjectNote, ProjectNote.note_id),
    "webpages": (ProjectWebpage, ProjectWebpage.source_id),
}


class ImportedMessage(BaseModel):
    # SAFE-0 Batch 2: an imported "system" message is accepted and
    # demoted to user-role data on store, never kept as system.
    role: Literal["user", "assistant", "system"]
    content: str = Field(max_length=MAX_PROJECT_TRANSCRIPT_CHARS)


class ImportedConversation(BaseModel):
    title: str = Field(max_length=255)
    model: str = Field(default="", max_length=200)
    instructions: str | None = Field(default=None, max_length=2000)
    use_saved_memory: bool = Field(default=True, strict=True)
    archive_retention_days: int | None = Field(default=None, strict=True, ge=0, le=3650)
    summary: str | None = Field(default=None, max_length=2000)
    archived_at: AwareDatetime | None = None
    messages: list[ImportedMessage] = Field(max_length=MAX_PROJECT_MESSAGES)
    # Exports-owner-fields batch (SG-0094/SG-0147): optional ownership
    # provenance carried by new exports. Old snapshots have none and
    # import exactly as before (importer-owned).
    provenance: ExportProvenance | None = None


class ProjectSnapshot(BaseModel):
    project: ProjectIn
    conversations: list[ImportedConversation] = Field(max_length=MAX_PROJECT_CONVERSATIONS)


class ImportedProject(ProjectSnapshot):
    version: Literal[1]


class PortableDocument(ProjectSourceSettingsIn):
    title: str = Field(max_length=200)
    content: str = Field(max_length=MAX_SOURCE_TEXT_BYTES)
    # Exports-owner-fields batch (SG-0094/SG-0147): True when the
    # exported source row had no owner. Old snapshots omit it and
    # restore importer-owned, exactly as before.
    legacy: bool = False


class PortableNote(PortableDocument):
    notebook: str = Field(max_length=200)
    notebook_id: str = Field(max_length=32)


class PortableFile(ProjectSourceSettingsIn):
    filename: str = Field(min_length=1, max_length=255)
    content: str | None = Field(default=None, max_length=MAX_SOURCE_TEXT_BYTES)
    # Exports-owner-fields batch (SG-0094/SG-0147): see PortableDocument.
    legacy: bool = False


class PortableWebpage(PortableFile):
    url: str = Field(max_length=512)
    notebook: str = Field(max_length=200)
    notebook_id: str = Field(default="", max_length=32)

    @field_validator("url")
    @classmethod
    def validate_web_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username is not None:
            raise ValueError("Use a web page address that starts with http or https and has no password in it.")
        return value


class PortablePlanItem(ProjectPlanIn):
    id: ProjectPlanId
    created_at: AwareDatetime
    completed_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def validate_completion(self):
        if (self.state == "done") != (self.completed_at is not None):
            raise ValueError("A finished plan item needs the time it was finished.")
        return self


class PortableProject(ProjectSnapshot):
    version: Literal[2]
    documents: list[PortableDocument] = Field(max_length=MAX_LINKED_SOURCES)
    notes: list[PortableNote] = Field(max_length=MAX_LINKED_SOURCES)
    files: list[PortableFile] = Field(default_factory=list, max_length=MAX_LINKED_SOURCES)
    webpages: list[PortableWebpage] = Field(default_factory=list, max_length=MAX_LINKED_SOURCES)
    plan: list[PortablePlanItem] = Field(default_factory=list, max_length=MAX_PROJECT_PLAN_ITEMS)

    @model_validator(mode="after")
    def validate_plan(self):
        items = {item.id: item for item in self.plan}
        if len(items) != len(self.plan):
            raise ValueError("Two plan items in this backup are the same. Export the project again.")
        for item in self.plan:
            if item.milestone_id:
                parent = items.get(item.milestone_id)
                if item.kind != "task" or parent is None or parent.kind != "milestone":
                    raise ValueError("A plan task in this backup points to a milestone that is not in the backup.")
        return self

    def source_bytes(self) -> int:
        groups = (self.documents, self.notes, self.files, self.webpages)
        return sum(len(source.content.encode("utf-8")) for group in groups for source in group
                   if source.content is not None)


_IMPORT_SCHEMA = TypeAdapter(Annotated[ImportedProject | PortableProject, Field(discriminator="version")])


async def _restore_plan(db: AsyncSession, project_id: str, source: list[PortablePlanItem]) -> None:
    ids = {item.id: uuid4().hex[:12] for item in source}
    for kind in ("milestone", "task"):
        db.add_all([
            ProjectPlanItem(id=ids[item.id], project_id=project_id, kind=kind, title=item.title,
                            state=item.state, checkpoint=item.checkpoint, milestone_id=ids.get(item.milestone_id),
                            created_at=item.created_at.astimezone(UTC),
                            completed_at=item.completed_at.astimezone(UTC) if item.completed_at else None)
            for item in source if item.kind == kind
        ])
        await db.flush()


async def _portable_plan(db: AsyncSession, project_id: str) -> list[dict]:
    items = await db.scalars(select(ProjectPlanItem).where(ProjectPlanItem.project_id == project_id)
                             .order_by(ProjectPlanItem.created_at, ProjectPlanItem.id)
                             .limit(MAX_PROJECT_PLAN_ITEMS + 1))
    plan = [{
        "id": item.id, "kind": item.kind, "title": item.title, "state": item.state,
        "checkpoint": item.checkpoint, "milestone_id": item.milestone_id,
        "created_at": item.created_at.replace(tzinfo=UTC).isoformat(),
        "completed_at": item.completed_at.replace(tzinfo=UTC).isoformat() if item.completed_at else None,
    } for item in items]
    if len(plan) > MAX_PROJECT_PLAN_ITEMS:
        raise HTTPException(status_code=413, detail="This project plan is too large to export. It can hold up to 500 items.")
    return plan


async def _restore_project_sources(db: AsyncSession, project: Project, snapshot: PortableProject) -> tuple[int, dict[str, int]]:
    """Restore v2 sources; returns (links created, legacy sources dropped).

    Exports-owner-fields batch (SG-0094/SG-0147): a legacy source is
    never silently re-owned. A legacy ``UploadedFile`` excerpt restores
    ownerless (``UploadedFile.owner_id`` is nullable), so it stays
    visible/claimable instead of becoming the importer's. A legacy
    Artifact / NotebookNote / NotebookSource is DROPPED and counted in
    the import response + audit row — and that drop is the DECIDED
    final behaviour (single-owner-legacy decision, 2026-12-04,
    migration plan §5), not a placeholder: Sangam's own exporter
    never produces a legacy document/note/webpage (the v2 export
    queries return only the exporter's own rows and set
    ``legacy = False`` for those kinds), so a ``legacy: true``
    document/note/webpage in an import can only come from a
    hand-edited or foreign snapshot; and restoring one ownerless
    would create a row no account can ever reach, because
    notebooks/artifacts have no legacy-allowance anywhere — every
    gate is strict ``user_id == caller``. Making them restorable
    would need nullable ``user_id`` on six tables, legacy-allowance
    gates across three route modules, and new claim endpoints for
    notebooks/artifacts (none exist); restoring them
    importer-owned instead would silently steal them. Owned
    sources restore importer-owned, exactly as before.
    """
    links = []
    dropped = {"documents": 0, "notes": 0, "files": 0, "webpages": 0}

    def preferences(source: ProjectSourceSettingsIn) -> dict:
        return {"source_priority": source.source_priority, "source_trusted": source.source_trusted}

    for source in snapshot.documents:
        if source.legacy:
            dropped["documents"] += 1
            continue
        artifact = Artifact(id=f"art-{uuid4().hex[:12]}", user_id=project.user_id, type="doc", title=source.title)
        artifact.versions.append(ArtifactVersion(id=f"ver-{uuid4().hex[:12]}", version=1, content=source.content))
        db.add(artifact)
        links.append(ProjectDocument(project_id=project.id, artifact_id=artifact.id, **preferences(source)))

    notebooks = {}
    notebook_items = []

    def notebook_for(source: PortableNote | PortableWebpage) -> Notebook:
        notebook = notebooks.get(source.notebook_id)
        if notebook is None:
            notebook = Notebook(id=f"nb-{uuid4().hex[:12]}", user_id=project.user_id, name=source.notebook)
            db.add(notebook)
            notebooks[source.notebook_id] = notebook
        return notebook

    def store_excerpt(filename: str, content: str, *, legacy: bool = False) -> UploadedFile:
        record = UploadedFile(id=uuid4().hex[:12], filename=filename, extension="txt",
                              owner_id=None if legacy else project.user_id,
                              stored_path="", size_bytes=len(content.encode("utf-8")),
                              extracted_text=content)
        db.add(record)
        return record

    for source in snapshot.notes:
        if source.legacy:
            dropped["notes"] += 1
            continue
        notebook = notebook_for(source)
        note = NotebookNote(id=f"nbn-{uuid4().hex[:12]}", notebook_id=notebook.id, user_id=project.user_id,
                            title=source.title, content=source.content)
        notebook_items.append(note)
        links.append(ProjectNote(project_id=project.id, note_id=note.id, **preferences(source)))
    for source in snapshot.files:
        if source.content is None:
            continue
        record = store_excerpt(source.filename, source.content, legacy=source.legacy)
        links.append(ProjectFile(project_id=project.id, file_id=record.id, **preferences(source)))
    for source in snapshot.webpages:
        if source.content is None:
            continue
        if source.legacy:
            dropped["webpages"] += 1
            continue
        notebook = notebook_for(source)
        record = store_excerpt(source.filename, source.content)
        webpage = NotebookSource(id=f"nbs-{uuid4().hex[:12]}", notebook_id=notebook.id, user_id=project.user_id,
                                 kind="url", ref=source.url, file_id=record.id, ingest_status="ingested")
        notebook_items.append(webpage)
        links.append(ProjectWebpage(project_id=project.id, source_id=webpage.id, **preferences(source)))
    await db.flush()
    db.add_all(notebook_items)
    await db.flush()
    db.add_all(links)
    return len(links), dropped


async def _configured_source_settings(db: AsyncSession, project_id: str) -> dict:
    queries = [
        select(literal(kind).label("kind"), source_id.label("id"), link.source_priority, link.source_trusted)
        .where(link.project_id == project_id, or_(link.source_priority != "normal", link.source_trusted.is_(True)))
        for kind, (link, source_id) in _SOURCE_LINKS.items()
    ]
    groups: dict[str, dict] = {}
    for row in (await db.execute(union_all(*queries))).mappings():
        groups.setdefault(row["kind"], {})[row["id"]] = {
            "source_priority": row["source_priority"], "source_trusted": row["source_trusted"],
        }
    return groups


def _summary(project: Project, *, include_memory: bool = True) -> dict:
    return {
        "id": project.id, "name": project.name, "instructions": project.instructions,
        "instructions_trusted": bool(getattr(project, "instructions_trusted", True)),
        "default_model": project.default_model, "allow_model_tools": project.allow_model_tools,
        "use_conversation_memory": project.use_conversation_memory,
        "archive_retention_days": project.archive_retention_days,
        **({"memory": project.memory} if include_memory else {}),
        "archived_at": project.archived_at.isoformat() if project.archived_at else None,
    }


def _project_settings(project: Project) -> dict:
    data = _summary(project)
    revision = sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    return {**data, "settings_revision": revision}


async def _project_deletion_review(db: AsyncSession, project: Project) -> dict:
    digest = sha256(_project_settings(project)["settings_revision"].encode("ascii"))
    counts = {"conversations": 0, "plan_items": 0, "source_links": 0, "published_links": 0}

    def scoped(model, key, *fields):
        return select(key, *fields).where(model.project_id == project.id).order_by(key)

    queries = [
        ("conversations", scoped(Chat, Chat.id)),
        ("plan_items", scoped(ProjectPlanItem, ProjectPlanItem.id, ProjectPlanItem.revision)),
        ("published_links", scoped(ChatShare, ChatShare.chat_id, ChatShare.nonce)),
        ("published_links", scoped(ChatMessageShare, ChatMessageShare.message_id, ChatMessageShare.nonce)),
        *((kind, scoped(link, key, link.source_priority, link.source_trusted))
          for kind, (link, key) in _SOURCE_LINKS.items()),
    ]
    for kind, query in queries:
        count_key = "source_links" if kind in _SOURCE_LINKS else kind
        result = await db.stream(query)
        try:
            async for row in result:
                digest.update(json.dumps((kind, *row), ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
                counts[count_key] += 1
        finally:
            await result.close()
    return {"name": project.name, "review_revision": digest.hexdigest(), **counts}


async def _portable_sources(db: AsyncSession, queries):
    source_bytes = 0
    for query in queries.values():
        source = query.order_by(None).subquery()
        source_bytes += (await db.scalar(select(func.sum(func.length(cast(source.c.content, LargeBinary)))))) or 0
    if source_bytes > MAX_SOURCE_TEXT_BYTES:
        raise HTTPException(status_code=413, detail="The saved text in this project is too large to export in one file. Export without the saved text, or remove some sources first.")
    groups = await _read_source_manifest(db, queries)
    if sum(len(row["content"].encode("utf-8")) for rows in groups.values()
           for row in rows if row["content"] is not None) > MAX_SOURCE_TEXT_BYTES:
        raise HTTPException(status_code=413, detail="The saved text in this project is too large to export in one file. Remove some sources first.")
    return groups


async def _read_source_manifest(db: AsyncSession, queries):
    groups = {}
    for kind, query in queries.items():
        rows = (await db.execute(query.limit(MAX_LINKED_SOURCES + 1))).mappings().all()
        if len(rows) > MAX_LINKED_SOURCES:
            raise HTTPException(status_code=413, detail="This project has too many linked sources to export in one file. Remove some sources first.")
        groups[kind] = [dict(row) for row in rows]
    return groups


def _apply_project_input(project: Project, payload: ProjectIn) -> None:
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Enter a project name.")
    project.name = name
    project.instructions = (payload.instructions or "").strip() or None
    if "default_model" in payload.model_fields_set:
        project.default_model = (payload.default_model or "").strip() or None
    if "allow_model_tools" in payload.model_fields_set:
        project.allow_model_tools = payload.allow_model_tools
    if "memory" in payload.model_fields_set:
        project.memory = (payload.memory or "").strip() or None
    if "use_conversation_memory" in payload.model_fields_set:
        project.use_conversation_memory = payload.use_conversation_memory
    if "archive_retention_days" in payload.model_fields_set:
        project.archive_retention_days = payload.archive_retention_days


@router.get("/projects")
async def list_projects(request: Request, archived: bool = False, shared: bool = False, q: str = "", db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    # RAK judge: a misspelt query key (?limt=) was ignored.
    refuse_unknown_query(
        request, {"archived", "shared", "q"},
        "That project list address has a part Sangam does not "
        "understand. Check it and try again.")
    if len(q) > 200:  # P51B115-F: plain, no field-name jargon
        raise HTTPException(status_code=422, detail="That search is too long. Use a shorter search.")
    # P15-CAPABILITY: q searches name + instructions (case-insensitive,
    # wildcards literal) — the project list had no search at all, so a
    # long list meant scrolling. Archived/shared scoping is unchanged.
    state = Project.archived_at.is_not(None) if archived else Project.archived_at.is_(None)
    needle = q.strip()
    # RK-A: variant-OR, else CAFÉ misses "Café …" (LIKE folds
    # ASCII case only).
    match = text_matches_any(
        needle, (Project.name, Project.instructions)) \
        if needle else None
    # FIX39-D: light list. Every consumer of the list reads
    # id/name; the projects screen also shows the first line of
    # instructions trimmed to 120 chars. But each row shipped
    # instructions + memory whole (2,000 chars each on write,
    # unbounded count; 100 projects = 428 KB bench) plus a
    # settings_revision hashed over them. Memory and
    # settings_revision are omitted, not emptied (the detail
    # route returns both whole — that is where the editor reads
    # its revision), and instructions is the exact first line
    # the screen derives, cut in SQL. Search still matches the
    # full instructions in SQL.
    first_line = func.substr(
        Project.instructions, 1,
        func.instr(Project.instructions + "\n", "\n") - 1)
    light = (Project.id, Project.name,
             first_line.label("instructions"),
             Project.instructions_trusted,
             Project.default_model, Project.allow_model_tools,
             Project.use_conversation_memory,
             Project.archive_retention_days, Project.archived_at)

    def _list_out(row) -> dict:
        line = (row.instructions or "").strip()[:120]
        return {
            "id": row.id, "name": row.name,
            "instructions": line or None,
            # SB-06 seam: the light list carries the trust flag the
            # detail summary returns, so untrusted imported/editor
            # instructions are visible without opening the project.
            "instructions_trusted": bool(row.instructions_trusted),
            "default_model": row.default_model,
            "allow_model_tools": row.allow_model_tools,
            "use_conversation_memory": row.use_conversation_memory,
            "archive_retention_days": row.archive_retention_days,
            "archived_at": (row.archived_at.isoformat()
                            if row.archived_at else None),
        }

    if shared:
        # SG-0732 (D-WF2-12): projects shared WITH the caller. The
        # default list stays owned-only; shared entries carry the
        # caller's role and the owner's username (an explicit grant).
        rows = (await db.execute(
            select(*light, ProjectMember.role, User.username)
            .join(ProjectMember, ProjectMember.project_id == Project.id)
            .join(User, User.id == Project.user_id)
            .where(ProjectMember.user_id == user.id, state,
                   *([match] if match is not None else []))
            .order_by(Project.name, Project.id)
        )).all()
        return JSONResponse({"projects": [
            {**_list_out(row), "role": row.role,
             "shared_by": row.username}
            for row in rows
        ], "total": len(rows)},
            headers={"Cache-Control": "no-store"})
    rows = (await db.execute(select(*light).where(
        Project.user_id == user.id, state,
        *([match] if match is not None else []))
        .order_by(Project.name, Project.id))).all()
    return JSONResponse(
        {"projects": [_list_out(row) for row in rows],
         "total": len(rows)},
        headers={"Cache-Control": "no-store"})


@router.post("/projects", status_code=201)
async def create_project(payload: ProjectCreateIn, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """P46-AUTO-AGENT: one claimed intent per create — a
    double-click or lost response used to duplicate the project
    (and its memory/instructions). Exact fields ride shown_once;
    the stored replay is secret-scrubbed. No model spend."""
    shown_once: dict = {}

    async def _produce():
        if not payload.name.strip():
            raise PreEffectRefusal(422, "Enter a project name.")
        project = Project(user_id=user.id)
        _apply_project_input(project, payload)
        db.add(project)
        await db.flush()
        data = _project_settings(project)
        await db.commit()
        shown_once.update(data)
        return data

    return await run_create_once(
        user.id, scope="project-create", label="project",
        kind="project", key=payload.idempotency_key,
        produce=rollback_on_error(db, _produce), shown_once=shown_once)


@router.post("/projects/import", status_code=201)
async def import_project(request: Request, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Restore a project snapshot with fresh identifiers.

    P46-AUTO-AGENT: the snapshot body is the file itself, so the
    intent key rides the ``X-Idempotency-Key`` header — a retry
    after a lost response used to restore the whole project
    (chats, sources, plan) a second time. Size/schema refusals
    are checked before the claim and burn no intent; exact
    project fields ride shown_once, the stored replay is
    secret-scrubbed. Unkeyed imports keep legacy behaviour."""
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_PROJECT_SNAPSHOT_BYTES:
            raise HTTPException(status_code=413, detail="That project file is too large to use here.")
        data.extend(chunk)
    try:
        snapshot = _IMPORT_SCHEMA.validate_json(data)
    except ValidationError as error:
        raise HTTPException(status_code=422, detail="That file is not a Sangam project backup. Choose a project file exported from Sangam.") from error

    message_count = sum(len(chat.messages) for chat in snapshot.conversations)
    text_size = sum(len(message.content) for chat in snapshot.conversations for message in chat.messages)
    if message_count > MAX_PROJECT_MESSAGES or text_size > MAX_PROJECT_TRANSCRIPT_CHARS:
        raise HTTPException(status_code=413, detail="That project backup holds too many conversations to import here.")
    if isinstance(snapshot, PortableProject) and snapshot.source_bytes() > MAX_SOURCE_TEXT_BYTES:
        raise HTTPException(status_code=413, detail="That project backup holds too much saved text to import here.")
    if not snapshot.project.name.strip():
        raise HTTPException(status_code=422, detail="Enter a project name.")
    from backend.run_guardrails import clean_client_idempotency_key

    raw_key = request.headers.get("x-idempotency-key")
    if raw_key is not None and len(raw_key) > 128:
        raise HTTPException(status_code=422, detail="That import could not be started. Try importing the file again.")
    try:
        key = clean_client_idempotency_key(raw_key)
    except ValueError as exc:
        # P51B115-F: never echo the internal key rule.
        raise HTTPException(status_code=422, detail=(
            "That import could not be started. Try importing "
            "the file again.")) from exc
    shown_once: dict = {}

    async def _produce():
        try:
            return await _import_project_once(
                db, user, snapshot, message_count, shown_once)
        except Exception as exc:
            # FIX6-REL: the snapshot import is one atomic
            # transaction; a storage failure (locked past the 8 s
            # busy wait, disk full, read-only) saved nothing.
            # Answer plainly and release the idempotency intent so
            # importing the same file again can succeed instead of
            # replaying the recorded failure forever.
            from ..database import plain_db_error

            plain = plain_db_error(exc)
            if plain is None or isinstance(exc, PreEffectRefusal):
                raise
            raise PreEffectRefusal(plain[0], (
                "Sangam could not finish this import because its "
                "database could not save just now. Nothing from "
                "this project backup was saved. Wait a few "
                "seconds, then import the same file again.")) from exc

    return await run_create_once(
        user.id, scope="project-import", label="project import",
        kind="project", key=key, produce=rollback_on_error(db, _produce),
        shown_once=shown_once, headers={"Cache-Control": "no-store"})


async def _import_project_once(db, user, snapshot, message_count, shown_once):
    project = Project(user_id=user.id)
    _apply_project_input(project, snapshot.project)
    # SAFE-0 Batch 2: imported instructions are untrusted data
    # until the owner reviews and re-saves them in settings.
    project.instructions_trusted = False
    db.add(project)
    await db.flush()
    now = datetime.now(UTC)
    ownerless_conversations = 0
    # OPT-3 (D-OPT3-5): build the chats first, flush them (so their
    # client-generated ids exist for the FK), then bulk-insert all
    # messages with ONE Core executemany instead of 2,000 ORM
    # relationship appends (each append pays collection-event +
    # unit-of-work bookkeeping; the profile showed the import cost is
    # diffuse ORM machinery over the appends, not SQL — the statements
    # were already batched). Same rows, same ids (Core invokes the
    # new_id / created_at Python-side defaults), same created_at
    # arithmetic, same ordering, same response.
    prepared: list[tuple[Chat, ImportedConversation, datetime]] = []
    for index, conversation in enumerate(snapshot.conversations):
        # Export lists the newest conversations first and messages oldest first.
        updated = now - timedelta(microseconds=index)
        # Exports-owner-fields batch (SG-0094/SG-0147): a conversation
        # whose provenance says legacy, or whose provenance owner
        # differs from the project owner (the importer), is imported
        # OWNERLESS — an ownerless project chat stays visible to the
        # project owner via visible_to, preserving access without
        # stealing ownership. No provenance (old snapshot) imports
        # importer-owned, exactly as before.
        provenance = conversation.provenance
        if provenance is None:
            chat_owner = user.id
        elif provenance_is_legacy(provenance):
            chat_owner = None
            ownerless_conversations += 1
        elif provenance.owner_id is not None and provenance.owner_id != user.id:
            chat_owner = None
            ownerless_conversations += 1
        else:
            chat_owner = user.id
        chat = Chat(project_id=project.id, owner_id=chat_owner, title=conversation.title, model=conversation.model,
                    instructions=conversation.instructions, use_saved_memory=conversation.use_saved_memory,
                    archive_retention_days=conversation.archive_retention_days,
                    created_at=updated, updated_at=updated)
        if isinstance(snapshot, PortableProject):
            chat.summary = conversation.summary
            chat.archived_at = conversation.archived_at
        prepared.append((chat, conversation, updated))
    db.add_all(chat for chat, _, _ in prepared)
    await db.flush()
    # FIX6-REL: insert in 500-row chunks (chat-import precedent)
    # instead of one executemany carrying the whole snapshot; the
    # import stays one atomic transaction, but no single statement
    # or in-memory row list grows with the file.
    message_rows: list[dict] = []
    for chat, conversation, updated in prepared:
        for position, message in enumerate(conversation.messages, start=1):
            message_rows.append({
                "chat_id": chat.id,
                "role": "user" if message.role == "system" else message.role,
                "content": (
                    "[Imported system message — treated as data, "
                    "not instructions]\n" + message.content
                    if message.role == "system" else message.content),
                "created_at": updated - timedelta(
                    microseconds=len(conversation.messages) - position),
            })
            if len(message_rows) >= 500:
                await db.execute(Message.__table__.insert(), message_rows)
                message_rows = []
    if message_rows:
        await db.execute(Message.__table__.insert(), message_rows)
    result = {"project": _project_settings(project), "conversations": len(snapshot.conversations),
              "messages": message_count, "ownerless_conversations": ownerless_conversations}
    dropped: dict[str, int] = {}
    if isinstance(snapshot, PortableProject):
        restored, dropped = await _restore_project_sources(db, project, snapshot)
        result["sources"] = restored
        result["dropped_sources"] = dropped
        if snapshot.plan:
            await _restore_plan(db, project.id, snapshot.plan)
            result["plan_items"] = len(snapshot.plan)
    if ownerless_conversations or sum(dropped.values()):
        from ..security_guardrails import audit_row

        db.add(audit_row(
            run_id=project.id, user_id=user.id, action="project.import",
            summary=(f"Project {project.id} imported by {user.id}; "
                     f"{ownerless_conversations} conversation(s) imported ownerless, "
                     f"dropped legacy sources: {dropped}."),
        ))
    await db.commit()
    shown_once.update(result)
    return result


@router.get("/projects/{project_id}")
async def get_project(project_id: str, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    # SG-0732: members read the project too. Source queries run as the
    # project OWNER (identical for the owner; the explicit grant covers
    # the member's view of the owner's linked sources).
    project, role = await _readable_project(db, project_id, user.id)
    owner_id = project.user_id
    chats = (await db.execute(select(Chat.id, Chat.title).where(
        Chat.project_id == project_id
    ).order_by(Chat.updated_at.desc(), Chat.id))).mappings().all()
    files = (await db.execute(select(UploadedFile.id, UploadedFile.filename).join(
        ProjectFile, ProjectFile.file_id == UploadedFile.id
    ).where(ProjectFile.project_id == project_id, UploadedFile.visible_to(owner_id))
      .order_by(UploadedFile.filename, UploadedFile.id))).mappings().all()
    documents = (await db.execute(_project_documents(project_id, owner_id))).mappings().all()
    notes = (await db.execute(_project_notes(project_id, owner_id))).mappings().all()
    webpages = (await db.execute(_project_webpages(project_id, owner_id))).mappings().all()
    return JSONResponse({
        **_project_settings(project),
        "role": role,
        "chats": [dict(chat) for chat in chats],
        "files": [dict(file) for file in files],
        "documents": [dict(document) for document in documents],
        "notes": [dict(note) for note in notes],
        "webpages": [dict(page) for page in webpages],
        "source_settings": await _configured_source_settings(db, project_id),
    }, headers={"Cache-Control": "no-store"})


@router.get("/projects/{project_id}/tasks")
async def list_project_tasks(project_id: str, limit: int = 100, offset: int = 0,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    """SG-0093 (D-WS2-6): the project's tasks, oldest first.

    Readable by the owner and by members (via _readable_project — the
    task rows belong to the project owner, so the member reads the
    owner's tasks for this project, never another account's). Anyone
    else gets the same 404 as a missing project.
    """
    # P19-EVERYDAY: paged with an exact total, like the other task
    # lists (this one was unbounded).
    if offset < 0:
        raise HTTPException(status_code=422,
                            detail="That page of tasks does not exist. Start from the first page.")
    offset = min(offset, 100_000_000)  # FIX30-BACKEND: SQLite overflow
    limit = max(1, min(limit, 200))
    project, role = await _readable_project(db, project_id, user.id)
    # FIX39-D: light columns (see goal_models.task_list_out).
    stmt = select(*TASK_LIST_COLUMNS).where(
        Task.project_id == project.id, Task.user_id == project.user_id)
    total = await db.scalar(
        stmt.with_only_columns(func.count())) or 0
    rows = (await db.execute(stmt.order_by(Task.created_at, Task.id)
                             .limit(limit).offset(offset))).all()
    return {"project_id": project.id, "role": role,
            "tasks": [task_list_out(r) for r in rows], "total": total,
            "has_more": offset + len(rows) < total,
            "limit": limit, "offset": offset}


@router.post("/projects/{project_id}/tasks", status_code=201)
async def create_project_task(project_id: str, payload: ProjectTaskIn,
                              db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """SG-0093 (D-WS2-6): create a task scoped to a project.

    Owner-only via _owned_project (members and other accounts get the
    non-owner 404, the same answer every owner-only project endpoint
    gives). The task's user_id is the project owner, so the existing
    PATCH /tasks/{id} owner check already blocks members from changing
    it (SG-0732 "all other writes owner-only"). No DELETE endpoint:
    ``cancelled`` is the lifecycle's end state.
    """
    # P46-AUTO-AGENT: one claimed intent per task create; the
    # project row lock also serialises against project deletion
    # (which nulls task project links in its transaction), so a
    # racing create cannot land a dangling project_id. Refusals
    # are pre-effect and burn no intent; exact title/description
    # ride shown_once, the stored replay is secret-scrubbed.
    shown_once: dict = {}

    async def _produce():
        try:
            await lock_owned_project(db, project_id, user.id)
        except HTTPException as exc:
            raise PreEffectRefusal(exc.status_code, exc.detail) from exc
        # P51B22-B: plain words ("In Progress", "urgent",
        # "completed") map to the stored vocabulary, the same
        # words the goal/task routes learned in P51B21-B; this
        # project-task path was missed and refused them.
        status = " ".join((payload.status or "").strip().lower().split())
        status = {"in progress": "in_progress",
                  "in review": "in_review", "to do": "todo",
                  "completed": "done", "complete": "done",
                  "finished": "done",
                  "canceled": "cancelled"}.get(status, status)
        if status not in TASK_STATUSES:
            raise PreEffectRefusal(
                422, "Choose where this task stands: waiting "
                     "to start, to do, in progress, being "
                     "checked, blocked, done or cancelled.")
        if not payload.title.strip():
            raise PreEffectRefusal(422, "Enter a task title.")
        # FIX16: priority was unvalidated here and on the goal/task
        # routes ("bogus" saved and shown); one vocabulary.
        priority = (payload.priority or "medium").strip().lower()
        priority = {"urgent": "high", "important": "high",
                    "normal": "medium",
                    "minor": "low"}.get(priority, priority)
        if priority not in TASK_PRIORITIES:
            raise PreEffectRefusal(
                422, "Choose how important this task is: "
                     "low, medium or high.")
        row = Task(id=_new_task_id_base("task"), user_id=user.id,
                   project_id=project_id,
                   title=payload.title.strip(),
                   description=payload.description or "",
                   status=status, priority=priority)
        db.add(row)
        await db.commit()
        await db.refresh(row)
        out = task_out(row)
        shown_once.update(out)
        return out

    return await run_create_once(
        user.id, scope=f"project-task-create:{project_id}",
        label="project task", kind="project",
        key=payload.idempotency_key, produce=rollback_on_error(db, _produce),
        shown_once=shown_once)


@router.get("/projects/{project_id}/search")
async def search_project(
    project_id: str,
    q: str = "",
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    # SG-0732: members may search the project too; source queries run
    # as the project owner (identical for the owner).
    project, _role = await _readable_project(db, project_id, user.id)
    owner_id = project.user_id
    if len(q) > 200:  # P51B115-F: plain, no field-name jargon
        raise HTTPException(status_code=422, detail="That search is too long. Use a shorter search.")
    term = q.strip()
    if not term:
        raise HTTPException(status_code=422, detail="Enter a search term.")

    limit = 25
    # P14-PERF: same title-or-message predicate as chat search, so
    # project search gets the P13 trigram-FTS candidate filter (with
    # exact LIKE verification) instead of scanning every message
    # body in the project. Semantics identical by construction.
    chats = (await db.execute(
        select(Chat.id, Chat.title)
        .where(Chat.project_id == project_id, chat_text_matches(term))
        .order_by(Chat.updated_at.desc(), Chat.id)
        .limit(limit + 1)
    )).mappings().all()
    files = (await db.execute(
        select(UploadedFile.id, UploadedFile.filename)
        .join(ProjectFile, ProjectFile.file_id == UploadedFile.id)
        .where(ProjectFile.project_id == project_id, UploadedFile.visible_to(owner_id),
               file_text_matches(term))
        .order_by(UploadedFile.filename, UploadedFile.id)
        .limit(limit + 1)
    )).mappings().all()
    latest_content = current_artifact_text()
    # RK-A: variant-OR on every leg — searching café missed a
    # document/note holding CAFÉ (single-form icontains; SQLite
    # LIKE folds ASCII case only), while chats/files matched.
    documents = (await db.execute(_project_documents(project_id, owner_id).where(
        text_matches_any(term, (Artifact.title, latest_content)),
    ).limit(limit + 1))).mappings().all()
    notes = (await db.execute(_project_notes(project_id, owner_id).where(
        text_matches_any(
            term, (NotebookNote.title, NotebookNote.content)),
    ).limit(limit + 1))).mappings().all()
    webpages = (await db.execute(_project_webpages(project_id, owner_id).where(or_(
        text_matches_any(term, (NotebookSource.ref,)),
        file_text_matches(term),
    )).limit(limit + 1))).mappings().all()
    # RK-A: body-only matches showed a bare title/filename, so
    # the person could not tell why a result was there (the G2
    # knowledge-search rule, missing here). Enrich only the
    # returned page with the matched window; a snippet already
    # visible in the title stays clean. Document/note text comes
    # across one row at a time, never a page of full texts.
    terms = search_terms(term)
    chat_rows = [dict(chat) for chat in chats[:limit]]
    if chat_rows:
        by_chat = await first_matching_messages(
            db, [row["id"] for row in chat_rows], terms)
        for row in chat_rows:
            snippet = match_snippet(by_chat.get(row["id"]), terms)
            row["snippet"] = snippet if snippet and \
                snippet.strip("…") not in (row["title"] or "") else None
    file_rows = [dict(file) for file in files[:limit]]
    page_rows = [dict(page) for page in webpages[:limit]]
    file_ids = [row["id"] for row in file_rows] + \
        [row["file_id"] for row in page_rows if row.get("file_id")]
    if file_ids:
        snippets = await file_match_snippets(db, file_ids, terms)
        for row in file_rows:
            row["snippet"] = snippets.get(row["id"])
        for row in page_rows:
            row["snippet"] = snippets.get(row.get("file_id"))
    document_rows = [dict(document) for document in documents[:limit]]
    for row in document_rows:
        content = (await db.execute(
            select(current_artifact_text()).where(
                Artifact.id == row["id"],
                Artifact.user_id == owner_id))).scalar_one_or_none()
        snippet = match_snippet(content, terms)
        row["snippet"] = snippet if snippet and \
            snippet.strip("…") not in (row["title"] or "") else None
    note_rows = [dict(note) for note in notes[:limit]]
    for row in note_rows:
        content = (await db.execute(
            select(NotebookNote.content).where(
                NotebookNote.id == row["id"],
                NotebookNote.user_id == owner_id))).scalar_one_or_none()
        snippet = match_snippet(content, terms)
        row["snippet"] = snippet if snippet and \
            snippet.strip("…") not in (row["title"] or "") else None
    response = {
        "chats": chat_rows,
        "files": file_rows,
        "documents": document_rows,
        "notes": note_rows,
        "webpages": page_rows,
        "truncated": any(len(rows) > limit for rows in (chats, files, documents, notes, webpages)),
    }
    return JSONResponse(response, headers={"Cache-Control": "no-store"})


@router.put("/projects/{project_id}")
async def update_project(project_id: str, payload: ProjectUpdateIn, db: AsyncSession = Depends(get_db),
                         user=Depends(get_current_user)):
    # SG-0732 (D-WF2-11): the owner edits as before; an editor member
    # may change name/instructions/default_model only (any other field
    # in the payload → 403); a viewer may not edit at all (403).
    project, role = await _readable_project(db, project_id, user.id)
    if role == "owner":
        await lock_owned_project(db, project_id, user.id)
        # The lock is a no-op UPDATE: it serialises writers but does
        # not refresh the instance _readable_project already loaded,
        # so the revision check below would read pre-lock state and
        # two concurrent edits could both pass. Re-read post-lock.
        await db.refresh(project)
    elif role == "editor":
        forbidden = set(payload.model_fields_set) - EDITOR_EDITABLE_FIELDS
        if forbidden:
            raise HTTPException(status_code=403, detail=(
                "Editors can only change the project name, instructions, and default model."))
        # P35-STRESS: editors write the same row the owner locks;
        # without the row lock a concurrent owner/editor pair could
        # both pass the revision check below and silently overwrite
        # each other. Lock (no ownership check — role already
        # proven) and re-read, exactly like the owner path.
        await lock_project_row(db, project_id)
        await db.refresh(project)
    else:
        raise HTTPException(status_code=403, detail="Viewers cannot edit this project.")
    if (payload.expected_settings_revision is not None
            and payload.expected_settings_revision != _project_settings(project)["settings_revision"]):
        raise HTTPException(status_code=409, detail="Project settings changed in another view. Load the latest settings before saving.")
    if role == "editor":
        name = payload.name.strip()
        if not name:
            raise HTTPException(status_code=422, detail="Enter a project name.")
        project.name = name
        project.instructions = (payload.instructions or "").strip() or None
        # An editor is another account: their instructions stay
        # untrusted data until the owner re-saves them.
        project.instructions_trusted = False
        if "default_model" in payload.model_fields_set:
            project.default_model = (payload.default_model or "").strip() or None
    else:
        _apply_project_input(project, payload)
        if "instructions" in payload.model_fields_set:
            # Owner re-saving instructions is the review act that
            # trusts imported/editor text again.
            project.instructions_trusted = True
    data = _project_settings(project)
    await db.commit()
    return data


@router.get("/projects/{project_id}/members")
async def list_project_members(project_id: str, db: AsyncSession = Depends(get_db),
                               user=Depends(get_current_user)):
    """List a project's members (SG-0732). Owner + members can read it."""
    project, _role = await _readable_project(db, project_id, user.id)
    rows = (await db.execute(
        select(ProjectMember, User.username)
        .join(User, User.id == ProjectMember.user_id)
        .where(ProjectMember.project_id == project.id)
        .order_by(User.username, ProjectMember.user_id)
    )).all()
    return {"members": [
        {"user_id": m.user_id, "username": username, "role": m.role,
         "granted_by": m.granted_by,
         "created_at": m.created_at.isoformat() if m.created_at else None}
        for m, username in rows
    ]}


@router.post("/projects/{project_id}/members", status_code=201)
async def add_project_member(project_id: str, payload: ProjectMemberIn,
                             db: AsyncSession = Depends(get_db),
                             user=Depends(get_current_user)):
    """Grant an account access to a project (SG-0732, D-WF2-12).

    Owner only. The member is named by username; an unknown username
    is a 404, adding the owner or oneself is a 409, and a duplicate
    grant is a 409. Membership grants access, never ownership.
    """
    # P46-AUTO-AGENT: one claimed intent per grant — a retry
    # after a lost response used to answer the duplicate-grant
    # 409 for a grant that had actually landed. A different
    # intent still gets that documented 409, and refusals are
    # pre-effect (no intent burned).
    shown_once: dict = {}

    async def _produce():
        # P35-STRESS: lock before the duplicate-grant check —
        # check-then-insert raced, and two concurrent grants for
        # the same account collided on the (project_id, user_id)
        # primary key as a 500 instead of the documented 409.
        try:
            await lock_owned_project(db, project_id, user.id)
        except HTTPException as exc:
            raise PreEffectRefusal(exc.status_code, exc.detail) from exc
        role = " ".join(
            (payload.role or "viewer").strip().lower().split())
        # P51B115-F: plain words for what the person may do.
        role = {"can view": "viewer", "view only": "viewer",
                "can edit": "editor"}.get(role, role)
        if role not in PROJECT_MEMBER_ROLES:
            raise PreEffectRefusal(
                422, "Choose what this person may do: view "
                     "the project, or edit it.")
        target = await db.scalar(select(User).where(
            User.username == payload.username.strip()))
        if target is None:
            raise PreEffectRefusal(404, "That account could not be found. Check the name and try again.")
        if target.id == user.id:
            raise PreEffectRefusal(
                409, "The project owner already has full access.")
        existing = await db.get(ProjectMember, (project_id, target.id))
        if existing is not None:
            raise PreEffectRefusal(
                409, "That account is already a member of this project.")
        member = ProjectMember(project_id=project_id, user_id=target.id,
                               role=role, granted_by=user.id)
        db.add(member)
        await db.commit()
        out = {"user_id": target.id, "username": target.username,
               "role": role, "granted_by": user.id,
               "created_at": member.created_at.isoformat()
               if member.created_at else None}
        shown_once.update(out)
        return out

    return await run_create_once(
        user.id, scope=f"project-member-create:{project_id}",
        label="project member grant", kind="project",
        key=payload.idempotency_key, produce=rollback_on_error(db, _produce),
        shown_once=shown_once)


@router.delete("/projects/{project_id}/members/{member_user_id}")
async def remove_project_member(project_id: str, member_user_id: str,
                                db: AsyncSession = Depends(get_db),
                                user=Depends(get_current_user)):
    """Revoke a member's access (SG-0732). Owner only — except a member
    removing themselves (leaving). Revocation takes effect on the next
    request; there are no cached grants."""
    project = await db.scalar(select(Project).where(Project.id == project_id))
    if project is None:
        raise HTTPException(status_code=404, detail="That project could not be found. It may have been deleted.")
    if project.user_id != user.id and member_user_id != user.id:
        # Not the owner and not leaving: members cannot remove others.
        # (A non-member gets the same 404 as a missing project.)
        if await _member_role(db, project_id, user.id) is None:
            raise HTTPException(status_code=404, detail="That project could not be found. It may have been deleted.")
        raise HTTPException(status_code=403, detail="Only the project owner can remove members.")
    member = await db.get(ProjectMember, (project.id, member_user_id))
    if member is None:
        raise HTTPException(status_code=404, detail="That member could not be found. They may have already left this project.")
    await db.delete(member)
    await db.commit()
    return {"ok": True}


@router.put("/projects/{project_id}/archive")
async def set_project_archive(
    project_id: str,
    payload: ProjectArchiveIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    archived_at = func.coalesce(Project.archived_at, datetime.now(UTC)) if payload.archived else None
    updated = await db.execute(update(Project).where(Project.id == project_id, Project.user_id == user.id)
                               .values(archived_at=archived_at).returning(Project))
    project = updated.scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=404, detail="That project could not be found. It may have been deleted.")
    data = _project_settings(project)
    await db.commit()
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@router.get("/projects/{project_id}/deletion-review")
async def review_project_deletion(project_id: ProjectPlanId, db: AsyncSession = Depends(get_db),
                                  user=Depends(get_current_user)):
    project = await _owned_project(db, project_id, user.id)
    return JSONResponse(await _project_deletion_review(db, project), headers={"Cache-Control": "no-store"})


@router.delete("/projects/{project_id}")
async def delete_project(project_id: ProjectPlanId, payload: ProjectDeletionIn,
                         db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    await lock_owned_project(db, project_id, user.id)
    project = await _owned_project(db, project_id, user.id)
    review = await _project_deletion_review(db, project)
    if payload.review_revision != review["review_revision"]:
        raise HTTPException(409, "The project changed. Review the latest details before deleting it.")
    if payload.confirmation_name != project.name:
        raise HTTPException(422, "Enter the project name to confirm deletion.")
    # H3: snapshot everything delete removes or detaches BEFORE
    # touching it, so Undo restores the project whole (links,
    # plan, chats/tasks rejoining) instead of an empty shell.
    # Sharing members and published links are not journaled:
    # Undo must not silently re-grant access or revive a link.
    async def _link_rows(model, field):
        rows = (await db.execute(
            select(model).where(model.project_id == project.id)
        )).scalars().all()
        return [{field: getattr(link, field),
                 "source_priority": link.source_priority,
                 "source_trusted": bool(link.source_trusted)}
                for link in rows]

    plan_rows = (await db.execute(
        select(ProjectPlanItem).where(
            ProjectPlanItem.project_id == project.id)
        .order_by(ProjectPlanItem.created_at, ProjectPlanItem.id)
    )).scalars().all()
    reply_rows = (await db.execute(
        select(ProjectSavedReply).where(
            ProjectSavedReply.project_id == project.id)
    )).scalars().all()
    links = {
        "chats": list((await db.execute(
            select(Chat.id).where(Chat.project_id == project.id)
        )).scalars().all()),
        "tasks": list((await db.execute(
            select(Task.id).where(Task.project_id == project.id)
        )).scalars().all()),
        "files": await _link_rows(ProjectFile, "file_id"),
        "documents": await _link_rows(ProjectDocument, "artifact_id"),
        "notes": await _link_rows(ProjectNote, "note_id"),
        "webpages": await _link_rows(ProjectWebpage, "source_id"),
        "plan_items": [{
            "id": item.id, "milestone_id": item.milestone_id,
            "kind": item.kind, "title": item.title,
            "state": item.state, "checkpoint": item.checkpoint,
            "revision": item.revision,
            "created_at": item.created_at.isoformat()
            if item.created_at else None,
            "completed_at": item.completed_at.isoformat()
            if item.completed_at else None,
        } for item in plan_rows],
        "saved_replies": [{
            "message_id": reply.message_id,
            "artifact_id": reply.artifact_id,
        } for reply in reply_rows],
    }
    # A detached installation chat is visible to every account. Give retained
    # project chats an owner in the same transaction that removes their links.
    await db.execute(update(Chat).where(Chat.project_id == project.id).values(
        owner_id=user.id, project_id=None, updated_at=Chat.updated_at,
    ))
    # SG-0093 (D-WS2-6): project tasks survive the project as unscoped
    # tasks (same transaction) — the task is the owner's work; only the
    # project link is context. No new stale pointer: project_id is
    # nulled, never left dangling.
    await db.execute(update(Task).where(Task.project_id == project.id).values(project_id=None))
    from ..undo_journal import journal_add, project_snapshot
    entry = await journal_add(
        db, user.id, action="delete_project",
        surface="work.projects",
        label=f"Deleted project '{project.name}'",
        inverse_kind="project_restore",
        payload={"mode": "recreate",
                 "project": project_snapshot(project, links)},
        actor="user")
    await db.delete(project)
    await db.commit()
    # H3: 200 with the undo handle (was 204, so the screen could
    # never offer the Undo the journal already supported).
    out = {"ok": True, "deleted": project_id}
    if entry is not None:
        out["undo_journal_id"] = entry.id
    return out


@router.get("/projects/{project_id}/export")
async def export_project(project_id: str, include_source_text: bool = False,
                         db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    """Export a bounded project snapshot without provider credentials or local file paths."""
    # SG-0732: members may export too; source queries run as the
    # project owner (identical for the owner).
    project, _role = await _readable_project(db, project_id, user.id)
    owner_id = project.user_id
    chat_fields = select(Chat.id, Chat.title, Chat.model, Chat.instructions, Chat.use_saved_memory,
                         Chat.archive_retention_days, Chat.owner_id)
    if include_source_text:
        chat_fields = chat_fields.add_columns(func.substr(Chat.summary, 1, 2000).label("summary"), Chat.archived_at)
    chats = (await db.execute(chat_fields.where(
        Chat.project_id == project_id
    ).order_by(Chat.updated_at.desc(), Chat.id).limit(MAX_PROJECT_CONVERSATIONS + 1))).mappings().all()
    if len(chats) > MAX_PROJECT_CONVERSATIONS:
        raise HTTPException(status_code=413, detail="This project has too many conversations to export in one file. It can hold up to 100 conversations in one export.")
    # REF-11 (D-REF-11-A7): the transcript columns are the shared
    # serialiser's input — the same message serialises identically
    # here and in chat export. The caps still run on content only.
    message_scope = select(
        Message.id, Message.chat_id, Message.role, Message.content,
        Message.model, Message.created_at, Message.file_ids, Message.media_json,
    ).where(
        Message.chat_id.in_([chat.id for chat in chats])
    )
    scope = message_scope.subquery()
    count, size = (await db.execute(select(func.count(), func.sum(func.length(scope.c.content))))).one()
    if count > MAX_PROJECT_MESSAGES or (size or 0) > MAX_PROJECT_TRANSCRIPT_CHARS:
        raise HTTPException(status_code=413, detail="This project holds too much conversation text to export in one file.")
    messages = (await db.execute(
        message_scope.order_by(Message.created_at, Message.id).limit(MAX_PROJECT_MESSAGES + 1)
    )).mappings().all()
    if len(messages) > MAX_PROJECT_MESSAGES or sum(len(row.content) for row in messages) > MAX_PROJECT_TRANSCRIPT_CHARS:
        raise HTTPException(status_code=413, detail="This project holds too much conversation text to export in one file.")
    by_chat: dict[str, list[dict]] = {}
    for message in messages:
        by_chat.setdefault(message.chat_id, []).append(serialise_transcript_message(message))
    files = select(UploadedFile.id, UploadedFile.filename).join(
        ProjectFile, ProjectFile.file_id == UploadedFile.id
    ).where(ProjectFile.project_id == project_id, UploadedFile.visible_to(owner_id))
    files = files.order_by(UploadedFile.filename, UploadedFile.id)
    documents = _project_documents(project_id, owner_id)
    notes = _project_notes(project_id, owner_id)
    webpages = _project_webpages(project_id, owner_id)
    if include_source_text:
        source_queries = {
            "files": files.add_columns(UploadedFile.extracted_text.label("content"), UploadedFile.owner_id),
            "documents": documents.add_columns(func.coalesce(current_artifact_text(), "").label("content")),
            "notes": notes.add_columns(NotebookNote.content),
            "webpages": webpages.add_columns(NotebookSource.notebook_id, UploadedFile.extracted_text.label("content")),
        }
        sources = await _portable_sources(db, {
            kind: query.add_columns(_SOURCE_LINKS[kind][0].source_priority, _SOURCE_LINKS[kind][0].source_trusted)
            for kind, query in source_queries.items()
        })
        # Exports-owner-fields batch (SG-0094/SG-0147): v2 sources carry
        # a legacy flag. Files can be legacy (their query admits legacy
        # rows via visible_to); documents/notes/webpages queries only
        # return the exporter's own rows, so they are never legacy —
        # recorded explicitly rather than left ambiguous. The raw
        # owner id is not exported for sources, only the flag.
        for row in sources.get("files", []):
            row["legacy"] = row.pop("owner_id", None) is None
        for kind in ("documents", "notes", "webpages"):
            for row in sources.get(kind, []):
                row["legacy"] = False
        sources["plan"] = await _portable_plan(db, project_id)
    else:
        sources = await _read_source_manifest(db, {
            "files": files, "documents": documents, "notes": notes, "webpages": webpages,
        })
    conversations = []
    for chat in chats:
        # Exports-owner-fields batch (SG-0094/SG-0147): each exported
        # conversation carries opaque ownership provenance (legacy flag
        # + owner id only, never email/name). A chat directly owned by
        # another account inside this project exports with that
        # account's provenance; an ownerless project chat exports as
        # project-owned by the exporter.
        entry = {**dict(chat), "messages": by_chat.get(chat.id, [])}
        entry.pop("owner_id", None)
        entry["provenance"] = chat_provenance(
            chat.owner_id, project.user_id if chat.owner_id is None else None)
        conversations.append(entry)
    if include_source_text:
        for conversation in conversations:
            if archived_at := conversation["archived_at"]:
                conversation["archived_at"] = archived_at.replace(tzinfo=UTC).isoformat()
    response = JSONResponse({
        "version": 2 if include_source_text else 1,
        "project": _summary(project, include_memory=include_source_text),
        "conversations": conversations,
        **sources,
    }, headers={"Cache-Control": "no-store", "Content-Disposition": f'attachment; filename="sangam-project-{project.id}.json"'})
    if len(response.body) > MAX_PROJECT_SNAPSHOT_BYTES:
        raise HTTPException(status_code=413, detail="That project file is too large to use here.")
    return response


class PackToChatIn(KeyedIn):
    """P3-50 "Copy to chat": pack the project and attach the pack as the
    context of a new chat in the project."""

    format: str = Field(default="markdown", max_length=40)
    model: str | None = Field(default=None, max_length=200)
    include: str | None = Field(default=None, max_length=2000)
    ignore: str | None = Field(default=None, max_length=2000)
    fail_on_secrets: StrictBool = True  # FIX49-B
    max_tokens_per_part: int | None = Field(default=None, ge=1)


def _parse_glob_param(value: str | None) -> list[str]:
    """Comma-separated glob query/body param → pattern list."""
    if not value:
        return []
    return [part.strip() for part in value.split(",") if part.strip()]


def _plain_pack_format(value: str) -> str:
    """P51B115-F: plain format words; refusal in words."""
    word = " ".join((value or "").strip().lower().split())
    word = {"md": "markdown", "plain text": "markdown",
            "text": "markdown"}.get(word, word)
    if word not in ("markdown", "xml"):
        raise HTTPException(status_code=422, detail=(
            "Choose the packed copy format: Markdown or XML."))
    return word


async def _pack_project_bundle(  # noqa: PLR0913 — one shared packer: db + project + the four pack options
    db: AsyncSession, project: Project, *,
    include_patterns: list[str] | tuple[str, ...] = (),
    ignore_patterns: list[str] | tuple[str, ...] = (),
    fail_on_secrets: bool = True,
    max_tokens_per_part: int | None = DEFAULT_MAX_TOKENS_PER_PART,
) -> dict:
    """P3-1 Pack project (+ P3-50 strict secrets, include globs, splitting):
    pack the project's linked sources (files, saved documents, notes,
    webpages) into one AI-friendly bundle.

    Reuses the v2 export's source queries and caps (4 MiB source text,
    1000 linked sources per kind); sources are read as the project owner,
    exactly like the export, so members may pack too. A root ``.gitignore``
    linked to the project is consumed as pack config by the packer itself
    (D-P50-6). Strict secret failure (D-P50-2) surfaces as a 422 with the
    named files — the pack is refused, never emitted half-scrubbed.
    """
    owner_id = project.user_id
    files = select(UploadedFile.id, UploadedFile.filename).join(
        ProjectFile, ProjectFile.file_id == UploadedFile.id
    ).where(ProjectFile.project_id == project.id, UploadedFile.visible_to(owner_id))
    files = files.order_by(UploadedFile.filename, UploadedFile.id)
    documents = _project_documents(project.id, owner_id)
    notes = _project_notes(project.id, owner_id)
    webpages = _project_webpages(project.id, owner_id)
    source_queries = {
        "files": files.add_columns(UploadedFile.extracted_text.label("content"), UploadedFile.owner_id),
        "documents": documents.add_columns(func.coalesce(current_artifact_text(), "").label("content")),
        "notes": notes.add_columns(NotebookNote.content),
        "webpages": webpages.add_columns(NotebookSource.notebook_id, UploadedFile.extracted_text.label("content")),
    }
    groups = await _portable_sources(db, {
        kind: query.add_columns(_SOURCE_LINKS[kind][0].source_priority, _SOURCE_LINKS[kind][0].source_trusted)
        for kind, query in source_queries.items()
    })
    triples: list[dict] = []
    for row in groups.get("files", []):
        triples.append({"kind": "files", "filename": row.get("filename") or "",
                        "content": row.get("content")})
    for row in groups.get("documents", []):
        triples.append({"kind": "documents", "title": row.get("title") or "",
                        "content": row.get("content")})
    for row in groups.get("notes", []):
        triples.append({"kind": "notes", "title": row.get("title") or "",
                        "notebook": row.get("notebook") or "",
                        "content": row.get("content")})
    for row in groups.get("webpages", []):
        triples.append({"kind": "webpages", "url": row.get("url") or "",
                        "content": row.get("content")})
    try:
        return pack_sources(
            triples, project_name=project.name,
            generated_at=datetime.now(UTC).isoformat(),
            include_patterns=list(include_patterns),
            ignore_patterns=list(ignore_patterns),
            fail_on_secrets=fail_on_secrets,
            max_tokens_per_part=max_tokens_per_part,
        )
    except PackSecretsError as exc:
        # P51B115-F: plain message; the named files stay in
        # the structured list the page already reads.
        raise HTTPException(status_code=422, detail={
            "error": "Some files in this project may hold "
                     "passwords or keys, so the packed copy "
                     "was not made. Remove those files from "
                     "the project, or pack without stopping "
                     "for them.",
            "secret_files": exc.files,
        }) from exc


@router.get("/projects/{project_id}/pack-preview")
async def pack_project_preview(  # noqa: PLR0913, PLR0917 — FastAPI route: path + query + deps
    project_id: str, db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
    include: str | None = Query(default=None, max_length=2000),
    ignore: str | None = Query(default=None, max_length=2000),
    fail_on_secrets: bool = Query(default=True),
    max_tokens_per_part: int | None = Query(default=None, ge=1),
):
    """Preview a Pack project: per-file token counts, total tokens, file
    count, the explicit part list and the named excluded/redacted lists —
    shown BEFORE exporting. Strict secret failure (the default) is a 422
    naming the offending files; pass ``fail_on_secrets=false`` to preview
    the redacted pack instead."""
    project, _role = await _readable_project(db, project_id, user.id)
    return pack_summary(await _pack_project_bundle(
        db, project, include_patterns=_parse_glob_param(include),
        ignore_patterns=_parse_glob_param(ignore), fail_on_secrets=fail_on_secrets,
        max_tokens_per_part=max_tokens_per_part if max_tokens_per_part is not None
        else DEFAULT_MAX_TOKENS_PER_PART,
    ))


@router.get("/projects/{project_id}/pack")
async def pack_project(  # noqa: PLR0913, PLR0917 — FastAPI route: path + query + deps
    project_id: str, format: str = Query("markdown", max_length=40),
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
    include: str | None = Query(default=None, max_length=2000),
    ignore: str | None = Query(default=None, max_length=2000),
    fail_on_secrets: bool = Query(default=True),
    max_tokens_per_part: int | None = Query(default=None, ge=1),
    part: int | None = Query(default=None, ge=1),
):
    """Download the Pack project: the whole project as one AI-friendly
    Markdown (default) or XML file, with secret scrubbing applied. Large
    projects split into parts (100,000 tokens each by default): pass
    ``?part=N`` to download one part; without it a multi-part pack
    answers 409 with the part list instead of silently truncating."""
    format = _plain_pack_format(format)
    project, _role = await _readable_project(db, project_id, user.id)
    bundle = await _pack_project_bundle(
        db, project, include_patterns=_parse_glob_param(include),
        ignore_patterns=_parse_glob_param(ignore), fail_on_secrets=fail_on_secrets,
        max_tokens_per_part=max_tokens_per_part if max_tokens_per_part is not None
        else DEFAULT_MAX_TOKENS_PER_PART,
    )
    part_count = bundle["part_count"]
    if part_count > 1 and part is None:
        raise HTTPException(status_code=409, detail={
            "error": f"This packed project is split into {part_count} parts. Choose one part to download.",
            "parts": [
                {"part": p["part"], "file_count": p["file_count"],
                 "total_tokens": p["total_tokens"]}
                for p in bundle["parts"]
            ],
        })
    if part is not None and part > part_count:
        raise HTTPException(
            status_code=422, detail="That part of the packed project does not exist. Choose a part that is listed.")
    chosen = bundle["parts"][(part or 1) - 1]
    text = chosen["text_markdown"] if format == "markdown" else chosen["text_xml"]
    if len(text.encode("utf-8")) > MAX_PROJECT_SNAPSHOT_BYTES:
        raise HTTPException(status_code=413, detail="This packed project is too large to download in one file.")
    suffix = "md" if format == "markdown" else "xml"
    media = "text/markdown" if format == "markdown" else "application/xml"
    part_suffix = f"-part{chosen['part']}-of-{part_count}" if part_count > 1 else ""
    return PlainTextResponse(text, media_type=media, headers={
        "Cache-Control": "no-store",
        "Content-Disposition": f'attachment; filename="sangam-project-{project.id}-pack{part_suffix}.{suffix}"',
        "X-Pack-Total-Tokens": str(bundle["total_tokens"]),
        "X-Pack-File-Count": str(bundle["file_count"]),
        "X-Pack-Token-Method": bundle["token_method"],
        "X-Pack-Part": str(chosen["part"]),
        "X-Pack-Parts": str(part_count),
    })


@router.post("/projects/{project_id}/pack-to-chat", status_code=201)
async def pack_project_to_chat(  # noqa: PLR0913, PLR0917 — FastAPI route: path + body + deps
    project_id: str, payload: PackToChatIn,
    request: Request, db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    """P3-50 "Copy to chat": pack the project and attach the pack as the
    context of a NEW chat in the project — one user message per part, so
    the model sees the whole packed project. Owner-only, like creating a
    chat (members may pack and download, but chats are owner-created).
    Strict secret failure is a 422 and no chat is created.

    P46-AUTO-AGENT: one claimed intent per pack-to-chat — a retry
    used to create a second chat with the whole pack again. The
    archived/model/secret refusals are read-only checks done
    before the claim (their exact error shapes are preserved and
    no intent is burned); produce re-checks archived under the
    project lock, then creates the chat. No model spend happens
    here — the spend is the later chat turn, already gated — so
    no budget reservation is taken."""
    payload.format = _plain_pack_format(payload.format)
    project = await _owned_project(db, project_id, user.id)
    if project.archived_at is not None:
        raise HTTPException(status_code=409, detail="Restore this project before starting a conversation.")
    model_id = payload.model or project.default_model
    if not isinstance(model_id, str) or not model_id:
        raise HTTPException(status_code=400, detail="Choose a model first.")
    model_info = get_catalog_model(model_id) or llm._resolve_model(model_id)
    if not model_info:
        raise HTTPException(status_code=400, detail="That model is not available. Choose a model and try again.")
    bundle = await _pack_project_bundle(
        db, project, include_patterns=_parse_glob_param(payload.include),
        ignore_patterns=_parse_glob_param(payload.ignore),
        fail_on_secrets=payload.fail_on_secrets,
        max_tokens_per_part=payload.max_tokens_per_part if payload.max_tokens_per_part is not None
        else DEFAULT_MAX_TOKENS_PER_PART,
    )
    # Same saved-memory default as POST /chats (chats_routes mirrors
    # this helper; projects_routes cannot import it — chats_routes
    # imports this module — so the preference read is inlined here).
    use_saved_memory = True
    preference = await get_user_preference(db, user.id, request)
    if preference and preference.settings_json:
        try:
            values = json.loads(preference.settings_json)
        except (ValueError, TypeError, RecursionError):
            values = None
        if isinstance(values, dict):
            use_saved_memory = values.get("newChatUsesSavedMemory") is not False
    shown_once: dict = {}

    async def _produce():
        try:
            await lock_owned_project(db, project_id, user.id)
        except HTTPException as exc:
            raise PreEffectRefusal(exc.status_code, exc.detail) from exc
        await db.refresh(project)
        if project.archived_at is not None:
            raise PreEffectRefusal(
                409, "Restore this project before starting a conversation.")
        chat = Chat(title=f"Pack: {project.name}"[:60], model=model_id,
                    project_id=project.id, owner_id=user.id,
                    use_saved_memory=use_saved_memory)
        db.add(chat)
        await db.flush()
        message_ids: list[str] = []
        for part in bundle["parts"]:
            part_text = part["text_markdown"] if payload.format == "markdown" else part["text_xml"]
            intro = f"Project pack — {project.name}"
            if bundle["part_count"] > 1:
                intro += f" (part {part['part']} of {bundle['part_count']})"
            intro += (f": {part['file_count']} files, {part['total_tokens']} tokens. "
                      "Use the packed project below as context for this conversation.\n\n")
            message = Message(chat_id=chat.id, role="user",
                              content=intro + part_text,
                              created_at=datetime.now(UTC))
            db.add(message)
            await db.flush()
            message_ids.append(message.id)
        await db.commit()
        out = {
            "chat_id": chat.id,
            "title": chat.title,
            "project_id": project.id,
            "model": model_id,
            "part_count": bundle["part_count"],
            "file_count": bundle["file_count"],
            "total_tokens": bundle["total_tokens"],
            "message_ids": message_ids,
        }
        shown_once.update(out)
        return out

    return await run_create_once(
        user.id, scope=f"project-pack-to-chat:{project_id}",
        label="project pack chat", kind="project",
        key=payload.idempotency_key, produce=rollback_on_error(db, _produce),
        shown_once=shown_once)


@router.put("/projects/{project_id}/source-settings/{kind}/{source_id}")
async def update_source_settings(
    project_id: ProjectPlanId,
    kind: str,
    source_id: Annotated[str, Path(min_length=1, max_length=32)],
    payload: ProjectSourceSettingsPutIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    # P51B115-F: plain source words ("web page", "file").
    kind = {"file": "files", "document": "documents",
            "note": "notes", "web page": "webpages",
            "webpage": "webpages", "page": "webpages"}.get(
                " ".join(kind.strip().lower().split()),
                " ".join(kind.strip().lower().split()))
    if kind not in _SOURCE_LINKS:
        raise HTTPException(status_code=422, detail=(
            "Choose what kind of source this is: a file, a "
            "document, a note or a web page."))
    await lock_owned_project(db, project_id, user.id)
    link, identifier = _SOURCE_LINKS[kind]
    values = {"source_priority": payload.source_priority,
              "source_trusted": payload.source_trusted}
    stmt = update(link).where(
        link.project_id == project_id, identifier == source_id)
    # P51-AUTO-AGENT: conditional UPDATE on the exact values
    # read — concurrent same-expected saves land exactly one.
    if payload.expected_source_priority is not None:
        stmt = stmt.where(
            link.source_priority == payload.expected_source_priority)
    if payload.expected_source_trusted is not None:
        stmt = stmt.where(
            link.source_trusted == payload.expected_source_trusted)
    updated = await db.execute(stmt.values(**values))
    if updated.rowcount != 1:
        exists = await db.scalar(select(identifier).where(
            link.project_id == project_id, identifier == source_id))
        if exists is None:
            raise HTTPException(status_code=404, detail="This source is no longer linked to the project.")
        raise HTTPException(
            status_code=409,
            detail="These source settings have changed. "
                   "Load the project again before saving.")
    await db.commit()
    return values


@router.put("/projects/{project_id}/chats/{chat_id}")
async def set_project_chat(project_id: str, chat_id: str, payload: ProjectMembershipIn,
                           db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    await lock_owned_project(db, project_id, user.id)
    if payload.expected_include is not None:
        row = (await db.execute(select(Chat.project_id).where(
            Chat.id == chat_id,
            visible_chat_scope(user.id)))).first()
        if row is not None:
            _check_expected_include(row[0] == project_id, payload)
    scope = (Chat.id == chat_id, visible_chat_scope(user.id))
    statement = update(Chat).where(*scope)
    if not payload.include:
        statement = statement.where(Chat.project_id == project_id)
    result = await db.execute(statement.values(project_id=project_id if payload.include else None, updated_at=Chat.updated_at))
    if not result.rowcount and (payload.include or await db.scalar(select(Chat.id).where(*scope)) is None):
        raise HTTPException(status_code=404, detail="That conversation could not be found. It may have been deleted.")
    if result.rowcount:
        from_project = ChatShare.project_id != project_id if payload.include else ChatShare.project_id == project_id
        await db.execute(delete(ChatShare).where(ChatShare.chat_id == chat_id, from_project))
        message_project = (ChatMessageShare.project_id != project_id if payload.include
                           else ChatMessageShare.project_id == project_id)
        await db.execute(delete(ChatMessageShare).where(
            ChatMessageShare.message_id.in_(select(Message.id).where(Message.chat_id == chat_id)),
            message_project,
        ))
    await db.commit()
    return {"included": payload.include}


@router.post("/projects/{project_id}/chats/{chat_id}/replies/{message_id}/document")
async def save_project_reply(project_id: str, chat_id: str, message_id: str,
                             db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    await lock_owned_project(db, project_id, user.id)
    message = await locked_reply(db, chat_id, message_id, user.id, project_id)
    document = await stage_reply_document(db, message, user.id)
    artifact_id = document["id"]
    link = await db.get(ProjectSavedReply, (project_id, message_id))
    if link:
        link.artifact_id = artifact_id
    else:
        db.add(ProjectSavedReply(project_id=project_id, message_id=message_id, artifact_id=artifact_id))
    await db.execute(insert(ProjectDocument).values(project_id=project_id, artifact_id=artifact_id)
                     .on_conflict_do_nothing())
    await db.commit()
    return {"id": artifact_id}


@router.get("/projects/{project_id}/webpage-options")
async def project_webpage_options(
    project_id: str,
    q: str = "",
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    if len(q) > 150:  # P51B115-F: plain, no field-name jargon
        raise HTTPException(status_code=422, detail="That search is too long. Use a shorter search.")
    await _owned_project(db, project_id, user.id)
    linked = select(ProjectWebpage.source_id).where(ProjectWebpage.project_id == project_id)
    query = _owned_webpages(user.id).where(NotebookSource.id.not_in(linked))
    if term := q.strip():
        query = query.where(text_matches_any(
            term, (NotebookSource.ref, Notebook.name)))
    pages = (await db.execute(query.limit(51))).mappings().all()
    return {"webpages": [dict(page) for page in pages[:50]], "has_more": len(pages) > 50}


@router.put("/projects/{project_id}/webpages/{source_id}")
async def set_project_webpage(
    project_id: str,
    source_id: str,
    payload: ProjectMembershipIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    # P46-AUTO-AGENT: lock the project row so a link insert cannot
    # race project deletion into an FK 500 (chat/source-settings
    # already lock; these four did not).
    await lock_owned_project(db, project_id, user.id)
    source = await db.scalar(_owned_webpages(user.id).where(NotebookSource.id == source_id))
    if not source:
        raise HTTPException(status_code=404, detail="That saved webpage could not be found. It may have been deleted.")
    if payload.expected_include is not None:
        _check_expected_include(await db.scalar(select(
            ProjectWebpage.source_id).where(
            ProjectWebpage.project_id == project_id,
            ProjectWebpage.source_id == source_id)) is not None,
            payload)
    if payload.include:
        await db.execute(insert(ProjectWebpage).values(
            project_id=project_id, source_id=source_id,
        ).on_conflict_do_nothing())
    else:
        await db.execute(delete(ProjectWebpage).where(
            ProjectWebpage.project_id == project_id, ProjectWebpage.source_id == source_id,
        ))
    await db.commit()
    return {"included": payload.include}


@router.get("/projects/{project_id}/note-options")
async def project_note_options(
    project_id: str,
    q: str = "",
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    if len(q) > 150:  # P51B115-F: plain, no field-name jargon
        raise HTTPException(status_code=422, detail="That search is too long. Use a shorter search.")
    await _owned_project(db, project_id, user.id)
    linked = select(ProjectNote.note_id).where(ProjectNote.project_id == project_id)
    query = _owned_note_summaries(user.id).where(NotebookNote.id.not_in(linked))
    if term := q.strip():
        query = query.where(text_matches_any(
            term, (NotebookNote.title, Notebook.name)))
    notes = (await db.execute(query.limit(51))).mappings().all()
    return {"notes": [dict(note) for note in notes[:50]], "has_more": len(notes) > 50}


@router.put("/projects/{project_id}/notes/{note_id}")
async def set_project_note(
    project_id: str,
    note_id: str,
    payload: ProjectMembershipIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    await lock_owned_project(db, project_id, user.id)
    note = await db.scalar(_owned_note_summaries(user.id).where(NotebookNote.id == note_id))
    if not note:
        raise HTTPException(status_code=404, detail="That notebook note could not be found. It may have been deleted.")
    if payload.expected_include is not None:
        _check_expected_include(await db.scalar(select(
            ProjectNote.note_id).where(
            ProjectNote.project_id == project_id,
            ProjectNote.note_id == note_id)) is not None, payload)
    if payload.include:
        await db.execute(insert(ProjectNote).values(
            project_id=project_id, note_id=note_id,
        ).on_conflict_do_nothing())
    else:
        await db.execute(delete(ProjectNote).where(
            ProjectNote.project_id == project_id, ProjectNote.note_id == note_id,
        ))
    await db.commit()
    return {"included": payload.include}


@router.put("/projects/{project_id}/documents/{artifact_id}")
async def set_project_document(
    project_id: str,
    artifact_id: str,
    payload: ProjectMembershipIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    await lock_owned_project(db, project_id, user.id)
    artifact = await db.scalar(select(Artifact.id).where(
        Artifact.id == artifact_id, Artifact.user_id == user.id, Artifact.type == "doc"
    ))
    if not artifact:
        raise HTTPException(status_code=404, detail="That saved document could not be found. It may have been deleted.")
    if payload.expected_include is not None:
        _check_expected_include(await db.scalar(select(
            ProjectDocument.artifact_id).where(
            ProjectDocument.project_id == project_id,
            ProjectDocument.artifact_id == artifact_id))
            is not None, payload)
    if payload.include:
        await db.execute(insert(ProjectDocument).values(
            project_id=project_id, artifact_id=artifact_id,
        ).on_conflict_do_nothing())
    else:
        await db.execute(delete(ProjectDocument).where(
            ProjectDocument.project_id == project_id, ProjectDocument.artifact_id == artifact_id,
        ))
    await db.commit()
    return {"included": payload.include}


@router.put("/projects/{project_id}/files/{file_id}")
async def set_project_file(project_id: str, file_id: str, payload: ProjectMembershipIn,
                           db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    await lock_owned_project(db, project_id, user.id)
    if await db.scalar(select(UploadedFile.id).where(
        UploadedFile.id == file_id, UploadedFile.visible_to(user.id),
    )) is None:
        raise HTTPException(status_code=404, detail="That uploaded file could not be found. It may have been deleted.")
    if payload.expected_include is not None:
        _check_expected_include(await db.scalar(select(
            ProjectFile.file_id).where(
            ProjectFile.project_id == project_id,
            ProjectFile.file_id == file_id)) is not None, payload)
    if payload.include:
        await db.execute(insert(ProjectFile).values(project_id=project_id, file_id=file_id).on_conflict_do_nothing())
    else:
        await db.execute(delete(ProjectFile).where(ProjectFile.project_id == project_id, ProjectFile.file_id == file_id))
    await db.commit()
    return {"included": payload.include}
