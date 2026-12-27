"""Who works for an organization, and what they may do there."""

import uuid
from datetime import datetime

from sqlalchemy import UUID, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TenantMixin, tenant_table


class Role(TenantMixin, Base):
    __tablename__ = "roles"
    __table_args__ = tenant_table(UniqueConstraint("organization_id", "name"))

    name: Mapped[str] = mapped_column(String(100))
    permissions: Mapped[list[str]] = mapped_column(ARRAY(String(50)))
    is_system: Mapped[bool] = mapped_column(default=False)


class Membership(TenantMixin, Base):
    __tablename__ = "memberships"
    __table_args__ = tenant_table(
        UniqueConstraint("organization_id", "user_id"), Index(None, "user_id")
    )

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    is_active: Mapped[bool] = mapped_column(default=True)
    all_branches: Mapped[bool] = mapped_column(default=False)
    pin_hash: Mapped[str | None] = mapped_column(String(255))
    pin_failures: Mapped[int] = mapped_column(default=0)
    pin_locked_until: Mapped[datetime | None]


class MembershipRole(TenantMixin, Base):
    __tablename__ = "membership_roles"
    __table_args__ = tenant_table(
        UniqueConstraint("membership_id", "role_id"),
        links={"membership_id": "memberships", "role_id": "roles"},
    )

    membership_id: Mapped[uuid.UUID]
    role_id: Mapped[uuid.UUID]


class MembershipBranch(TenantMixin, Base):
    __tablename__ = "membership_branches"
    __table_args__ = tenant_table(
        UniqueConstraint("membership_id", "branch_id"),
        links={"membership_id": "memberships", "branch_id": "branches"},
    )

    membership_id: Mapped[uuid.UUID]
    branch_id: Mapped[uuid.UUID]


class Invitation(TenantMixin, Base):
    __tablename__ = "invitations"
    __table_args__ = tenant_table(
        Index(
            "uq_invitations_open_email",
            "organization_id",
            "email",
            unique=True,
            postgresql_where=text("accepted_at IS NULL AND revoked_at IS NULL"),
        ),
        links={"role_id": "roles", "invited_by_id": "memberships"},
    )

    email: Mapped[str] = mapped_column(String(320))
    role_id: Mapped[uuid.UUID]
    invited_by_id: Mapped[uuid.UUID | None]
    all_branches: Mapped[bool] = mapped_column(default=False)
    branch_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(UUID))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]
    accepted_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]
