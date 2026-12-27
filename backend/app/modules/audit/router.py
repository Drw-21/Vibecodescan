import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query

from app.api.dependencies import allowed
from app.core.context import Context
from app.core.permissions import Permission
from app.core.schemas import Output, Page
from app.modules.audit import service

router = APIRouter(tags=["Audit log"])


class AuditOutput(Output):
    id: uuid.UUID
    created_at: datetime
    user_id: uuid.UUID | None
    action: str
    entity_type: str
    entity_id: uuid.UUID | None
    details: dict[str, Any]


@router.get("/organizations/{organization_id}/audit-log")
def list_audit_log(
    ctx: Context = allowed(Permission.AUDIT_VIEW),
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    cursor: uuid.UUID | None = None,
    entity_type: str | None = None,
    since: datetime | None = None,
) -> Page[AuditOutput]:
    rows = service.list_entries(
        ctx, limit=limit + 1, before=cursor, entity_type=entity_type, since=since
    )
    items = [AuditOutput.model_validate(row) for row in rows[:limit]]
    return Page(items=items, next_cursor=str(items[-1].id) if len(rows) > limit else None)
