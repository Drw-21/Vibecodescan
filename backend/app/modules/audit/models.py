import uuid
from typing import Any

from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TenantMixin, tenant_table


class AuditEntry(TenantMixin, Base):
    """A permanent record of a sensitive action. The database refuses edits and deletes."""

    __tablename__ = "audit_log"
    __table_args__ = tenant_table(
        Index(None, "organization_id", "created_at"),
        Index(None, "organization_id", "entity_type", "entity_id"),
        Index(None, "user_id"),
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    action: Mapped[str] = mapped_column(String(100))
    entity_type: Mapped[str] = mapped_column(String(50))
    entity_id: Mapped[uuid.UUID | None]
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    request_id: Mapped[str | None] = mapped_column(String(64))
