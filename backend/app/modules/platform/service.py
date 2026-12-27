import hashlib
import json
import uuid
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.context import Context
from app.core.errors import AppError, Conflict
from app.core.ids import new_id
from app.modules.platform.models import (
    DocumentSequence,
    EmailMessage,
    IdempotencyKey,
    OutboxEvent,
)

MAX_KEY_LENGTH = 100


def run_once[Result: BaseModel](
    ctx: Context,
    operation: str,
    key: str | None,
    request: BaseModel | dict[str, Any],
    result_type: type[Result],
    action: Callable[[], Result],
    *,
    match_request: bool = True,
) -> Result:
    """Run ``action`` at most once per key, however many times the request is sent.

    The key is saved in the same transaction as the action. A simultaneous duplicate waits on
    the unique constraint until the first request finishes, then returns its result.

    With ``match_request=False`` the same key may come with different details. A till does that
    when it never heard the answer to a sale and later sends it again as an offline sale.
    """
    if not key or len(key) > MAX_KEY_LENGTH:
        raise AppError(
            "An Idempotency-Key header of 1 to 100 characters is required.",
            code="idempotency_key_required",
        )
    body = request.model_dump(mode="json") if isinstance(request, BaseModel) else request
    request_hash = hashlib.sha256(
        json.dumps(body, sort_keys=True, default=str).encode()
    ).hexdigest()
    claimed = ctx.db.execute(
        insert(IdempotencyKey)
        .values(
            id=new_id(),
            organization_id=ctx.organization_id,
            operation=operation,
            key=key,
            request_hash=request_hash,
        )
        .on_conflict_do_nothing(index_elements=["organization_id", "operation", "key"])
        .returning(IdempotencyKey.id)
    ).scalar()
    if claimed is None:
        earlier = ctx.db.execute(
            select(IdempotencyKey.request_hash, IdempotencyKey.response).where(
                IdempotencyKey.organization_id == ctx.organization_id,
                IdempotencyKey.operation == operation,
                IdempotencyKey.key == key,
            )
        ).one()
        if match_request and earlier.request_hash != request_hash:
            raise Conflict(
                "This Idempotency-Key was already used for a different request.",
                code="idempotency_key_reused",
            )
        return result_type.model_validate(earlier.response)

    result = action()
    ctx.db.flush()
    ctx.db.execute(
        update(IdempotencyKey)
        .where(IdempotencyKey.id == claimed)
        .values(response=result.model_dump(mode="json"))
    )
    return result


def next_number(ctx: Context, kind: str, prefix: str) -> str:
    """The next document number, with no gaps or repeats, for example ``PO-000042``."""
    statement = insert(DocumentSequence).values(
        id=new_id(), organization_id=ctx.organization_id, kind=kind, last_number=1
    )
    number = ctx.db.execute(
        statement.on_conflict_do_update(
            index_elements=["organization_id", "kind"],
            set_={"last_number": DocumentSequence.last_number + 1},
        ).returning(DocumentSequence.last_number)
    ).scalar_one()
    return f"{prefix}-{number:06d}"


def emit(ctx: Context, topic: str, **payload: Any) -> None:
    """Queue background work in the same transaction as the change that caused it."""
    ctx.db.add(
        OutboxEvent(
            organization_id=ctx.organization_id,
            topic=topic,
            payload={key: _plain(value) for key, value in payload.items()},
        )
    )


def _plain(value: Any) -> Any:
    return value if value is None or isinstance(value, bool | int | list | dict) else str(value)


def queue_email(
    db: Session,
    recipient: str,
    subject: str,
    body: str,
    organization_id: uuid.UUID | None = None,
) -> None:
    db.add(
        EmailMessage(
            recipient=recipient, subject=subject, body=body, organization_ref=organization_id
        )
    )
