"""
memory/models.py — memory record model (Sangam-native).

Three memory kinds:
- EPISODIC:   things that happened ("user corrected the deployment steps")
- SEMANTIC:   durable facts about the user ("user's dog is named Biscuit")
- PROCEDURAL: how the user likes things done ("user prefers concise answers")
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum


class MemoryKind(StrEnum):
    EPISODIC = "episodic"
    SEMANTIC = "semantic"
    PROCEDURAL = "procedural"


# P8-MEM-1: scope is a privacy boundary (rooms are only browsing).
# personal = general chats; project = that project only; chat = that
# chat only. Legacy records carry no scope metadata and read as
# personal/active, which is exactly how they behaved before.
MEMORY_SCOPES = ("personal", "project", "chat")
MEMORY_STATUSES = ("active", "pending", "rejected")
MEMORY_ORIGINS = ("manual", "auto", "llm", "import", "sweep", "summary", "agent", "legacy")


def clean_scope(value: object) -> str:
    return value if value in MEMORY_SCOPES else "personal"


def clean_status(value: object) -> str:
    return value if value in MEMORY_STATUSES else "active"


@dataclass
class MemoryRecord:
    id: str
    content: str
    kind: MemoryKind = MemoryKind.EPISODIC
    chat_id: str = ""
    user_id: str = ""
    importance: float = 0.4          # 0.0–1.0; drives retention + ranking
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    last_accessed: datetime = field(default_factory=lambda: datetime.now(UTC))
    access_count: int = 0
    # Phase 7: rooms/drawers for browsable hierarchy
    room: str = "default"            # Top-level container (e.g. "work", "personal")
    drawer: str = "general"          # Sub-container within a room
    # Deep-memory: memory-op additive extraction links a new memory to
    # the existing memories it extends (real ids; the extractor prompt
    # only ever sees small remapped ints, never these ids).
    linked_memory_ids: list[str] = field(default_factory=list)
    # P8-MEM-1 scoped/provenance fields (Chroma metadata scalars;
    # legacy rows default to personal/active/legacy on read).
    scope: str = "personal"
    project_id: str = ""
    status: str = "active"          # active | pending (quarantine) | rejected
    source_quote: str = ""          # verbatim words this came from (capped)
    source_message_id: str = ""
    origin: str = "legacy"          # manual | auto | llm | import | sweep | summary | agent | legacy
    confidence: float = 0.0         # extractor confidence 0..1 (0 = unstated)
    valid_from: str = ""            # ISO date/datetime, "" = always
    valid_until: str = ""           # ISO date/datetime, "" = no expiry
    # Retrieval-time only (not persisted):
    similarity: float = 0.0
    score: float = 0.0
    # Phase 3 P3-67: which rung of the three-mode recall ladder
    # served this record — "semantic" | "fts" | "keyword" | "none".
    # Set by recall_with_mode; plain recall() leaves it empty.
    retrieval_mode: str = ""

    def to_metadata(self) -> dict:
        """ChromaDB metadata (values must be str/int/float/bool)."""
        return {
            "kind": self.kind.value,
            "chat_id": self.chat_id,
            "user_id": self.user_id,
            "importance": float(max(0.0, min(1.0, self.importance))),
            "created_at": self.created_at.isoformat(),
            "last_accessed": self.last_accessed.isoformat(),
            "access_count": int(self.access_count),
            "room": self.room,
            "drawer": self.drawer,
            # Chroma metadata must be scalar: ids ride as a comma string.
            "linked_memory_ids": ",".join(self.linked_memory_ids)[:1000],
            "scope": clean_scope(self.scope),
            "project_id": self.project_id,
            "status": clean_status(self.status),
            "source_quote": (self.source_quote or "")[:500],
            "source_message_id": self.source_message_id,
            "origin": self.origin if self.origin in MEMORY_ORIGINS else "legacy",
            "confidence": float(max(0.0, min(1.0, self.confidence))),
            "valid_from": self.valid_from,
            "valid_until": self.valid_until,
        }

    @classmethod
    def from_chroma(
        cls,
        id: str,
        document: str,
        metadata: dict | None,
        distance: float | None = None,
    ) -> "MemoryRecord":
        meta = metadata or {}
        kind_raw = str(meta.get("kind", "episodic"))
        try:
            kind = MemoryKind(kind_raw)
        except ValueError:
            kind = MemoryKind.EPISODIC

        def _dt(value: object, fallback: datetime) -> datetime:
            if isinstance(value, str):
                try:
                    parsed = datetime.fromisoformat(value)
                except ValueError:
                    return fallback
                # RI-A: undo-restore writes naive-UTC stamps while
                # fresh saves write offset-aware ones; mixing them
                # crashed the list sort and emptied the whole
                # memory list silently. Naive means UTC here.
                return (parsed if parsed.tzinfo
                        else parsed.replace(tzinfo=UTC))
            return fallback

        now = datetime.now(UTC)
        record = cls(
            id=id,
            content=document or "",
            kind=kind,
            chat_id=str(meta.get("chat_id", "")),
            user_id=str(meta.get("user_id", "")),
            importance=float(meta.get("importance", 0.4)),
            created_at=_dt(meta.get("created_at"), now),
            last_accessed=_dt(meta.get("last_accessed"), now),
            access_count=int(meta.get("access_count", 0) or 0),
            room=str(meta.get("room", "default")),
            drawer=str(meta.get("drawer", "general")),
            linked_memory_ids=[
                p.strip() for p in str(meta.get("linked_memory_ids", "")).split(",")
                if p.strip()
            ],
            scope=clean_scope(meta.get("scope", "personal")),
            project_id=str(meta.get("project_id", "")),
            status=clean_status(meta.get("status", "active")),
            source_quote=str(meta.get("source_quote", "")),
            source_message_id=str(meta.get("source_message_id", "")),
            origin=(str(meta.get("origin", "legacy"))
                    if str(meta.get("origin", "legacy")) in MEMORY_ORIGINS
                    else "legacy"),
            confidence=float(meta.get("confidence", 0.0) or 0.0),
            valid_from=str(meta.get("valid_from", "")),
            valid_until=str(meta.get("valid_until", "")),
        )
        if distance is not None:
            # ChromaDB default space is squared L2; map to a 0..1 similarity.
            record.similarity = max(0.0, min(1.0, 1.0 - float(distance)))
        return record


def _parse_when(value: str) -> datetime | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def memory_in_scope(
    record: MemoryRecord,
    *,
    scope: str = "personal",
    project_id: str = "",
    chat_id: str = "",
    include_pending: bool = False,
    now: datetime | None = None,
) -> bool:
    """Pure recall-visibility predicate (P8-MEM-1).

    A record is recallable in a context only when its scope matches
    that context (personal records never enter project recall and
    project records never leave their project; chat records stay in
    their chat), it is active (pending quarantine / rejected records
    are excluded unless explicitly included for management), and the
    current time is inside its validity window. Unparsable validity
    bounds are ignored rather than hiding a memory on bad metadata.
    """
    if record.status != "active" and not include_pending:
        return False
    if record.status == "rejected":
        return False
    want = clean_scope(scope)
    if want == "project":
        if record.scope != "project" or not project_id \
                or record.project_id != project_id:
            return False
    elif want == "chat":
        if record.scope == "chat":
            if not chat_id or record.chat_id != chat_id:
                return False
        elif record.scope != "personal":
            return False
    else:  # personal context
        if record.scope != "personal":
            return False
    moment = now or datetime.now(UTC)
    start = _parse_when(record.valid_from)
    if start is not None and moment < start:
        return False
    end = _parse_when(record.valid_until)
    if end is not None and moment > end:
        return False
    return True
