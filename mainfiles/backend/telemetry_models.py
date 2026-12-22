"""telemetry_models.py — P40-PERF: the telemetry_export tables, light.

These 1 table(s) were defined in ``backend.telemetry_export``
(8 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38/P39-PERF precedent); ``backend.telemetry_export`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import LargeBinary
from .tolerant_types import TolerantString as String  # FIX4-REL
from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .security import decrypt_field
from .tolerant_types import TolerantDateTime as DateTime  # FIX3-REL
from .tolerant_types import TolerantBoolean as Boolean  # FIX3-REL


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class TelemetryConfig(Base):
    __tablename__ = "telemetry_configs"

    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), default="otlp")
    endpoint: Mapped[str] = mapped_column(String(500), default="")
    secret_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    last_exported_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    def secret(self) -> str:
        return decrypt_field(self.secret_encrypted) if self.secret_encrypted else ""
