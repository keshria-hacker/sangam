"""email_models.py — P38-PERF: the email tables, light.

These four tables were defined in ``backend.email_inbox`` (55 KB of
IMAP/SMTP/triage), so table registration at startup
(``backend.api`` + ``database._register_models``) compiled and
executed that whole module before the app could answer — even
though its route module is lazy and every other importer is
call-time. The tables now live here (the habit_models precedent);
``backend.email_inbox`` re-exports the identical classes, so
existing importers and patch points are unchanged, and the table
definitions are the ones email_inbox defined.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import ForeignKey, Index, LargeBinary, UniqueConstraint
from .tolerant_types import TolerantString as String  # FIX4-REL
from .tolerant_types import TolerantText as Text  # FIX4-REL
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .security import decrypt_field, encrypt_field
from .tolerant_types import TolerantDateTime as DateTime  # FIX3-REL
from .tolerant_types import TolerantInteger as Integer  # FIX3-REL
from .tolerant_types import TolerantBoolean as Boolean  # FIX3-REL


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class EmailAccount(Base):
    __tablename__ = "email_accounts"
    __table_args__ = (
        UniqueConstraint("user_id", "email_address", "imap_host",
                         name="uq_email_accounts_user_addr_host"),
    )

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(120), default="")
    email_address: Mapped[str] = mapped_column(String(320))
    username: Mapped[str] = mapped_column(String(320), default="")
    # App password, Fernet-encrypted; never returned by the API.
    password_encrypted: Mapped[bytes] = mapped_column(LargeBinary)
    imap_host: Mapped[str] = mapped_column(String(253))
    imap_port: Mapped[int] = mapped_column(Integer, default=993)
    imap_security: Mapped[str] = mapped_column(String(16), default="ssl")
    smtp_host: Mapped[str] = mapped_column(String(253), default="")
    smtp_port: Mapped[int] = mapped_column(Integer, default=587)
    smtp_security: Mapped[str] = mapped_column(String(16), default="starttls")
    smtp_username: Mapped[str] = mapped_column(String(320), default="")
    from_name: Mapped[str] = mapped_column(String(120), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now, onupdate=_now)

    def set_password(self, password: str) -> None:
        self.password_encrypted = encrypt_field(password)

    def get_password(self) -> str:
        if not self.password_encrypted:
            return ""
        return decrypt_field(self.password_encrypted)

    @property
    def login_username(self) -> str:
        return self.username or self.email_address

    @property
    def smtp_configured(self) -> bool:
        return bool(self.smtp_host)

class EmailMessageRow(Base):
    __tablename__ = "email_messages"
    __table_args__ = (
        UniqueConstraint("account_id", "folder", "uid",
                         name="uq_email_messages_account_folder_uid"),
        Index("ix_email_messages_user_date", "user_id", "date_at"),
        # P15-PERF: folder count/unread GROUP BY covering index
        # (seeded 20,000 emails: 77 -> ~5 ms CPU, 0.35 MB disk).
        Index("ix_email_messages_user_folder_seen",
              "user_id", "folder", "seen"),
    )

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[str] = mapped_column(
        ForeignKey("email_accounts.id", ondelete="CASCADE"), index=True)
    folder: Mapped[str] = mapped_column(String(200), default="INBOX")
    uid: Mapped[int] = mapped_column(Integer)
    message_id: Mapped[str] = mapped_column(String(500), default="")
    subject: Mapped[str] = mapped_column(String(500), default="")
    sender: Mapped[str] = mapped_column(String(320), default="")
    sender_name: Mapped[str] = mapped_column(String(200), default="")
    recipients_json: Mapped[str] = mapped_column(Text, default="[]")
    cc_json: Mapped[str] = mapped_column(Text, default="[]")
    date_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    seen: Mapped[bool] = mapped_column(Boolean, default=False)
    flagged: Mapped[bool] = mapped_column(Boolean, default=False)
    snippet: Mapped[str] = mapped_column(String(300), default="")
    body_text: Mapped[str] = mapped_column(Text, default="")
    body_truncated: Mapped[bool] = mapped_column(Boolean, default=False)
    headers_json: Mapped[str] = mapped_column(Text, default="{}")
    triage_category: Mapped[str] = mapped_column(String(32), default="")
    triage_priority: Mapped[str] = mapped_column(String(16), default="")
    triage_summary: Mapped[str] = mapped_column(Text, default="")
    triage_source: Mapped[str] = mapped_column(String(16), default="")
    triaged_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now, onupdate=_now)

class EmailAttachment(Base):
    __tablename__ = "email_attachments"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True)
    message_id: Mapped[str] = mapped_column(
        ForeignKey("email_messages.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(300), default="attachment")
    content_type: Mapped[str] = mapped_column(
        String(120), default="application/octet-stream")
    size: Mapped[int] = mapped_column(Integer, default=0)
    stored: Mapped[bool] = mapped_column(Boolean, default=False)
    content: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

class EmailDraft(Base):
    __tablename__ = "email_drafts"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=_new_id)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[str | None] = mapped_column(
        ForeignKey("email_accounts.id", ondelete="SET NULL"),
        nullable=True, index=True)
    reply_to_message_id: Mapped[str | None] = mapped_column(
        ForeignKey("email_messages.id", ondelete="SET NULL"),
        nullable=True, index=True)
    to_json: Mapped[str] = mapped_column(Text, default="[]")
    cc_json: Mapped[str] = mapped_column(Text, default="[]")
    subject: Mapped[str] = mapped_column(String(500), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    # [{filename, content_type, size, content_b64}] — total capped.
    attachments_json: Mapped[str] = mapped_column(Text, default="[]")
    in_reply_to: Mapped[str] = mapped_column(String(500), default="")
    references: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(16), default="manual")
    status: Mapped[str] = mapped_column(String(16), default="draft")
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    send_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=_now, onupdate=_now)
