"""durable_conversation_models.py — P40-PERF: the durable_conversations tables, light.

These 1 table(s) were defined in ``backend.durable_conversations``
(8 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38/P39-PERF precedent); ``backend.durable_conversations`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

from datetime import UTC, datetime

from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class DurableConversation(Base):
    """One durable conversation checkpoint (one row per run).

    ``messages_json`` is the loop's message history for ``run_id``
    (list of ``{"role", "content", ...}`` dicts, sanitised on save).
    ``turns`` counts the assistant messages — a cheap "how far did
    this run get" without parsing the JSON. A checkpoint is owned by
    one account: loads are owner-scoped, so another account's run id
    is a miss. No foreign key to ``agent_runs`` (the durable_tasks
    precedent): a checkpoint outlives nothing and is deleted with
    its run only when the caller asks.
    """

    __tablename__ = "durable_conversations"

    run_id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    messages_json: Mapped[str] = mapped_column(Text, default="[]")
    turns: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC))
