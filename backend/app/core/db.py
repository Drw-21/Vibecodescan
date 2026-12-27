"""Database access: connection pool, base model and tenant context.

Tenant isolation has two locks. Services filter by organization, and PostgreSQL row-level
security hides every other organization's rows. The second lock reads the settings that
``_apply_tenant_context`` writes at the start of every transaction.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from functools import lru_cache
from typing import Any

from sqlalchemy import (
    DateTime,
    Engine,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    MetaData,
    Numeric,
    UniqueConstraint,
    create_engine,
    event,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from app.core.config import get_settings
from app.core.ids import new_id

MONEY = Numeric(19, 4)
QUANTITY = Numeric(18, 3)
RATE = Numeric(9, 6)

NAMING = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)
    type_annotation_map = {datetime: DateTime(timezone=True), Decimal: MONEY}


class IdMixin:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class TenantMixin(IdMixin):
    """Every business record belongs to exactly one organization."""

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT")
    )


def tenant_table(*extra: Any, links: dict[str, str] | None = None) -> tuple[Any, ...]:
    """Table arguments shared by all tenant tables.

    ``links`` maps a column to the tenant table it points at. The foreign key includes the
    organization, so a record can never point at another organization's record.
    """
    arguments: list[Any] = [UniqueConstraint("organization_id", "id")]
    for column, target in (links or {}).items():
        arguments.append(
            ForeignKeyConstraint(
                ["organization_id", column],
                [f"{target}.organization_id", f"{target}.id"],
                ondelete="RESTRICT",
            )
        )
        arguments.append(Index(None, "organization_id", column))
    return (*arguments, *extra)


@lru_cache
def get_engine() -> Engine:
    settings = get_settings()
    options = " ".join(
        [
            f"-c statement_timeout={settings.database_statement_timeout_ms}",
            f"-c lock_timeout={settings.database_lock_timeout_ms}",
            "-c idle_in_transaction_session_timeout=30000",
            "-c timezone=UTC",
        ]
    )
    return create_engine(
        settings.database_url.get_secret_value(),
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
        pool_timeout=settings.database_pool_timeout_seconds,
        pool_pre_ping=True,
        pool_recycle=1800,
        connect_args={"options": options, "connect_timeout": 5},
    )


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(get_engine(), expire_on_commit=False, autoflush=True)


@event.listens_for(Session, "after_begin")
def _apply_tenant_context(session: Session, _transaction: Any, connection: Any) -> None:
    connection.execute(
        text(
            "SELECT set_config('app.organization_id', :organization, true),"
            " set_config('app.user_id', :user, true)"
        ),
        {
            "organization": str(session.info.get("organization_id") or ""),
            "user": str(session.info.get("user_id") or ""),
        },
    )


def set_tenant(
    session: Session, *, organization_id: uuid.UUID | None, user_id: uuid.UUID | None
) -> None:
    """Limit this session to one organization, now and in later transactions."""
    session.info["organization_id"] = organization_id
    session.info["user_id"] = user_id
    if session.in_transaction():
        _apply_tenant_context(session, None, session.connection())


@contextmanager
def session_scope(
    organization_id: uuid.UUID | None = None, user_id: uuid.UUID | None = None
) -> Iterator[Session]:
    """One transaction: saved completely, or not at all."""
    with get_session_factory()() as session:
        session.info["organization_id"] = organization_id
        session.info["user_id"] = user_id
        with session.begin():
            yield session


def request_session() -> Iterator[Session]:
    """FastAPI dependency. The transaction commits before the response is sent."""
    with session_scope() as session:
        yield session
