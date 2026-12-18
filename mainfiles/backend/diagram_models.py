"""diagram_models.py — P40-PERF: the diagrams tables, light.

These 1 table(s) were defined in ``backend.diagrams``
(17 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38/P39-PERF precedent); ``backend.diagrams`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

from datetime import UTC, datetime

from .tolerant_types import TolerantString as String  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .tolerant_types import TolerantDateTime as DateTime  # FIX3-REL

DEFAULT_ACCENT = "#3A7BD5"


DEFAULT_FONT = "Inter, system-ui, sans-serif"


class DiagramBrand(Base):
    """A saved brand profile: one accent, one font, optional logo text.

    P4-B2 (D-P4-B2-2): scoped per account. ``user_id`` is NULL for
    brands created before scoping (legacy rows stay readable by every
    account, the single-owner-legacy precedent — no guessed owners,
    no bulk backfill); every brand created now is stamped with its
    owner and visible only to that account.
    """

    __tablename__ = "diagram_brands"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str | None] = mapped_column(String(64), index=True, default=None)
    name: Mapped[str] = mapped_column(String(128))
    accent: Mapped[str] = mapped_column(String(32), default=DEFAULT_ACCENT)
    font: Mapped[str] = mapped_column(String(256), default=DEFAULT_FONT)
    logo_text: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(UTC))
