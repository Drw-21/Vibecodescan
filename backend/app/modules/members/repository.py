import uuid
from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.permissions import OWNER_ROLE
from app.modules.authentication.models import User
from app.modules.members.models import (
    Invitation,
    Membership,
    MembershipBranch,
    MembershipRole,
    Role,
)
from app.modules.organizations.models import Organization


def membership_of(db: Session, organization_id: uuid.UUID, user_id: uuid.UUID) -> Membership | None:
    return db.scalar(
        select(Membership).where(
            Membership.organization_id == organization_id, Membership.user_id == user_id
        )
    )


def permissions_of(db: Session, organization_id: uuid.UUID, membership_id: uuid.UUID) -> set[str]:
    rows = db.scalars(
        select(Role.permissions)
        .join(MembershipRole, MembershipRole.role_id == Role.id)
        .where(
            Role.organization_id == organization_id,
            MembershipRole.organization_id == organization_id,
            MembershipRole.membership_id == membership_id,
        )
    )
    return {permission for permissions in rows for permission in permissions}


def branches_of(
    db: Session, organization_id: uuid.UUID, membership_id: uuid.UUID
) -> frozenset[uuid.UUID]:
    return frozenset(
        db.scalars(
            select(MembershipBranch.branch_id).where(
                MembershipBranch.organization_id == organization_id,
                MembershipBranch.membership_id == membership_id,
            )
        )
    )


def organizations_of(db: Session, user_id: uuid.UUID) -> list[tuple[uuid.UUID, str, uuid.UUID]]:
    rows = db.execute(
        select(Organization.id, Organization.name, Membership.id)
        .join(Membership, Membership.organization_id == Organization.id)
        .where(Membership.user_id == user_id, Membership.is_active)
        .order_by(Organization.name)
    )
    return [(row[0], row[1], row[2]) for row in rows]


def members(
    db: Session, organization_id: uuid.UUID, membership_id: uuid.UUID | None = None
) -> list[tuple[Membership, User]]:
    query = (
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.organization_id == organization_id)
        .order_by(User.full_name)
    )
    if membership_id:
        query = query.where(Membership.id == membership_id)
    return [(row[0], row[1]) for row in db.execute(query)]


def roles_by_member(
    db: Session, organization_id: uuid.UUID, membership_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[Role]]:
    result: dict[uuid.UUID, list[Role]] = {item: [] for item in membership_ids}
    for membership_id, role in db.execute(
        select(MembershipRole.membership_id, Role)
        .join(Role, Role.id == MembershipRole.role_id)
        .where(
            MembershipRole.organization_id == organization_id,
            MembershipRole.membership_id.in_(membership_ids),
        )
        .order_by(Role.name)
    ):
        result[membership_id].append(role)
    return result


def branches_by_member(
    db: Session, organization_id: uuid.UUID, membership_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[uuid.UUID]]:
    result: dict[uuid.UUID, list[uuid.UUID]] = {item: [] for item in membership_ids}
    for membership_id, branch_id in db.execute(
        select(MembershipBranch.membership_id, MembershipBranch.branch_id).where(
            MembershipBranch.organization_id == organization_id,
            MembershipBranch.membership_id.in_(membership_ids),
        )
    ):
        result[membership_id].append(branch_id)
    return result


def replace_roles(
    db: Session, organization_id: uuid.UUID, membership_id: uuid.UUID, role_ids: list[uuid.UUID]
) -> None:
    db.execute(
        delete(MembershipRole).where(
            MembershipRole.organization_id == organization_id,
            MembershipRole.membership_id == membership_id,
        )
    )
    db.add_all(
        MembershipRole(
            organization_id=organization_id, membership_id=membership_id, role_id=role_id
        )
        for role_id in dict.fromkeys(role_ids)
    )


def replace_branches(
    db: Session, organization_id: uuid.UUID, membership_id: uuid.UUID, branch_ids: list[uuid.UUID]
) -> None:
    db.execute(
        delete(MembershipBranch).where(
            MembershipBranch.organization_id == organization_id,
            MembershipBranch.membership_id == membership_id,
        )
    )
    db.add_all(
        MembershipBranch(
            organization_id=organization_id, membership_id=membership_id, branch_id=branch_id
        )
        for branch_id in dict.fromkeys(branch_ids)
    )


def active_owner_count(db: Session, organization_id: uuid.UUID) -> int:
    return (
        db.scalar(
            select(func.count(func.distinct(Membership.id)))
            .join(MembershipRole, MembershipRole.membership_id == Membership.id)
            .join(Role, Role.id == MembershipRole.role_id)
            .where(
                Membership.organization_id == organization_id,
                Membership.is_active,
                Role.name == OWNER_ROLE,
                Role.is_system,
            )
        )
        or 0
    )


def open_invitation(db: Session, token_hash: str, now: datetime) -> Invitation | None:
    return db.scalar(
        select(Invitation)
        .where(
            Invitation.token_hash == token_hash,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
            Invitation.expires_at > now,
        )
        .with_for_update()
    )
