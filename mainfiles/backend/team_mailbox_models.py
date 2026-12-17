"""team_mailbox_models.py — P39-PERF: the team_mailbox tables, light.

These 3 table(s) were defined in ``backend.team_mailbox``
(30 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38-PERF precedent); ``backend.team_mailbox`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class TeamMessage(Base):
    """One inter-agent message in a team's mailbox (D-P331-3)."""

    __tablename__ = "team_messages"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    team_id: Mapped[str] = mapped_column(Text, index=True)
    sender_agent: Mapped[str] = mapped_column(Text)
    recipient_agent: Mapped[str] = mapped_column(Text, index=True)
    subject: Mapped[str] = mapped_column(Text, default="")
    body: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(Text, default="unread")
    run_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "team_id": self.team_id,
            "sender_agent": self.sender_agent,
            "recipient_agent": self.recipient_agent,
            "subject": self.subject, "body": self.body,
            "status": self.status, "run_id": self.run_id,
            "created_at": (self.created_at.isoformat()
                           if self.created_at else None),
        }


class TeamTask(Base):
    """One kanban card: a team task, optionally linked to a run (D-P331-5)."""

    __tablename__ = "team_tasks"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    team_id: Mapped[str] = mapped_column(Text, index=True)
    title: Mapped[str] = mapped_column(Text)
    owner_agent: Mapped[str] = mapped_column(Text, index=True)
    column: Mapped[str] = mapped_column(Text, default="todo")
    run_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC))

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "team_id": self.team_id, "title": self.title,
            "owner_agent": self.owner_agent, "column": self.column,
            "run_id": self.run_id,
            "created_at": (self.created_at.isoformat()
                           if self.created_at else None),
            "updated_at": (self.updated_at.isoformat()
                           if self.updated_at else None),
        }


class TeamAgentModel(Base):
    """A persisted per-agent model override for one team (monitor switch).

    ``(user_id, team_id, agent_id)`` is the key; the monitor's restart
    uses this model for the agent until it is switched again.
    """

    __tablename__ = "team_agent_models"

    user_id: Mapped[str] = mapped_column(Text, primary_key=True)
    team_id: Mapped[str] = mapped_column(Text, primary_key=True)
    agent_id: Mapped[str] = mapped_column(Text, primary_key=True)
    model: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC))
