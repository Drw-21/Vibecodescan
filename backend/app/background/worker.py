"""Celery worker. PostgreSQL holds the work, and Redis only wakes the worker up."""

from datetime import UTC, datetime, timedelta

from celery import Celery
from celery.schedules import crontab
from sqlalchemy import delete

from app import models  # noqa: F401
from app.background import outbox
from app.bootstrap import register_hooks
from app.core.config import get_settings
from app.core.db import session_scope
from app.core.logging import configure_logging
from app.modules.authentication.repository import delete_expired
from app.modules.platform.models import IdempotencyKey

configure_logging()
register_hooks()

IDEMPOTENCY_DAYS = 30

celery = Celery("businessos", broker=get_settings().redis_url)
celery.conf.update(
    task_ignore_result=True,
    task_acks_late=True,
    task_time_limit=600,
    task_soft_time_limit=540,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    broker_transport_options={"visibility_timeout": 1800},
    timezone="UTC",
    beat_schedule={
        "deliver-events": {"task": "deliver_events", "schedule": 5, "options": {"expires": 5}},
        "send-emails": {"task": "send_emails", "schedule": 10, "options": {"expires": 10}},
        "clean-up": {"task": "clean_up", "schedule": crontab(hour="0", minute="17")},
    },
)


@celery.task(name="deliver_events")
def deliver_events() -> None:
    for organization_id in outbox.pending_organizations():
        outbox.deliver_events(organization_id)


@celery.task(name="send_emails")
def send_emails() -> None:
    outbox.send_emails()


@celery.task(name="clean_up")
def clean_up() -> None:
    now = datetime.now(UTC)
    with session_scope() as db:
        delete_expired(db, now)
    for organization_id in outbox.all_organizations():
        with session_scope(organization_id) as db:
            db.execute(
                delete(IdempotencyKey).where(
                    IdempotencyKey.organization_id == organization_id,
                    IdempotencyKey.created_at < now - timedelta(days=IDEMPOTENCY_DAYS),
                )
            )
