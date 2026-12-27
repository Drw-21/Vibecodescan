import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select

from app.core.context import Context
from app.modules.audit.models import AuditEntry


def record(
    ctx: Context,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID | None = None,
    **details: Any,
) -> None:
    """Save an audit entry in the same transaction as the action it describes."""
    ctx.db.add(
        AuditEntry(
            organization_id=ctx.organization_id,
            user_id=ctx.user_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details={key: _plain(value) for key, value in details.items()},
            request_id=ctx.request_id,
        )
    )


def _plain(value: Any) -> Any:
    if value is None or isinstance(value, bool | int | str):
        return value
    if isinstance(value, list | tuple | set | frozenset):
        return [_plain(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    return str(value)


def list_entries(
    ctx: Context,
    *,
    limit: int,
    before: uuid.UUID | None,
    entity_type: str | None,
    since: datetime | None,
) -> list[AuditEntry]:
    query = select(AuditEntry).where(AuditEntry.organization_id == ctx.organization_id)
    if before:
        query = query.where(AuditEntry.id < before)
    if entity_type:
        query = query.where(AuditEntry.entity_type == entity_type)
    if since:
        query = query.where(AuditEntry.created_at >= since)
    return list(ctx.db.scalars(query.order_by(AuditEntry.id.desc()).limit(limit)))
