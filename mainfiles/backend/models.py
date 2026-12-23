"""
models.py — SQLAlchemy ORM tables. Pydantic request/response shapes live
in schemas.py; keep persistence and validation concerns separate.
"""
import uuid
from datetime import UTC, datetime

from sqlalchemy import ForeignKey, Index, LargeBinary, and_, false, func, or_, select, text, true
from .tolerant_types import TolerantString as String  # FIX4-REL
from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base
from .security import EncryptionError, decrypt_field, encrypt_field
from .tolerant_types import TolerantDateTime as DateTime  # FIX3-REL
from .tolerant_types import TolerantInteger as Integer  # FIX3-REL


def new_id() -> str:
    return uuid.uuid4().hex[:12]


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    # SAFE-0 Batch 2: False when instructions arrived by import (or
    # an editor member) — they ride as untrusted data, not system
    # instructions, until the owner re-saves them. Existing rows
    # default True (owner-authored under the old behaviour).
    instructions_trusted: Mapped[bool] = mapped_column(
        default=True, server_default="1")
    archive_retention_days: Mapped[int | None] = mapped_column(nullable=True)
    default_model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    allow_model_tools: Mapped[bool] = mapped_column(default=True)
    memory: Mapped[str | None] = mapped_column(Text, nullable=True)
    use_conversation_memory: Mapped[bool] = mapped_column(default=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class ProjectSourceSettings:
    source_priority: Mapped[str] = mapped_column(String(9), default="normal")
    source_trusted: Mapped[bool] = mapped_column(default=False)


class ProjectFile(ProjectSourceSettings, Base):
    __tablename__ = "project_files"

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    # FIX16-SPEED: reverse lookups (which projects link this file,
    # file-delete cascade checks, project-context joins) scanned
    # the whole link table — the PK only serves project-first.
    file_id: Mapped[str] = mapped_column(ForeignKey("uploaded_files.id", ondelete="CASCADE"), primary_key=True, index=True)


class ProjectDocument(ProjectSourceSettings, Base):
    __tablename__ = "project_documents"

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    # FIX16-SPEED: reverse lookups by artifact (project context,
    # spec workflow) scanned the link table; PK is project-first.
    artifact_id: Mapped[str] = mapped_column(ForeignKey("artifacts.id", ondelete="CASCADE"), primary_key=True, index=True)


class ProjectSavedReply(Base):
    __tablename__ = "project_saved_replies"

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    message_id: Mapped[str] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True)
    artifact_id: Mapped[str] = mapped_column(ForeignKey("artifacts.id", ondelete="CASCADE"))


# ------------------------------------------------------- notebook models
# P4-B1 (P1-2, SG-0131): moved verbatim from
# backend/api_routes/notebooks_routes.py — a route module must not
# define tables (same move as ProviderRoleDefault, commit 959cfa53).
# Same Base, tablenames and columns: no schema change, no Alembic
# revision. ``default=_now`` became the models.py lambda idiom.

class Notebook(Base):
    __tablename__ = "notebooks"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class NotebookSource(Base):
    __tablename__ = "notebook_sources"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    notebook_id: Mapped[str] = mapped_column(String(32), ForeignKey("notebooks.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # file | url | note | chat
    ref: Mapped[str] = mapped_column(String(512))
    context_mode: Mapped[str] = mapped_column(String(16), default="full")
    summary_text: Mapped[str] = mapped_column(Text, default="")
    # Wave-2: ingest-on-add join. URL sources store the ingested
    # document's file_id here; ingest_status tracks the fetch.
    file_id: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    ingest_status: Mapped[str] = mapped_column(String(16), default="pending")
    ingest_error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class NotebookNote(Base):
    __tablename__ = "notebook_notes"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    notebook_id: Mapped[str] = mapped_column(String(32), ForeignKey("notebooks.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text, default="")
    # Stale-pointers decision (SG-0094/SG-0147, 2026-12-04): provenance
    # only, never dereferenced — no code reads these ids back (the note
    # serializer echoes them; there is no jump-to-source endpoint and
    # no per-message delete route). The note's content is a copy of the
    # message, so when the source chat is deleted the note survives
    # with its origin intact instead of being cleared: the ids record
    # where the note came from, still true history after the chat is
    # gone. Deliberately left in place on chat delete.
    source_chat_id: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    source_message_id: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class ProjectNote(ProjectSourceSettings, Base):
    __tablename__ = "project_notes"

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    note_id: Mapped[str] = mapped_column(ForeignKey("notebook_notes.id", ondelete="CASCADE"), primary_key=True)


class ProjectWebpage(ProjectSourceSettings, Base):
    __tablename__ = "project_webpages"

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("notebook_sources.id", ondelete="CASCADE"), primary_key=True)


class NotebookTransform(Base):
    __tablename__ = "notebook_transforms"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    notebook_id: Mapped[str] = mapped_column(String(32), ForeignKey("notebooks.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(200))
    prompt: Mapped[str] = mapped_column(Text, default="")
    output: Mapped[str] = mapped_column(Text, default="")
    # Stale-pointers decision (SG-0094/SG-0147, 2026-12-04): a
    # historical record of the source ids the transform ran over,
    # never re-read for execution (_context_entries uses the REQUEST's
    # source_ids, not this stored list). When a source is deleted the
    # ids stay as the transform's input record instead of being
    # stripped; the output is a copy that survives the source.
    source_ids: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class NotebookSavedTransform(Base):
    """A reusable named prompt (reusable Transformation). With
    ``apply_default`` set, it runs automatically over each new source
    added to the notebook (best-effort: skipped when no model is
    configured, never a blocking failure)."""
    __tablename__ = "notebook_saved_transforms"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    notebook_id: Mapped[str] = mapped_column(String(32), ForeignKey("notebooks.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(200))
    prompt: Mapped[str] = mapped_column(Text, default="")
    apply_default: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class NotebookInsight(Base):
    """A first-class insight row: model output about one source
    (or about a transform run when source_id is NULL). Insights are
    distinct from notes; ``save-as-note`` promotes one into a note
    with provenance instead of conflating the two."""
    __tablename__ = "notebook_insights"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    notebook_id: Mapped[str] = mapped_column(String(32), ForeignKey("notebooks.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    # Stale-pointers decision (SG-0094/SG-0147, 2026-12-04): provenance
    # only, never dereferenced — the serializer echoes it and
    # save-as-note copies the content without touching it, so when
    # the source is deleted the id stays as the insight's origin
    # record instead of being nulled; the content is a copy that
    # survives the source. No FK by design (see NotebookTransform).
    source_id: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    transform_name: Mapped[str] = mapped_column(String(200), default="")
    content: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class ProjectPlanItem(Base):
    __tablename__ = "project_plan_items"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    milestone_id: Mapped[str | None] = mapped_column(ForeignKey("project_plan_items.id", ondelete="SET NULL"), index=True)
    kind: Mapped[str] = mapped_column(String(12))
    title: Mapped[str] = mapped_column(String(120))
    state: Mapped[str] = mapped_column(String(12))
    checkpoint: Mapped[str] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Chat(Base):
    __tablename__ = "chats"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    title: Mapped[str] = mapped_column(String(255), default="New chat")
    model: Mapped[str] = mapped_column(String(64), default="")
    instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    use_saved_memory: Mapped[bool] = mapped_column(default=True, server_default=true())
    archive_retention_days: Mapped[int | None] = mapped_column(nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # P8-CHAT-2 locked chat: read-only until unlocked (write routes 423).
    locked: Mapped[bool] = mapped_column(default=False, server_default=false())
    group_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    owner_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=True)
    # P7-1: foreign chat import provenance. ``import_source`` is the
    # internal format id ("chatgpt" | "claude" | "gemini"); the
    # fingerprint is a content hash used to deduplicate re-imports for
    # the same owner. Both NULL for chats created in Sangam.
    import_source: Mapped[str | None] = mapped_column(String(32), nullable=True)
    import_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    # Phase 5: rolling conversation summary + topics for cross-session memory.
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    key_topics: Mapped[str | None] = mapped_column(String(500), nullable=True)  # comma-separated
    summarized_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # P7-13: conversation forking tree + manual compaction marker.
    # ``parent_chat_id`` links a branch to the chat it forked from
    # (SET NULL when the parent is deleted — the branch stays a full
    # conversation); ``forked_from_message_id`` is the message the
    # fork point was (plain id, no FK: the source message may be
    # deleted while the branch lives on). ``compacted_through_
    # message_id`` marks manual compaction: history up to and
    # including that message is represented by ``summary`` in future
    # provider prompts instead of being resent verbatim.
    parent_chat_id: Mapped[str | None] = mapped_column(
        ForeignKey("chats.id", ondelete="SET NULL"), nullable=True, index=True)
    forked_from_message_id: Mapped[str | None] = mapped_column(String(12), nullable=True)
    compacted_through_message_id: Mapped[str | None] = mapped_column(String(12), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC),
    )

    messages: Mapped[list["Message"]] = relationship(
        back_populates="chat", cascade="all, delete-orphan", order_by="Message.created_at"
    )

    @classmethod
    def visible_to(cls, user_id: str):
        return or_(
            and_(cls.project_id.is_(None), or_(cls.owner_id.is_(None), cls.owner_id == user_id)),
            and_(cls.project_id.is_not(None), cls.project_id.in_(select(Project.id).where(Project.user_id == user_id))),
        )


class ChatShare(Base):
    """One independently revocable text snapshot per project conversation."""

    __tablename__ = "chat_shares"

    chat_id: Mapped[str] = mapped_column(ForeignKey("chats.id", ondelete="CASCADE"), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    nonce: Mapped[str] = mapped_column(String(32), unique=True)
    content: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)


class DesignProject(Base):
    """Account ownership for a generated Design project on disk.

    The project files live under ``designs/<project_id>/``; this row is
    the only ownership record. A missing row, or a row with
    ``owner_id`` NULL, is a *legacy* project: it predates ownership and
    stays readable by any authenticated account, exactly like legacy
    ownerless chats (``Chat.visible_to``) and uploads
    (``UploadedFile.visible_to``). The first authenticated Code Agent
    write to a legacy project, or an explicit ``POST
    /designs/{project_id}/claim``, records its owner; a project with a
    recorded owner is readable and writable only by that account.
    The table is created by ``Base.metadata.create_all`` on startup, so
    existing installations gain it without a data migration and no
    historic file is rewritten.
    """

    __tablename__ = "design_projects"

    project_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    owner_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))

    @classmethod
    def visible_to(cls, user_id: str):
        """Legacy (ownerless) projects plus the signed-in account's own."""
        return or_(cls.owner_id.is_(None), cls.owner_id == user_id)


class ChatMessageShare(Base):
    """One independently revocable text snapshot of a saved project message."""

    __tablename__ = "chat_message_shares"
    message_id: Mapped[str] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    nonce: Mapped[str] = mapped_column(String(32), unique=True)
    content: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    chat_id: Mapped[str] = mapped_column(ForeignKey("chats.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(16))          # "user" | "assistant" | "system"
    content: Mapped[str] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    file_ids: Mapped[str | None] = mapped_column(String(255), nullable=True)  # comma-separated
    response_time: Mapped[float | None] = mapped_column(nullable=True)  # seconds
    # User quality feedback on assistant messages: "up" | "down" | None.
    # feedback_note holds an optional free-text reason accompanying "down".
    feedback: Mapped[str | None] = mapped_column(String(8), nullable=True)
    feedback_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    # JSON list of MediaAttachment dicts (image/audio), foundation for
    # voice + image-generation integrations. NULL => text-only message.
    media_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Wave-2 message-evidence persistence: JSON lists of the evidence
    # shown in-session (tool calls, citations, artifacts). Previously
    # only role/content survived a reload, so the Inspector only worked
    # in-session. NULL => no evidence recorded for this message.
    tool_calls_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    citations_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    artifacts_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    generation_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    labels_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))

    chat: Mapped["Chat"] = relationship(back_populates="messages")


# P13-PERF: (chat_id, created_at, id) — the trailing id makes the
# index covering for the ordered history page and the count+revision
# summary (10k-message summary 9.58 -> 1.40 ms CPU, seeded). Existing
# databases carry the two-column shape under the same name;
# database.ensure_perf_indexes upgrades it in place.
message_history_index = Index(
    "ix_messages_chat_history", Message.chat_id, Message.created_at, Message.id)
# P13-PERF: the chat list/search ordering (updated_at DESC, id) —
# 5,000-chat list page 1.01 -> 0.14 ms CPU, no temp B-tree sort.
chat_list_index = Index("ix_chats_updated_id", Chat.updated_at.desc(), Chat.id)


class ChatReplyOrigin(Base):
    """Source identity for a copied reply, preserved when the original is removed."""

    __tablename__ = "chat_reply_origins"
    message_id: Mapped[str] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True)
    origin_message_id: Mapped[str] = mapped_column(String(12), index=True)


class ChatGeneratedMedia(Base):
    """Bounded binary output shared by replies that reference it."""

    __tablename__ = "chat_generated_media"
    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(8))
    filename: Mapped[str] = mapped_column(String(96))
    mime_type: Mapped[str] = mapped_column(String(32))
    content: Mapped[bytes] = mapped_column(LargeBinary)


class ChatMediaReference(Base):
    __tablename__ = "chat_media_references"
    message_id: Mapped[str] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True)
    media_id: Mapped[str] = mapped_column(
        ForeignKey("chat_generated_media.id", ondelete="CASCADE"), primary_key=True, index=True)


class ChatGeneratedMediaOwnership(Base):
    """Claimed owner of one chat-generated media blob.

    Legacy migration Phase 2, third category (SG-0094 / SG-0147).
    ``ChatGeneratedMedia`` has no owner column (and no timestamp),
    and the binary blob must never be altered, so a claim cannot
    be recorded on the blob row itself. This table is the claim's
    ownership record instead — one row per claimed blob, created
    by ``Base.metadata.create_all`` on startup (the ``DesignProject``
    precedent), so existing installations gain it with no data
    migration and no historic blob is rewritten. A blob with no
    row here is legacy: it stays servable through any referencing
    chat the requester can see, exactly as before. A blob with a
    row is servable only by the recorded owner (the attachment
    serve route checks this table before returning generated
    bytes). The row is deleted with the blob (FK CASCADE) if the
    blob is ever pruned as unreferenced.
    """

    __tablename__ = "chat_generated_media_ownership"

    media_id: Mapped[str] = mapped_column(
        ForeignKey("chat_generated_media.id", ondelete="CASCADE"), primary_key=True)
    owner_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True)
    claimed_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class ChatReplyFailure(Base):
    """Latest failed replacement the account requested for this saved reply."""

    __tablename__ = "chat_reply_failures"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    message_id: Mapped[str] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True, index=True)
    details_json: Mapped[str] = mapped_column(Text)


class ChatTurnFailure(Base):
    """Latest failed reply for one account and conversation, or a blank Chat."""

    __tablename__ = "chat_turn_failures"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    slot: Mapped[str] = mapped_column(String(12), primary_key=True)
    chat_id: Mapped[str | None] = mapped_column(ForeignKey("chats.id", ondelete="CASCADE"), index=True)
    attempt_id: Mapped[str] = mapped_column(String(12))
    details_json: Mapped[str] = mapped_column(Text)


class UploadedFile(Base):
    __tablename__ = "uploaded_files"
    # FIX16-SPEED: this table had NO index at all — every owner
    # list/search scanned all rows including extracted_text pages
    # (seeded 20,000 files: owner list SCAN ~64 ms/query here).
    __table_args__ = (
        Index("ix_uploaded_files_owner_created",
              "owner_id", "created_at", "id"),
    )

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    owner_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    deletion_pending: Mapped[bool] = mapped_column(default=False, server_default=false())
    filename: Mapped[str] = mapped_column(String(255))
    stored_path: Mapped[str] = mapped_column(String(500))
    extension: Mapped[str] = mapped_column(String(16))
    size_bytes: Mapped[int] = mapped_column(default=0)
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))

    @classmethod
    def visible_to(cls, user_id: str | None, *, include_deleting: bool = False):
        """Uploaded originals are account-owned. Existing records retain their installation scope."""
        scope = cls.owner_id.is_(None) if user_id is None else cls.owner_id.is_(None) | (cls.owner_id == user_id)
        return scope if include_deleting else scope & cls.deletion_pending.is_(False)


class ProviderKey(Base):
    """API keys added from the Settings UI at runtime. Encrypted at rest.

    Per-account since the provider_keys scoping batch (SG-0094 /
    SG-0147): ``user_id`` is the owning account, NULL for legacy
    (pre-scoping) rows, which are unattributed and never resolved —
    see ``backend/provider_keys.py``.

    Phase 7 P7-5 (OmniRoute ADAPT, MIT): an account may hold a POOL
    of keys per provider. ``id`` is the surrogate primary key (the
    old ``(provider_id, user_id)`` composite allowed exactly one);
    each row is one connection with a label, a selection priority
    (lower first, least-recently-used breaks ties), an enabled flag,
    and persisted per-connection health: a 429 benches THIS key
    (``cooldown_until``), an auth-invalid / credits-exhausted key
    goes terminal (``terminal_reason``) and stops being selected
    until the operator re-enters or re-enables it. Legacy rows keep
    ``user_id`` NULL, are never resolved, and stay a code-level
    one-per-provider invariant. OAuth connector tokens and the
    gateway key share this table as single-row pools (primary =
    lowest priority, then oldest).
    """
    __tablename__ = "provider_keys"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    provider_id: Mapped[str] = mapped_column(String(32), index=True)
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=True
    )
    api_key_encrypted: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    label: Mapped[str] = mapped_column(String(80), default="")
    priority: Mapped[int] = mapped_column(Integer, default=0)
    enabled: Mapped[bool] = mapped_column(default=True)
    # Per-connection health (P7-5). ``terminal_reason`` non-NULL means
    # the key will not be selected again until fixed/re-enabled;
    # ``cooldown_until`` benches it until that instant.
    terminal_reason: Mapped[str | None] = mapped_column(String(40), nullable=True)
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    last_error_category: Mapped[str | None] = mapped_column(String(40), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    # --- Hybrids for transparent encrypt/decrypt ---
    @hybrid_property
    def api_key(self) -> str:
        try:
            return decrypt_field(self.api_key_encrypted) if self.api_key_encrypted else ""
        except EncryptionError:
            return ""

    @api_key.setter
    def api_key(self, value: str) -> None:
        self.api_key_encrypted = encrypt_field(value)

    @api_key.expression
    def api_key(cls):
        # Not queryable (encrypted); use provider_id only for lookups
        return func.null()


class ProviderModelLockout(Base):
    """P7-5 per-model lockout: one model locked on one connection.

    A model-scoped failure (model-not-found / access-denied for that
    model, or a model-bucket 429) locks just ``(connection, model)``
    — sibling models on the same key and the same model on sibling
    keys keep serving. ``provider_key_id`` NULL means the operator
    env connection; ``user_id`` scopes it to the account that hit
    the failure (NULL only for legacy/global records, never created
    by the live path). ``locked_until`` NULL = locked until manually
    re-enabled (Settings / routing health); a timestamp = timed
    lockout that lapses on its own.
    """

    __tablename__ = "provider_model_lockouts"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    provider_key_id: Mapped[str | None] = mapped_column(
        ForeignKey("provider_keys.id", ondelete="CASCADE"), index=True, nullable=True
    )
    provider_id: Mapped[str] = mapped_column(String(32), index=True)
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=True
    )
    model_id: Mapped[str] = mapped_column(String(200), index=True)
    reason: Mapped[str] = mapped_column(String(40), default="model_not_found")
    locked_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )


class ProviderRoleDefault(Base):
    """P3-28 (#31 open-notebook, ADAPT): per-account role assignment
    for one provider, written only by a successful auto-assign (test
    first, assign second). ``language_model`` / ``embedding_model``
    are app-side ids (``provider::raw``) so they match
    ``providers.list_models`` output. ``embedding_source`` is
    ``"provider"`` when a provider embedding model was found, else
    ``"local"`` (Sangam's local embedding model).

    Moved here from ``backend/api_routes/providers_routes.py`` in the
    Phase 3 close-out re-baseline: the model lived in the HTTP layer,
    which made ``backend/providers/__init__.py`` import from
    ``api_routes`` and broke the SG-0131 layering guard
    (provider layer must not depend on the HTTP layer). Same Base,
    tablename and columns — no schema change.
    """

    __tablename__ = "provider_role_defaults"

    provider_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    language_model: Mapped[str | None] = mapped_column(String(200), nullable=True, default=None)
    embedding_model: Mapped[str | None] = mapped_column(String(200), nullable=True, default=None)
    embedding_source: Mapped[str] = mapped_column(String(16), default="local")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_salt: Mapped[str] = mapped_column(String(64))
    password_hash: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now(UTC))

    preferences: Mapped["UserPreference | None"] = relationship(
        back_populates="user", cascade="all, delete-orphan", uselist=False
    )
    custom_agents: Mapped[list["CustomAgent"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class UserPreference(Base):
    """Per-user response style preferences (Implementation Plan Phase 4).

    Stored values OVERRIDE the Response Intelligence layer's detected
    user_prefers_concise/user_prefers_detailed signals in chat_stream.
    """

    __tablename__ = "user_preferences"

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    response_style: Mapped[str] = mapped_column(String(16), default="balanced")  # concise|balanced|detailed
    formality: Mapped[str] = mapped_column(String(16), default="neutral")        # casual|neutral|formal
    expertise_level: Mapped[str] = mapped_column(String(16), default="general")  # beginner|general|expert
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now(UTC), onupdate=datetime.now(UTC)
    )
    # Generic JSON blob for the typed settings schema (Phase 2)
    settings_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    user: Mapped["User"] = relationship(back_populates="preferences")


class AgentRun(Base):
    """Agent run history (Phase 3)."""

    __tablename__ = "agent_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(32))  # agent | code-agent | team
    # P8-AGENT-1: which custom agent produced this run (nullable:
    # code-agent/team/manual rows and pre-batch rows have none).
    agent_id: Mapped[str | None] = mapped_column(String(12), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(200))
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="done")
    tokens: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[float] = mapped_column(default=0.0)
    steps_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class Artifact(Base):
    """Typed artifact (Phase 4)."""

    __tablename__ = "artifacts"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    type: Mapped[str] = mapped_column(String(16), default="doc")  # doc | diagram | code | html | design
    language: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))

    versions: Mapped[list["ArtifactVersion"]] = relationship(
        back_populates="artifact", cascade="all, delete-orphan")


class ArtifactVersion(Base):
    """Artifact version history."""

    __tablename__ = "artifact_versions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    artifact_id: Mapped[str] = mapped_column(
        ForeignKey("artifacts.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column()
    content: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))

    artifact: Mapped["Artifact"] = relationship(back_populates="versions")


class ArtifactKVEntry(Base):
    """One key-value entry owned by an artifact mini-app (P7-11).

    Scoped to exactly one artifact and its owner: the bridge in the
    sandboxed preview can only ever reach its own artifact's keys,
    and the API re-checks ownership on every call. ``value_json`` is
    validated JSON text (see backend/artifact_kv.py for caps).
    """

    __tablename__ = "artifact_kv_entries"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    artifact_id: Mapped[str] = mapped_column(
        ForeignKey("artifacts.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(128))
    value_json: Mapped[str] = mapped_column(Text)
    value_bytes: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC))

    __table_args__ = (
        Index("ix_artifact_kv_unique", "artifact_id", "key", unique=True),
    )


class SavedChatArtifact(Base):
    """An account's saved revision of one generated artifact in a reply."""

    __tablename__ = "saved_chat_artifacts"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    message_id: Mapped[str] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True, index=True)
    position: Mapped[int] = mapped_column(primary_key=True)
    revision_id: Mapped[str] = mapped_column(ForeignKey("artifact_versions.id", ondelete="CASCADE"), index=True)


class SavedChatCode(Base):
    """An account's document for one rendered code selection in a saved reply."""

    __tablename__ = "saved_chat_code"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    message_id: Mapped[str] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True, index=True)
    source_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    revision_id: Mapped[str] = mapped_column(ForeignKey("artifact_versions.id", ondelete="CASCADE"), index=True)


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now(UTC))


class PasswordResetToken(Base):
    """One-time password reset token with a 30-minute expiry.

    Tokens are single-use: ``used`` is flipped to ``True`` on successful
    reset so a leaked token cannot be replayed.
    """
    __tablename__ = "password_reset_tokens"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), index=True)
    used: Mapped[bool] = mapped_column(default=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now(UTC))


class AnalyticsEvent(Base):
    """Local-first usage event (the analytics feed-style, opt-in via FEATURE_ANALYTICS).

    Only aggregate-friendly data is stored: event type + small JSON
    properties. No message content, no prompts — ever.
    """

    __tablename__ = "analytics_events"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    event_type: Mapped[str] = mapped_column(String(64), index=True)
    properties: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now(UTC), index=True)


class CustomAgent(Base):
    """User-defined agent configuration (Agent Hub, Phase 3)."""

    __tablename__ = "custom_agents"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    system_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    model_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    tool_names: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON list
    max_steps: Mapped[int] = mapped_column(default=8)
    # 'default'     -> engine default gates (sensitive tools ask)
    # 'automatic'   -> never ask for approval
    # 'always_ask'  -> approve every tool call
    approval_policy: Mapped[str] = mapped_column(String(20), default="default")
    # 0 = no limit; otherwise a rough USD budget for each run of this agent
    cost_budget: Mapped[float] = mapped_column(default=0.0)
    # P3-33: expose this agent as an MCP server (per-agent toggle,
    # default off). When False the /mcp/agents/{id} endpoint answers
    # 404 and never runs the agent. No Alembic revision in this batch
    # (coordinator adds one afterwards if this column lands).
    mcp_enabled: Mapped[bool] = mapped_column(default=False)
    # P8-AGENT-1: bound skills (JSON ids), tags, suggested prompts,
    # and a config version bumped on every saved change (history in
    # custom_agent_versions). approval_policy also gains 'read_only'.
    skill_names: Mapped[str | None] = mapped_column(Text, nullable=True)
    tags: Mapped[str | None] = mapped_column(Text, nullable=True)
    suggested_prompts: Mapped[str | None] = mapped_column(Text, nullable=True)
    config_version: Mapped[int] = mapped_column(default=1)
    # P8-AGENT-2 workspace-agent shape: initials avatar (no uploaded
    # image), colour + background presets, a TTS voice id (a name the
    # voice layer already knows — never a cloned voice), and opt-in
    # share-link visibility. Sharing is off by default; the token is
    # minted only when the owner turns link sharing on and is cleared
    # when they turn it off (revoke = off, or rotate for a fresh link).
    avatar_initials: Mapped[str | None] = mapped_column(String(4), nullable=True)
    avatar_color: Mapped[str | None] = mapped_column(String(16), nullable=True)
    background: Mapped[str | None] = mapped_column(String(32), nullable=True)
    voice_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    share_visibility: Mapped[str] = mapped_column(String(16), default="private")
    share_token: Mapped[str | None] = mapped_column(
        String(80), nullable=True, unique=True, index=True)  # FIX5-SEC: sha256:<hex> at rest
    # SB-08: agent share links expire like note/chat links. A link
    # with no expiry (minted before SB-08) is dead, not eternal —
    # the owner shares again for a fresh dated link.
    share_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now(UTC), onupdate=datetime.now(UTC)
    )

    user: Mapped["User"] = relationship(back_populates="custom_agents")


class CustomAgentVersion(Base):
    """One saved config snapshot of a custom agent (P8-AGENT-1).

    Written on create/update/restore; restore copies a snapshot back
    as a new version (history is append-only, never rewritten).
    """

    __tablename__ = "custom_agent_versions"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    agent_id: Mapped[str] = mapped_column(
        ForeignKey("custom_agents.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column()
    snapshot_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC))

    __table_args__ = (
        Index("ix_agent_version_unique", "agent_id", "version", unique=True),
    )


class CustomAgentKnowledgeSource(Base):
    """One knowledge source attached to a custom agent (SG-0720, D-WF2-2).

    ``kind`` is file | project | notebook; ``ref`` is the source id.
    ``user_id`` is the denormalised owner (the attaching account) so
    scoping never needs a join back to the agent. Attach requires the
    source to be owned by the caller — legacy-visible files are NOT
    attachable (the RAG owner-or-linked rule is a retrieval rule, not
    an attachment rule). Deleting the agent cascades its sources.
    """

    __tablename__ = "custom_agent_knowledge_sources"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    agent_id: Mapped[str] = mapped_column(
        ForeignKey("custom_agents.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # file | project | notebook
    ref: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))

    __table_args__ = (
        Index("ix_agent_knowledge_unique", "agent_id", "kind", "ref", unique=True),
    )


class CustomAgentDiaryEntry(Base):
    """One entry in an agent's own diary/home (P8-AGENT-2).

    The agent's persistent home: notes the owner writes, decisions,
    and automatic run summaries. The newest entries ride in the run
    system prompt (capped), so the agent remembers its own history
    across runs. Owner-scoped; deleting the agent cascades.
    """

    __tablename__ = "custom_agent_diary_entries"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    agent_id: Mapped[str] = mapped_column(
        ForeignKey("custom_agents.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="note")  # note|run|decision
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC))


class ModelSkillBinding(Base):
    """Skills bound to a model id for one account (P8-AGENT-2).

    Distinct from per-agent bindings: whenever an agent run resolves
    to this model, these skills join the run's bound skills (union,
    de-duplicated). References only — a bound-but-uninstalled skill
    is reported missing at run time, never fetched.
    """

    __tablename__ = "model_skill_bindings"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True)
    model_id: Mapped[str] = mapped_column(String(128), index=True)
    skill_names: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON list
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC))

    __table_args__ = (
        Index("ix_model_skill_binding_unique", "user_id", "model_id", unique=True),
    )


class SavedPrompt(Base):
    """One saved prompt in the caller's personal prompt library (SG-0722, D-WF2-5).

    ``category`` is a free-form short label (default "general");
    ``tags`` is a JSON list of short labels. ``use_count`` counts
    "Use in chat" insertions via POST /prompts/{id}/use.
    """

    __tablename__ = "saved_prompts"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(64), default="general")
    tags: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON list
    use_count: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC)
    )


class BriefingDelivery(Base):
    """One delivered scheduled briefing (SG-0724, D-WF2-8).

    A briefing is a deterministic monitored-updates digest (no model
    call): the digest text is delivered as an assistant message in
    ``chat_id`` and recorded here so the Automations UI can list past
    deliveries per automation. A model-written narrative summary would
    need a live provider and is out of scope (BLOCKED).
    """

    __tablename__ = "briefing_deliveries"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    automation_id: Mapped[str] = mapped_column(
        ForeignKey("automations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text, default="")
    chat_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class Notification(Base):
    """One durable scheduled-task notification (SG-0647, D-SN-7).

    The inbox record for the delivery guarantee: exactly one row per
    scheduled-task execution (automation run, workflow run), recorded
    in the same transaction as the run's terminal state, even when the
    run fails. ``dedup_key`` is unique — a second recording attempt
    for the same execution is a no-op (see
    ``notifications.record_notification``) — so retries can never
    duplicate a notification, and reconciliation can backfill a
    missing one under the same key. ``read`` is the inbox state; the
    row itself is never deleted by recording. Live external delivery
    (email/push) is out of scope: this row + its ``security_audit``
    row IS the guarantee.
    """

    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    dedup_key: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)  # automation_* | workflow_*
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    source_type: Mapped[str] = mapped_column(String(32), index=True)  # automation | workflow
    source_id: Mapped[str] = mapped_column(String(32), index=True)
    run_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    read: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class BackgroundTurn(Base):
    """One detached chat turn (P7-13 background responses).

    The turn runs server-side independent of any browser connection:
    the user message is persisted when the turn starts, the assistant
    reply is appended to the chat when it finishes, and a deduped
    Notification row announces completion. Turns for one chat run
    strictly in creation order (queued follow-ups); ``steer_json``
    holds mid-run steering messages not yet consumed by the loop.
    Status: queued | running | done | failed | cancelled |
    interrupted (was running when the process stopped — reconciled
    honestly, never silently re-run).
    """

    __tablename__ = "background_turns"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    chat_id: Mapped[str] = mapped_column(
        ForeignKey("chats.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True)
    model: Mapped[str] = mapped_column(String(200), default="")
    content: Mapped[str] = mapped_column(Text)
    use_tools: Mapped[bool] = mapped_column(default=False)
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    steer_json: Mapped[str] = mapped_column(Text, default="[]")
    result_message_id: Mapped[str | None] = mapped_column(String(12), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class ProjectMember(Base):
    """One account granted access to a project (SG-0732, D-WF2-10).

    Membership grants access, never ownership: ``projects.user_id``
    never changes, there is no admin role, and revocation is checked
    per request (no cached grants). Roles: viewer = GET project /
    search / export; editor = viewer + PUT /projects/{id} restricted
    to name/instructions/default_model. All other writes stay
    owner-only. RAG visibility is NOT widened for members.
    """

    __tablename__ = "project_members"

    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(String(16), default="viewer")  # viewer | editor
    granted_by: Mapped[str] = mapped_column(String(12))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class Automation(Base):
    """Scheduled automation (Phase 5)."""

    __tablename__ = "automations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    trigger: Mapped[str] = mapped_column(String(64))  # hourly|daily|weekly|cron
    action: Mapped[str] = mapped_column(String(32))  # agent|chat
    config_json: Mapped[str] = mapped_column(Text, default="{}")
    enabled: Mapped[bool] = mapped_column(default=True)
    last_run: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    next_run: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    # P7-10 programmable automations: optional end date (after it the
    # automation disables itself instead of firing), the persisted
    # check state (last value hash/excerpt/condition — the cheap check
    # compares against this so the model runs only on change), and run
    # counters backing the max-runs / max-model-runs caps.
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    check_state_json: Mapped[str] = mapped_column(Text, default="{}")
    total_runs: Mapped[int] = mapped_column(default=0)
    model_runs: Mapped[int] = mapped_column(default=0)
    # P22-AUTO-AGENT: durable run lease — the token of the process
    # currently executing this automation and its last heartbeat
    # (naive UTC, like last_run). The claim is one conditional UPDATE,
    # so two Sangam processes sharing one database cannot run the
    # same automation at once; a lease whose heartbeat is older than
    # the TTL belongs to a crashed/hung holder and may be taken over.
    running_token: Mapped[str | None] = mapped_column(
        String(64), nullable=True)
    running_since: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True)


class AutomationRun(Base):
    """One execution of an automation (P7-10 run history).

    Recorded for every execution — changed, unchanged, baseline,
    failed, expired, capped, budget-blocked — with the check state
    before/after and a bounded diff, so the history shows exactly
    why the model did or did not run. ``model_invoked`` is the
    no-silent-spend evidence: unchanged checks record False.
    """

    __tablename__ = "automation_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    automation_id: Mapped[str] = mapped_column(
        ForeignKey("automations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(24), index=True)
    changed: Mapped[bool] = mapped_column(default=False)
    model_invoked: Mapped[bool] = mapped_column(default=False)
    state_before_json: Mapped[str] = mapped_column(Text, default="{}")
    state_after_json: Mapped[str] = mapped_column(Text, default="{}")
    diff_text: Mapped[str] = mapped_column(Text, default="")
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC), index=True)

class Workflow(Base):
    """Visual DAG workflow (Phase 3, all-in-one plan).

    definition_json: {"nodes": [{"id", "type", "config", "retries",
    "timeout_seconds"}], "edges": [{"from", "to"}]}. Node types are
    a closed set (text, transform, retrieve, memory_save, http_fetch)
    — there is deliberately no arbitrary-code node.
    """

    __tablename__ = "workflows"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    definition_json: Mapped[str] = mapped_column(Text, default="{}")
    version: Mapped[int] = mapped_column(default=1)
    trigger: Mapped[str] = mapped_column(String(64), default="manual")  # manual | hourly | daily | weekly | cron
    webhook_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    webhook_secret: Mapped[str | None] = mapped_column(String(255), nullable=True)  # FIX5-SEC: enc:v1:<fernet>
    enabled: Mapped[bool] = mapped_column(default=True)
    # SB-02: the owner's arming acknowledgement, bound to the exact
    # send effects (effect_kernel.workflow_effect_binding). Execution
    # re-verifies it before any send step fires; NULL (legacy armed
    # rows, agent-armed, restored/imported) fails closed for sends.
    effect_ack_hash: Mapped[str | None] = mapped_column(
        String(64), nullable=True)
    next_run: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class WorkflowRun(Base):
    """One execution of a workflow. node_results_json maps node id ->
    {status: succeeded|failed|skipped, output, error, attempts}.
    A failed run's failed node entry is its dead letter: the run is
    kept, the error is recorded, and replay re-runs from the input.

    Statuses: pending|running|succeeded|failed|awaiting_input|paused|
    cancelled|interrupted. ``paused``/``awaiting_input``/``failed``/
    ``interrupted`` runs are resumable from their checkpoint (resume
    reuses succeeded nodes, never re-executes them); ``cancelled`` is
    terminal. ``interrupted`` is written by startup reconciliation
    for runs left ``running`` when the process died (D-WF-5).
    """

    __tablename__ = "workflow_runs"

    # P19-AUTO-AGENT: idempotency is enforced, not just checked.
    # The partial unique index covers exactly the dedupe-eligible
    # rows (finished or in-flight, carrying a real key), so two
    # concurrent requests with one key cannot both insert — the
    # loser returns the winner's run. Deliberately excluded:
    # resume-scope keys (every resume of one logical run reuses the
    # inherited scope) and cancelled/interrupted rows (a retry after
    # those is a genuine new attempt and frees the key). The second
    # index allows one live resume per parent run, so a double-click
    # resume cannot execute the remaining steps twice; a settled
    # (failed/succeeded/cancelled) resume frees the parent again.
    __table_args__ = (
        Index(
            "ix_workflow_runs_idempotency_unique",
            "workflow_id", "idempotency_key", unique=True,
            sqlite_where=text(
                "idempotency_key IS NOT NULL "
                "AND idempotency_key <> '' "
                "AND idempotency_key NOT LIKE 'sangam-resume-scope:%' "
                "AND status IN ('pending', 'running', 'paused', "
                "'awaiting_input', 'succeeded', "
                "'succeeded_with_errors', 'failed')"),
            postgresql_where=text(
                "idempotency_key IS NOT NULL "
                "AND idempotency_key <> '' "
                "AND idempotency_key NOT LIKE 'sangam-resume-scope:%' "
                "AND status IN ('pending', 'running', 'paused', "
                "'awaiting_input', 'succeeded', "
                "'succeeded_with_errors', 'failed')")),
        Index(
            "ix_workflow_runs_live_resume_unique",
            "replay_of", unique=True,
            sqlite_where=text(
                "replay_of IS NOT NULL "
                "AND idempotency_key LIKE 'sangam-resume-scope:%' "
                "AND status IN ('pending', 'running', 'paused', "
                "'awaiting_input')"),
            postgresql_where=text(
                "replay_of IS NOT NULL "
                "AND idempotency_key LIKE 'sangam-resume-scope:%' "
                "AND status IN ('pending', 'running', 'paused', "
                "'awaiting_input')")),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflows.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending|running|succeeded|failed|awaiting_input|paused|cancelled|interrupted
    input_json: Mapped[str] = mapped_column(Text, default="{}")
    output_json: Mapped[str] = mapped_column(Text, default="{}")
    node_results_json: Mapped[str] = mapped_column(Text, default="{}")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    replay_of: Mapped[str | None] = mapped_column(String(32), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class WorkflowRunEvent(Base):
    """One lifecycle transition or human decision for a workflow run
    (D-WF-6, SG-0640 audit trail).

    Events: run.started, run.paused, run.resumed, run.cancelled,
    run.redirected, run.awaiting_input, run.interrupted,
    run.succeeded, run.failed. Per-node outcomes are NOT duplicated
    here — they live in WorkflowRun.node_results_json (persisted
    incrementally); together the event log + node results are the
    complete action-and-decision trail, each entry carrying the actor
    (user_id) and timestamp. Owner-scoped like the run itself.
    """

    __tablename__ = "workflow_run_events"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(32), index=True)
    workflow_id: Mapped[str] = mapped_column(String(32), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    event: Mapped[str] = mapped_column(String(64))
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class ToolPermission(Base):
    """One persisted per-tool permission choice (D-WF-9, SG-0639).

    ``choice`` is one of "ask" | "allow_always" | "deny_always".
    "Allow once" is deliberately NOT stored: it is the per-call
    approval decision in the agent loop. Precedence in
    RiskPolicy.evaluate: blacklist deny > deny_always > allow_always
    > whitelist > policy default — a stored allow never skips a
    blacklist denial. One row per (user, tool); setting a choice
    upserts. Owner-scoped: only the owning account reads/writes it.
    """

    __tablename__ = "tool_permissions"
    # FIX6-REL: the one-row-per-(user, tool) contract is now a DB
    # unique index, not only writer discipline (FIX5 leftover).
    # Existing databases are deduped safest-first at startup
    # (database._dedupe_tool_permissions) before create_all can
    # build this index, and by the f6rel Alembic revision.
    __table_args__ = (
        Index("ix_tool_permissions_user_tool_unique",
              "user_id", "tool", unique=True),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    tool: Mapped[str] = mapped_column(String(64), index=True)
    choice: Mapped[str] = mapped_column(String(16), default="ask")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class OpenAPIToolServer(Base):
    """One imported OpenAPI tool server (P7-12), owner-scoped.

    ``operations_json`` holds the parsed operations (method/path/
    params/tier/enabled + tool parameter schema) — the spec itself is
    not retained. The auth secret is Fernet-encrypted
    (``security.encrypt_field``) and never returned by the API.
    ``allow_private_host`` is the explicit per-server opt-in that lets
    the SSRF guard accept a local/LAN base host.
    """

    __tablename__ = "openapi_tool_servers"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    spec_url: Mapped[str] = mapped_column(Text, default="")
    base_url: Mapped[str] = mapped_column(Text)
    auth_type: Mapped[str] = mapped_column(String(24), default="none")
    auth_name: Mapped[str] = mapped_column(String(100), default="")
    auth_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    allow_private_host: Mapped[bool] = mapped_column(default=False)
    enabled: Mapped[bool] = mapped_column(default=True)
    operations_json: Mapped[str] = mapped_column(Text, default="[]")
    last_test_json: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC))


class MediaJob(Base):
    """Observable media worker job (Phase 4).

    kind: transcribe | tts | dub | image. result_json holds the
    job-specific result (transcript text, audio media_id/url, or
    image attachments). Jobs run as background tasks; status is
    pollable via the API and mirrored onto the Phase 0 RunStore so
    they also appear in the Runs centre.
    """

    __tablename__ = "media_jobs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending|running|awaiting_approval|succeeded|failed|cancelled
    input_json: Mapped[str] = mapped_column(Text, default="{}")
    result_json: Mapped[str] = mapped_column(Text, default="{}")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class ArenaResult(Base):
    """Arena vote: which model won a comparison (Phase 6.4c)."""

    __tablename__ = "arena_results"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    prompt: Mapped[str] = mapped_column(String(500))
    winner_model: Mapped[str] = mapped_column(String(200))
    loser_model: Mapped[str] = mapped_column(String(200))
    models_compared: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class BlindPreference(Base):
    """Blind-comparison pick: which model won a blind pairwise run (P3-35).

    Kept apart from ``ArenaResult`` on purpose (D-P335-7): a blind
    pairwise pick and an open Arena vote are different signals — the
    blind pick is a per-account routing preference signal, and mixing
    the two would pollute both leaderboards. One row per pick; the
    winner/loser are the REAL model ids, resolved server-side from
    the blind run's letter mapping at vote time, so the stored row
    never passes through the client as a letter.
    """

    __tablename__ = "blind_preferences"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    prompt: Mapped[str] = mapped_column(String(500))
    winner_model: Mapped[str] = mapped_column(String(200))
    loser_model: Mapped[str] = mapped_column(String(200))
    models_compared: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class EvalTask(Base):
    """A user-approved evaluation task (SG-0718, D-EVAL-9).

    Creating a task is not approval to spend provider calls on it:
    tasks are created ``approved=False`` and only run after an
    explicit approve. ``expected_contains`` is the verbatim string a
    reply must contain to pass (optional).
    """

    __tablename__ = "eval_tasks"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    prompt: Mapped[str] = mapped_column(Text)
    expected_contains: Mapped[str | None] = mapped_column(String(500), nullable=True)
    approved: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class EvalResult(Base):
    """One scored model run against an eval task (SG-0718)."""

    __tablename__ = "eval_results"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    task_id: Mapped[str] = mapped_column(ForeignKey("eval_tasks.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    model: Mapped[str] = mapped_column(String(200))
    score: Mapped[float] = mapped_column(default=0.0)
    passed: Mapped[bool] = mapped_column(default=False)
    reply: Mapped[str] = mapped_column(Text, default="")
    checks_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class DataAnalysisDataset(Base):
    """Owner-scoped dataset for the data-analysis workspace (SG-0701–SG-0710).

    Created from pasted CSV text (bounded: 1 MB / 10,000 rows / 50
    columns, enforced by the engine). File-backed datasets (pick an
    owned uploaded CSV) are a recorded follow-up, not stored here.
    """

    __tablename__ = "data_analysis_datasets"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    csv_text: Mapped[str] = mapped_column(Text)
    source_sha256: Mapped[str] = mapped_column(String(64))
    row_count: Mapped[int] = mapped_column(default=0)
    columns_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class DataAnalysisRun(Base):
    """One stepwise analysis run over a dataset (SG-0701–SG-0710).

    ``spec_json`` is the run spec (ops + optional claim); ``method_json``
    records method, parameters and assumptions for reproducibility
    (SG-0707); ``steps_json`` holds per-step status + partial results so
    the frontend can poll live progress (SG-0710); ``result_json`` holds
    the full deterministic result once the run is done, and
    ``result_sha256`` lets a rerun prove it reproduced the same result.
    Status: running | done | failed.
    """

    __tablename__ = "data_analysis_runs"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    dataset_id: Mapped[str] = mapped_column(
        ForeignKey("data_analysis_datasets.id", ondelete="CASCADE"), index=True)
    spec_json: Mapped[str] = mapped_column(Text, default="{}")
    method_json: Mapped[str] = mapped_column(Text, default="{}")
    status: Mapped[str] = mapped_column(String(16), default="running")
    steps_json: Mapped[str] = mapped_column(Text, default="{}")
    result_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    result_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


# ---------------------------------------------------------------------------
# P3-32: prompt IDE (workbench) + LLMOps annotations (Dify ADAPT).
#
# Gap verified by reading code (D-P332-1): /api/compare/* already runs
# one prompt against 2-4 models side by side, and SavedPrompt already
# stores prompts — but compare runs are never persisted, the compare
# seam reports no token counts, SavedPrompt PUT overwrites in place
# (no version history), and nothing records thumbs-up/down on outputs.
# These three tables are the gap: versioned prompt snapshots, saved
# comparison records, and per-account annotations. No Alembic revision
# here by design — the coordinator adds one afterwards if new tables
# land (P3-8/P3-16/P3-21/P3-28 lesson); fresh databases get them via
# Base.metadata.create_all.
# ---------------------------------------------------------------------------


class PromptVersion(Base):
    """One immutable snapshot of a saved prompt (P3-32, D-P332-2).

    POST /prompts/{id}/versions snapshots the CURRENT SavedPrompt row
    as the next version number, then updates the row to the new body —
    so version N always holds the exact bytes the prompt had before
    that save. Old versions are never edited or deleted except by
    deleting the prompt itself (CASCADE).
    """

    __tablename__ = "prompt_versions"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    prompt_id: Mapped[str] = mapped_column(
        ForeignKey("saved_prompts.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(default=1)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(64), default="general")
    tags: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON list
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))

    __table_args__ = (
        Index("ix_prompt_version_unique", "prompt_id", "version", unique=True),
    )


class WorkbenchRun(Base):
    """One saved prompt-workbench comparison run (P3-32, D-P332-2).

    The run itself is executed through the existing compare seam
    (``compare_routes.compare_models``); this row only persists the
    result so the user can reopen it. ``results_json`` is a JSON list
    of per-model legs: {model, output, elapsed_s, tokens_est, error}.
    ``tokens_est`` is an estimate (≈ chars/4 over prompt + output) —
    the compare seam reports no provider usage, so no token count
    here is ever presented as provider-reported (see
    prompt_ide_routes._estimate_tokens).
    """

    __tablename__ = "workbench_runs"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    prompt_id: Mapped[str | None] = mapped_column(
        ForeignKey("saved_prompts.id", ondelete="SET NULL"), nullable=True, index=True)
    prompt_text: Mapped[str] = mapped_column(Text)
    models_json: Mapped[str] = mapped_column(Text, default="[]")  # JSON list[str]
    results_json: Mapped[str] = mapped_column(Text, default="[]")  # JSON list[dict]
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))


class RunAnnotation(Base):
    """One per-account thumbs-up/down + note on a run output (P3-32, D-P332-3).

    ``target_type`` is ``workbench_run`` (one leg of a saved
    comparison run, ``model`` names the leg) or ``chat_turn`` (one
    assistant Message, ``model`` is the message's model or "").
    ``rating`` is +1 (good) or -1 (bad). One row per
    (user, target_type, target_id, model) — re-rating upserts. The
    dataset view (GET /prompt-ide/dataset) joins these onto saved
    workbench legs; unrated legs are the ones with no row.
    """

    __tablename__ = "run_annotations"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    target_type: Mapped[str] = mapped_column(String(32), index=True)
    target_id: Mapped[str] = mapped_column(String(64), index=True)
    model: Mapped[str] = mapped_column(String(200), default="")
    rating: Mapped[int] = mapped_column(default=0)  # +1 good | -1 bad
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC)
    )

    __table_args__ = (
        Index("ix_annotation_unique", "user_id", "target_type", "target_id", "model", unique=True),
    )


# FIX17-SPEED: composite indexes for the scan/sort-bound list and
# poll queries (seeded 20,000-row probes, throttled VM; see
# tests/test_fix17_speed.py). The single-column indexes these
# tables already had forced a temp B-tree sort over every row the
# owner ever made (media-jobs list ~85 ms, notifications inbox
# ~8.3 ms) or a full scan in updated_at order for a project chat
# list (~90 ms). Module-level Index objects (the chat_list_index
# precedent) so the classes above stay untouched; create_all
# builds any missing index on an existing database at startup
# (_create_all_if_needed), and the f17spd Alembic revision mirrors
# these exactly.
Index("ix_chats_project_updated", Chat.project_id,
      Chat.updated_at.desc(), Chat.id)
Index("ix_chats_owner_created", Chat.owner_id, Chat.created_at, Chat.id)
Index("ix_notifications_user_created", Notification.user_id,
      Notification.created_at.desc(), Notification.id)
Index("ix_notifications_user_read_created", Notification.user_id,
      Notification.read, Notification.created_at.desc(), Notification.id)
Index("ix_background_turns_chat_user_created", BackgroundTurn.chat_id,
      BackgroundTurn.user_id, BackgroundTurn.created_at.desc(),
      BackgroundTurn.id.desc())
Index("ix_background_turns_user_status", BackgroundTurn.user_id,
      BackgroundTurn.status)
Index("ix_project_members_user_project", ProjectMember.user_id,
      ProjectMember.project_id)
Index("ix_media_jobs_user_created", MediaJob.user_id,
      MediaJob.created_at.desc(), MediaJob.id)
Index("ix_agent_runs_user_created", AgentRun.user_id,
      AgentRun.created_at.desc(), AgentRun.id)
Index("ix_automation_runs_automation_created",
      AutomationRun.automation_id, AutomationRun.created_at.desc(),
      AutomationRun.id)
Index("ix_workflow_runs_workflow_started", WorkflowRun.workflow_id,
      WorkflowRun.started_at.desc(), WorkflowRun.id)
Index("ix_workflow_runs_user_started", WorkflowRun.user_id,
      WorkflowRun.started_at.desc(), WorkflowRun.id.desc())
