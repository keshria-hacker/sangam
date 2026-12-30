"""automation_integration_models.py — P40-PERF: the automation_integrations tables, light.

These 2 table(s) were defined in ``backend.automation_integrations``
(18 KB), so table registration at startup compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models /
P38/P39-PERF precedent); ``backend.automation_integrations`` re-exports the
identical classes, so existing importers are unchanged.
"""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import LargeBinary
from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .security import decrypt_field, encrypt_field


class AutomationIntegration(Base):
    """One result-posting integration owned by one account.

    ``type`` is slack | github | webhook_out. ``target`` is the
    non-secret destination: a display label for Slack (e.g.
    ``#reports``), ``owner/repo`` for GitHub, an http(s) URL for
    webhook-out. ``secret_encrypted`` holds the credential (Slack
    webhook URL / GitHub PAT / optional webhook-out HMAC key),
    encrypted with the ProviderKey Fernet pattern — never plaintext.
    ``trigger_id`` NULL means "every triggered run for this account";
    set means only runs from that trigger. ``enabled`` defaults
    False (RV-D born-off floor: a new connection starts off and
    posts nothing until the owner switches it on).
    """

    __tablename__ = "automation_integrations"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    type: Mapped[str] = mapped_column(Text)  # slack | github | webhook_out
    name: Mapped[str] = mapped_column(Text)
    target: Mapped[str] = mapped_column(Text, default="")
    secret_encrypted: Mapped[bytes | None] = mapped_column(
        LargeBinary, nullable=True)
    trigger_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    enabled: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC))

    @property
    def secret_set(self) -> bool:
        return bool(self.secret_encrypted)

    def set_secret(self, secret: str | None) -> None:
        """Store a secret encrypted (empty/None clears it)."""
        self.secret_encrypted = (
            encrypt_field(secret) if secret else None)

    def get_secret(self) -> str:
        """Decrypt the stored secret (empty when none is set).

        Raises EncryptionError when the stored bytes cannot be
        decrypted — the caller treats that as a failed post, never
        logs the value.
        """
        if not self.secret_encrypted:
            return ""
        return decrypt_field(self.secret_encrypted)


class IntegrationPostAttempt(Base):
    """One post attempt set for (integration, run).

    ``run_id`` NULL marks a Test post (no run). ``run_status`` is the
    run's terminal status (``done`` | ``error``) for run posts.
    ``error`` is sanitised (URLs stripped, 500 chars) — it must never
    carry a secret. ``attempts`` counts the tries inside this row's
    single bounded retry loop.
    """

    __tablename__ = "integration_post_attempts"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    integration_id: Mapped[str] = mapped_column(Text, index=True)
    user_id: Mapped[str] = mapped_column(Text, index=True)
    run_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    trigger_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    run_status: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, default="failed")
    attempts: Mapped[int] = mapped_column(default=0)
    http_status: Mapped[int | None] = mapped_column(nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC))
    completed_at: Mapped[datetime | None] = mapped_column(nullable=True)
