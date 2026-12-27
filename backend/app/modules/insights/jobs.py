"""The nightly refresh of forecasts and unusual figures, also started from the screen."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from zoneinfo import ZoneInfo

from sqlalchemy import select, text

from app.core.context import Context
from app.core.db import session_scope
from app.core.errors import NotFound
from app.core.permissions import Permission
from app.modules.insights import forecasts
from app.modules.insights.anomalies import Finder
from app.modules.inventory import ledger
from app.modules.organizations.models import Organization
from app.modules.platform.models import OutboxEvent
from app.modules.platform.service import emit

REFRESH = "insights.refresh"


@contextmanager
def system_context(organization_id: uuid.UUID) -> Iterator[Context]:
    """Work done by the system itself, inside one organization only."""
    with session_scope(organization_id) as db:
        organization = db.get(Organization, organization_id)
        if organization is None:
            raise NotFound("Organization not found.")
        yield Context(
            db=db,
            organization_id=organization_id,
            user_id=None,
            membership_id=None,
            currency=organization.currency,
            timezone=ZoneInfo(organization.timezone),
            permissions=frozenset(Permission),
        )


def refresh(organization_id: uuid.UUID) -> None:
    with system_context(organization_id) as ctx:
        ctx.db.execute(text("SET LOCAL statement_timeout = '60s'"))
        work = forecasts.collect(ctx)
        Finder(ctx, ledger.today(ctx)).run()
    runs = forecasts.predict(work)
    with system_context(organization_id) as ctx:
        forecasts.save(ctx, runs, work)


def is_refreshing(ctx: Context) -> bool:
    return bool(
        ctx.db.scalar(
            select(OutboxEvent.id)
            .where(
                OutboxEvent.organization_id == ctx.organization_id,
                OutboxEvent.topic == REFRESH,
                OutboxEvent.status == "pending",
            )
            .limit(1)
        )
    )


def request_refresh(ctx: Context) -> None:
    if not is_refreshing(ctx):
        emit(ctx, REFRESH)
