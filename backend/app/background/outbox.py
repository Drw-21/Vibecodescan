"""Delivers background work saved in PostgreSQL. Retries are limited and spread out."""

import random
import smtplib
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage as MimeMessage
from typing import Any

import structlog
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import session_scope
from app.modules.platform.models import EmailMessage, OutboxEvent

log = structlog.get_logger(__name__)

MAX_ATTEMPTS = 8
BATCH_SIZE = 50

EventHandler = Callable[[Session, uuid.UUID, dict[str, Any]], None]
HANDLERS: dict[str, EventHandler] = {}


def handles(topic: str) -> Callable[[EventHandler], EventHandler]:
    def register(handler: EventHandler) -> EventHandler:
        HANDLERS[topic] = handler
        return handler

    return register


def next_delay(attempts: int) -> timedelta:
    """Exponential back-off with jitter: about 2s, 4s, 8s... capped at one hour."""
    ceiling = min(3600, 2**attempts)
    return timedelta(seconds=random.uniform(ceiling / 2, ceiling))  # noqa: S311


def pending_organizations() -> list[uuid.UUID]:
    with session_scope() as db:
        return list(db.scalars(text("SELECT organization_id FROM organizations_with_work()")))


def all_organizations() -> list[uuid.UUID]:
    with session_scope() as db:
        return list(db.scalars(text("SELECT organization_id FROM all_organization_ids()")))


def deliver_events(organization_id: uuid.UUID) -> int:
    delivered = 0
    with session_scope(organization_id) as db:
        events = db.scalars(
            select(OutboxEvent)
            .where(
                OutboxEvent.organization_id == organization_id,
                OutboxEvent.status == "pending",
                OutboxEvent.next_attempt_at <= datetime.now(UTC),
            )
            .order_by(OutboxEvent.id)
            .limit(BATCH_SIZE)
            .with_for_update(skip_locked=True)
        ).all()
        for event in events:
            handler = HANDLERS.get(event.topic)
            event.attempts += 1
            try:
                if handler is not None:
                    with db.begin_nested():
                        handler(db, organization_id, event.payload)
            except Exception as error:
                event.last_error = f"{type(error).__name__}: {error}"[:1000]
                if event.attempts >= MAX_ATTEMPTS:
                    event.status = "failed"
                    log.error("event_failed", topic=event.topic, event_id=str(event.id))
                else:
                    event.next_attempt_at = datetime.now(UTC) + next_delay(event.attempts)
                    log.warning("event_retry", topic=event.topic, attempts=event.attempts)
            else:
                event.status = "done"
                event.finished_at = datetime.now(UTC)
                delivered += 1
    return delivered


def _send(message: EmailMessage) -> None:
    settings = get_settings()
    if settings.smtp_host is None:
        if settings.environment in {"staging", "production"}:
            raise RuntimeError("Email is not configured: set BUSINESSOS_SMTP_HOST")
        log.info("email_not_sent_in_development", subject=message.subject, body=message.body)
        return
    mime = MimeMessage()
    mime["From"] = settings.email_from
    mime["To"] = message.recipient
    mime["Subject"] = message.subject
    mime.set_content(message.body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as server:
        if settings.smtp_username and settings.smtp_password:
            server.starttls()
            server.login(settings.smtp_username, settings.smtp_password.get_secret_value())
        server.send_message(mime)


def send_emails() -> int:
    sent = 0
    for _ in range(BATCH_SIZE):
        with session_scope() as db:
            message = db.scalar(
                select(EmailMessage)
                .where(
                    EmailMessage.status == "pending",
                    EmailMessage.next_attempt_at <= datetime.now(UTC),
                )
                .order_by(EmailMessage.id)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if message is None:
                return sent
            message.attempts += 1
            try:
                _send(message)
            except (OSError, smtplib.SMTPException, RuntimeError) as error:
                message.last_error = f"{type(error).__name__}: {error}"[:1000]
                if message.attempts >= MAX_ATTEMPTS:
                    message.status = "failed"
                    message.body = ""
                    log.error("email_failed", email_id=str(message.id))
                else:
                    message.next_attempt_at = datetime.now(UTC) + next_delay(message.attempts)
            else:
                message.status = "sent"
                message.sent_at = datetime.now(UTC)
                message.body = ""
                sent += 1
    return sent
