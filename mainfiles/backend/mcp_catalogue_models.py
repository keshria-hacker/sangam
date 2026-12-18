"""mcp_catalogue_models.py — P41-PERF: the mcp_catalogue tables, light.

These 1 table(s) were defined in ``backend.mcp_catalogue``
(17 KB), so table registration at startup compiled and executed
that whole module before the app could answer — and the lifespan
imported it again for its scheduler/reconcile work. The tables now
live here (the P38/P39/P40-PERF precedent); ``backend.mcp_catalogue``
re-exports the identical classes, so existing importers are
unchanged, and the heavy module loads in the deferred-startup
background task / on first use instead of before first paint.
"""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import LargeBinary
from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .tolerant_types import TolerantBoolean as Boolean  # FIX3-REL


class McpServerRow(Base):
    __tablename__ = "mcp_servers"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    name: Mapped[str] = mapped_column(Text)
    catalogue_id: Mapped[str] = mapped_column(Text, default="")
    transport: Mapped[str] = mapped_column(Text, default="stdio")  # stdio|http
    command_json: Mapped[str] = mapped_column(Text, default="[]")
    url: Mapped[str] = mapped_column(Text, default="")
    env_encrypted: Mapped[bytes] = mapped_column(LargeBinary, default=b"")
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    approved_hash: Mapped[str] = mapped_column(Text, default="")
    last_status: Mapped[str] = mapped_column(Text, default="")  # connected|error|"" 
    last_error: Mapped[str] = mapped_column(Text, default="")
    tool_count: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC))
