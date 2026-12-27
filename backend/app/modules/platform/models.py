"""Plumbing shared by every module: safe retries, numbering and background work."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, Index, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TenantMixin, tenant_table


class IdempotencyKey(TenantMixin, Base):
    """Remembers finished requests, so a repeated request returns the first result."""

    __tablename__ = "idempotency_keys"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "operation", "key"), Index(None, "created_at")
    )

    operation: Mapped[str] = mapped_column(String(60))
    key: Mapped[str] = mapped_column(String(100))
    request_hash: Mapped[str] = mapped_column(String(64))
    response: Mapped[Any | None] = mapped_column(JSONB)


class DocumentSequence(TenantMixin, Base):
    """The last number used for each kind of document, such as purchase orders."""

    __tablename__ = "document_sequences"
    __table_args__ = tenant_table(UniqueConstraint("organization_id", "kind"))

    kind: Mapped[str] = mapped_column(String(60))
    last_number: Mapped[int] = mapped_column(default=0)


class OutboxEvent(TenantMixin, Base):
    """Background work, saved with the change that caused it. Redis losing data loses nothing."""

    __tablename__ = "outbox_events"
    __table_args__ = tenant_table(
        Index(
            "ix_outbox_events_pending",
            "next_attempt_at",
            postgresql_where=text("status = 'pending'"),
        ),
        CheckConstraint("status IN ('pending', 'done', 'failed')", name="status"),
    )

    topic: Mapped[str] = mapped_column(String(100))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    attempts: Mapped[int] = mapped_column(default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(server_default=func.now())
    last_error: Mapped[str | None] = mapped_column(Text)
    finished_at: Mapped[datetime | None]


class EmailMessage(IdMixin, Base):
    """Emails waiting to be sent. The body is erased after sending, as it may hold a link."""

    __tablename__ = "email_messages"
    __table_args__ = (
        Index(
            "ix_email_messages_pending",
            "next_attempt_at",
            postgresql_where=text("status = 'pending'"),
        ),
        CheckConstraint("status IN ('pending', 'sent', 'failed')", name="status"),
    )

    recipient: Mapped[str] = mapped_column(String(320))
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    attempts: Mapped[int] = mapped_column(default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(server_default=func.now())
    last_error: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None]
    organization_ref: Mapped[uuid.UUID | None]
