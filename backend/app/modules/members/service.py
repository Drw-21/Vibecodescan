import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import security
from app.core.config import get_settings
from app.core.context import Context
from app.core.db import session_scope, set_tenant
from app.core.errors import AppError, Conflict, Forbidden, NotFound, RuleViolation
from app.core.ids import new_id
from app.core.permissions import DEFAULT_ROLES, OWNER_ROLE, Permission
from app.modules.audit.models import AuditEntry
from app.modules.audit.service import record
from app.modules.authentication import repository as accounts
from app.modules.authentication.models import User
from app.modules.members import repository
from app.modules.members.models import Invitation, Membership, MembershipRole, Role
from app.modules.members.schemas import (
    InvitationAccept,
    InvitationCreate,
    InvitationPreview,
    ManagerApproval,
    MemberOutput,
    MemberUpdate,
    PinInput,
    RoleInput,
)
from app.modules.organizations.models import Branch, Organization
from app.modules.platform.service import queue_email

PIN_MAX_FAILURES = 5
PIN_LOCK = timedelta(minutes=15)


def set_up_owner(db: Session, organization: Organization, user_id: uuid.UUID) -> None:
    """Runs when an organization is created: default roles, and the creator as owner."""
    roles = {
        name: Role(
            id=new_id(),
            organization_id=organization.id,
            name=name,
            permissions=sorted(permissions),
            is_system=True,
        )
        for name, permissions in DEFAULT_ROLES.items()
    }
    membership = Membership(
        id=new_id(), organization_id=organization.id, user_id=user_id, all_branches=True
    )
    db.add_all([*roles.values(), membership])
    db.flush()
    db.add(
        MembershipRole(
            organization_id=organization.id,
            membership_id=membership.id,
            role_id=roles[OWNER_ROLE].id,
        )
    )
    db.flush()


# Roles ---------------------------------------------------------------------------------------


def list_roles(ctx: Context) -> list[Role]:
    return list(
        ctx.db.scalars(
            select(Role).where(Role.organization_id == ctx.organization_id).order_by(Role.name)
        )
    )


def _is_owner(ctx: Context) -> bool:
    if ctx.membership_id is None:
        return False
    roles = repository.roles_by_member(ctx.db, ctx.organization_id, [ctx.membership_id])
    return any(role.is_system and role.name == OWNER_ROLE for role in roles[ctx.membership_id])


def _refuse_escalation(ctx: Context, permissions: set[str]) -> None:
    """Nobody but an owner may hand out a permission they do not hold themselves."""
    if permissions - {item.value for item in ctx.permissions} and not _is_owner(ctx):
        raise Forbidden("Only an owner can give permissions you do not have yourself.")


def create_role(ctx: Context, data: RoleInput) -> Role:
    _refuse_escalation(ctx, set(data.permissions))
    if any(role.name.lower() == data.name.lower() for role in list_roles(ctx)):
        raise Conflict("A role with this name already exists.", code="name_taken")
    role = Role(
        organization_id=ctx.organization_id,
        name=data.name,
        permissions=sorted(set(data.permissions)),
        is_system=False,
    )
    ctx.db.add(role)
    ctx.db.flush()
    record(ctx, "role.created", "role", role.id, name=role.name, permissions=role.permissions)
    return role


def _get_role(ctx: Context, role_id: uuid.UUID) -> Role:
    role = ctx.db.scalar(
        select(Role).where(Role.organization_id == ctx.organization_id, Role.id == role_id)
    )
    if role is None:
        raise NotFound("Role not found.")
    return role


def update_role(ctx: Context, role_id: uuid.UUID, data: RoleInput) -> Role:
    role = _get_role(ctx, role_id)
    if role.is_system:
        raise RuleViolation("Built-in roles cannot be changed. Create a new role instead.")
    _refuse_escalation(ctx, set(data.permissions) | set(role.permissions))
    record(
        ctx,
        "role.updated",
        "role",
        role.id,
        before=role.permissions,
        after=sorted(set(data.permissions)),
    )
    role.name = data.name
    role.permissions = sorted(set(data.permissions))
    return role


# Members -------------------------------------------------------------------------------------


def list_members(ctx: Context, membership_id: uuid.UUID | None = None) -> list[MemberOutput]:
    rows = repository.members(ctx.db, ctx.organization_id, membership_id)
    ids = [membership.id for membership, _ in rows]
    roles = repository.roles_by_member(ctx.db, ctx.organization_id, ids)
    branches = repository.branches_by_member(ctx.db, ctx.organization_id, ids)
    return [
        MemberOutput(
            id=membership.id,
            user_id=user.id,
            email=user.email,
            full_name=user.full_name,
            is_active=membership.is_active,
            all_branches=membership.all_branches,
            branch_ids=branches[membership.id],
            roles=[role.name for role in roles[membership.id]],
            role_ids=[role.id for role in roles[membership.id]],
            has_pin=membership.pin_hash is not None,
        )
        for membership, user in rows
    ]


def _get_membership(ctx: Context, membership_id: uuid.UUID) -> Membership:
    membership = ctx.db.scalar(
        select(Membership).where(
            Membership.organization_id == ctx.organization_id, Membership.id == membership_id
        )
    )
    if membership is None:
        raise NotFound("Staff member not found.")
    return membership


def _check_branches(ctx: Context, branch_ids: list[uuid.UUID]) -> None:
    found = ctx.db.scalars(
        select(Branch.id).where(
            Branch.organization_id == ctx.organization_id, Branch.id.in_(branch_ids)
        )
    ).all()
    if set(found) != set(branch_ids):
        raise NotFound("One of the branches was not found.")


def update_member(ctx: Context, membership_id: uuid.UUID, data: MemberUpdate) -> MemberOutput:
    # Locking the organization stops two owners from removing each other at the same moment.
    ctx.db.execute(
        select(Organization.id).where(Organization.id == ctx.organization_id).with_for_update()
    )
    membership = _get_membership(ctx, membership_id)
    current = repository.permissions_of(ctx.db, ctx.organization_id, membership.id)
    _refuse_escalation(ctx, current)
    if data.role_ids is not None:
        roles = [_get_role(ctx, role_id) for role_id in data.role_ids]
        _refuse_escalation(ctx, {item for role in roles for item in role.permissions})
        repository.replace_roles(ctx.db, ctx.organization_id, membership.id, data.role_ids)
    if data.branch_access is not None:
        _check_branches(ctx, data.branch_access.branch_ids)
        membership.all_branches = data.branch_access.all_branches
        repository.replace_branches(
            ctx.db, ctx.organization_id, membership.id, data.branch_access.branch_ids
        )
    if data.is_active is not None:
        membership.is_active = data.is_active
    ctx.db.flush()
    if repository.active_owner_count(ctx.db, ctx.organization_id) == 0:
        raise RuleViolation("A business must keep at least one active owner.", code="last_owner")
    record(ctx, "member.updated", "membership", membership.id, changes=data.model_dump(mode="json"))
    ctx.db.flush()
    return list_members(ctx, membership.id)[0]


# Manager PIN ---------------------------------------------------------------------------------


def set_pin(ctx: Context, user: User, data: PinInput) -> None:
    if not security.verify_password(data.password.get_secret_value(), user.password_hash):
        raise AppError("Your password is not correct.", code="wrong_password")
    if ctx.membership_id is None:
        raise Forbidden("Only staff can set a PIN.")
    membership = _get_membership(ctx, ctx.membership_id)
    membership.pin_hash = security.hash_password(data.pin.get_secret_value())
    membership.pin_failures = 0
    membership.pin_locked_until = None
    record(ctx, "member.pin_changed", "membership", membership.id)


def verify_approval(
    ctx: Context, approval: ManagerApproval, permission: Permission, branch_id: uuid.UUID
) -> uuid.UUID:
    """Check a manager's PIN and authority. Returns the approving membership."""
    membership = ctx.db.scalar(
        select(Membership).where(
            Membership.organization_id == ctx.organization_id,
            Membership.id == approval.membership_id,
            Membership.is_active,
        )
    )
    if membership is None or membership.pin_hash is None:
        raise Forbidden("This person cannot approve. They must set a PIN first.", code="no_pin")
    now = datetime.now(UTC)
    if membership.pin_locked_until and membership.pin_locked_until > now:
        raise Forbidden("Too many wrong PINs. Try again in 15 minutes.", code="pin_locked")
    if not security.verify_password(approval.pin.get_secret_value(), membership.pin_hash):
        _record_pin_failure(ctx, membership.id)
        raise Forbidden("The PIN is not correct.", code="wrong_pin")
    if membership.pin_failures:
        membership.pin_failures = 0
        membership.pin_locked_until = None
    held = repository.permissions_of(ctx.db, ctx.organization_id, membership.id)
    if permission.value not in held:
        raise Forbidden("This person is not allowed to approve this.", code="approver_forbidden")
    if not membership.all_branches and branch_id not in repository.branches_of(
        ctx.db, ctx.organization_id, membership.id
    ):
        raise Forbidden("This person cannot approve for this branch.", code="approver_forbidden")
    return membership.id


def _record_pin_failure(ctx: Context, membership_id: uuid.UUID) -> None:
    # Saved separately, because the refused action is about to be rolled back.
    with session_scope(ctx.organization_id, ctx.user_id) as db:
        membership = db.scalar(
            select(Membership).where(Membership.id == membership_id).with_for_update()
        )
        if membership is None:
            return
        membership.pin_failures += 1
        if membership.pin_failures >= PIN_MAX_FAILURES:
            membership.pin_locked_until = datetime.now(UTC) + PIN_LOCK
            membership.pin_failures = 0
        db.add(
            AuditEntry(
                organization_id=ctx.organization_id,
                user_id=ctx.user_id,
                action="member.wrong_pin",
                entity_type="membership",
                entity_id=membership_id,
                details={},
                request_id=ctx.request_id,
            )
        )


# Invitations ---------------------------------------------------------------------------------


def list_invitations(ctx: Context) -> list[Invitation]:
    return list(
        ctx.db.scalars(
            select(Invitation)
            .where(Invitation.organization_id == ctx.organization_id)
            .order_by(Invitation.created_at.desc())
            .limit(200)
        )
    )


def invite(ctx: Context, data: InvitationCreate) -> Invitation:
    role = _get_role(ctx, data.role_id)
    _refuse_escalation(ctx, set(role.permissions))
    _check_branches(ctx, data.branch_access.branch_ids)
    existing = accounts.user_by_email(ctx.db, data.email)
    if existing and repository.membership_of(ctx.db, ctx.organization_id, existing.id):
        raise Conflict("This person already works here.", code="already_member")
    now = datetime.now(UTC)
    for earlier in ctx.db.scalars(
        select(Invitation).where(
            Invitation.organization_id == ctx.organization_id,
            Invitation.email == data.email,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
        )
    ):
        earlier.revoked_at = now
    ctx.db.flush()

    settings = get_settings()
    # The organization is part of the token, so the invitation can be found under its own rules.
    token = f"{ctx.organization_id.hex}.{security.new_token()}"
    invitation = Invitation(
        organization_id=ctx.organization_id,
        email=data.email,
        role_id=role.id,
        invited_by_id=ctx.membership_id,
        all_branches=data.branch_access.all_branches,
        branch_ids=data.branch_access.branch_ids,
        token_hash=security.token_hash(token),
        expires_at=now + timedelta(days=settings.invitation_days),
    )
    ctx.db.add(invitation)
    ctx.db.flush()
    organization = ctx.db.get_one(Organization, ctx.organization_id)
    queue_email(
        ctx.db,
        data.email,
        f"Join {organization.name} on BusinessOS",
        f"Hello,\n\nYou are invited to join {organization.name} as {role.name}.\n"
        f"Accept within {settings.invitation_days} days:\n"
        f"{settings.public_app_url}/invitation#token={token}\n",
        ctx.organization_id,
    )
    record(ctx, "invitation.sent", "invitation", invitation.id, email=data.email, role=role.name)
    return invitation


def revoke_invitation(ctx: Context, invitation_id: uuid.UUID) -> None:
    invitation = ctx.db.scalar(
        select(Invitation).where(
            Invitation.organization_id == ctx.organization_id, Invitation.id == invitation_id
        )
    )
    if invitation is None:
        raise NotFound("Invitation not found.")
    if invitation.accepted_at is None and invitation.revoked_at is None:
        invitation.revoked_at = datetime.now(UTC)
        record(ctx, "invitation.revoked", "invitation", invitation.id)


def _open_invitation(db: Session, token: str, user_id: uuid.UUID | None) -> Invitation:
    problem = AppError(
        "This invitation has expired or was already used.", code="invalid_invitation"
    )
    try:
        organization_id = uuid.UUID(hex=token.split(".", 1)[0])
    except ValueError:
        raise problem from None
    set_tenant(db, organization_id=organization_id, user_id=user_id)
    invitation = repository.open_invitation(db, security.token_hash(token), datetime.now(UTC))
    if invitation is None:
        raise problem
    return invitation


def preview_invitation(db: Session, token: str) -> InvitationPreview:
    invitation = _open_invitation(db, token, None)
    organization = db.get_one(Organization, invitation.organization_id)
    return InvitationPreview(
        organization_name=organization.name,
        email=invitation.email,
        has_account=accounts.user_by_email(db, invitation.email) is not None,
    )


def accept_invitation(db: Session, data: InvitationAccept, signed_in: User | None) -> User:
    invitation = _open_invitation(db, data.token, signed_in.id if signed_in else None)
    user = accounts.user_by_email(db, invitation.email)
    if user is not None:
        if signed_in is None or signed_in.id != user.id:
            raise Forbidden(
                f"Sign in as {invitation.email} to accept this invitation.", code="sign_in_first"
            )
    else:
        if not data.full_name or not data.password:
            raise AppError("Enter your name and choose a password.", code="details_required")
        user = User(
            id=new_id(),
            email=invitation.email,
            full_name=data.full_name,
            password_hash=security.hash_password(data.password.get_secret_value()),
        )
        db.add(user)
        db.flush()

    membership = repository.membership_of(db, invitation.organization_id, user.id)
    if membership is not None:
        raise Conflict("You already work here.", code="already_member")
    membership = Membership(
        id=new_id(),
        organization_id=invitation.organization_id,
        user_id=user.id,
        all_branches=invitation.all_branches,
    )
    db.add(membership)
    db.flush()
    repository.replace_roles(db, invitation.organization_id, membership.id, [invitation.role_id])
    repository.replace_branches(
        db, invitation.organization_id, membership.id, invitation.branch_ids
    )
    invitation.accepted_at = datetime.now(UTC)
    db.add(
        AuditEntry(
            organization_id=invitation.organization_id,
            user_id=user.id,
            action="invitation.accepted",
            entity_type="membership",
            entity_id=membership.id,
            details={},
        )
    )
    return user
