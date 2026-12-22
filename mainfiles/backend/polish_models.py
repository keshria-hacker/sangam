"""polish_models.py — P39-PERF: the polish_cluster tables, light.

These 3 table(s) were defined in ``backend.polish_cluster``
(27 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38-PERF precedent); ``backend.polish_cluster`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

from datetime import UTC, datetime

from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class GroupConversation(Base):
    __tablename__ = "group_conversations"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    title: Mapped[str] = mapped_column(Text, default="Group chat")
    participants_json: Mapped[str] = mapped_column(Text, default="[]")
    order_mode: Mapped[str] = mapped_column(Text, default="sequential")
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC))


class GroupMessage(Base):
    __tablename__ = "group_messages"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    group_id: Mapped[str] = mapped_column(Text, index=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    # "user" for the human, else the participant id.
    speaker_id: Mapped[str] = mapped_column(Text)
    speaker_name: Mapped[str] = mapped_column(Text, default="")
    role: Mapped[str] = mapped_column(Text, default="assistant")
    content: Mapped[str] = mapped_column(Text, default="")
    model: Mapped[str | None] = mapped_column(Text, nullable=True)
    round_no: Mapped[int] = mapped_column(default=0)
    position: Mapped[int] = mapped_column(default=0)
    # JSON list of replaced contents (per-speaker redo history).
    versions_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))


class PodcastEpisode(Base):
    __tablename__ = "podcast_episodes"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    title: Mapped[str] = mapped_column(Text, default="Untitled episode")
    topic: Mapped[str] = mapped_column(Text, default="")
    source_text: Mapped[str] = mapped_column(Text, default="")
    profile_json: Mapped[str] = mapped_column(Text, default="{}")
    speakers_json: Mapped[str] = mapped_column(Text, default="[]")
    script_json: Mapped[str] = mapped_column(Text, default="[]")
    script_source: Mapped[str] = mapped_column(Text, default="")  # model|manual|extractive_fallback
    status: Mapped[str] = mapped_column(Text, default="draft")  # draft|scripted|rendered
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC))
