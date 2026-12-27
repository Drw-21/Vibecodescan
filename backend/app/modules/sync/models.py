import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TenantMixin, tenant_table


class SyncIssue(TenantMixin, Base):
    """Something to look at in a sale that was made without a connection."""

    __tablename__ = "sync_issues"
    __table_args__ = tenant_table(
        CheckConstraint("status IN ('open', 'settled')", name="status"),
        Index(None, "organization_id", "branch_id", "status", "id"),
        links={"branch_id": "branches", "sale_id": "sales"},
    )

    branch_id: Mapped[uuid.UUID]
    sale_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(String(30))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), default="open")
    note: Mapped[str | None] = mapped_column(String(500))
    settled_by: Mapped[uuid.UUID | None]
    settled_at: Mapped[datetime | None]
