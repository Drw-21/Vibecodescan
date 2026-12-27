import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.context import Context
from app.core.db import set_tenant
from app.core.errors import Conflict, NotFound, RuleViolation
from app.core.hooks import Hook
from app.core.ids import new_id
from app.modules.audit.service import record
from app.modules.organizations.models import Branch, Device, Organization
from app.modules.organizations.schemas import (
    BranchCreate,
    BranchUpdate,
    DeviceCreate,
    DeviceUpdate,
    OrganizationCreate,
    OrganizationUpdate,
)

# Called inside the creating transaction, so an organization is never half set up.
organization_created: Hook[[Session, Organization, uuid.UUID]] = Hook("organization_created")

REQUIRED_FIELDS = {
    "name",
    "industry",
    "country",
    "timezone",
    "locale",
    "fiscal_year_start_month",
    "tax_registered",
    "prices_include_tax",
    "cashier_discount_limit",
    "offline_limit_hours",
    "pharmacy_enabled",
    "attendance_enabled",
    "analyst_enabled",
    "loyalty_spend_per_point",
    "loyalty_point_value",
    "is_active",
}


def create_organization(db: Session, user_id: uuid.UUID, data: OrganizationCreate) -> Organization:
    organization = Organization(
        id=new_id(), **data.model_dump(exclude={"branch_name", "branch_code"})
    )
    set_tenant(db, organization_id=organization.id, user_id=user_id)
    db.add(organization)
    db.flush()
    branch = Branch(
        id=new_id(),
        organization_id=organization.id,
        name=data.branch_name,
        code=data.branch_code,
    )
    db.add(branch)
    db.flush()
    _add_first_till(db, branch)
    organization_created(db, organization, user_id)
    return organization


def _add_first_till(db: Session, branch: Branch) -> None:
    """Every branch can sell straight away. More tills can be added later."""
    db.add(
        Device(
            organization_id=branch.organization_id, branch_id=branch.id, name="Till 1", code="T01"
        )
    )
    db.flush()


def get_organization(ctx: Context) -> Organization:
    organization = ctx.db.get(Organization, ctx.organization_id)
    if organization is None:
        raise NotFound("Organization not found.")
    return organization


def apply_changes(target: object, changes: dict[str, object]) -> dict[str, object]:
    """Copy provided fields, refusing to blank a required one. Returns what changed."""
    changed: dict[str, object] = {}
    for name, value in changes.items():
        if value is None and name in REQUIRED_FIELDS:
            raise RuleViolation(f"{name.replace('_', ' ').capitalize()} cannot be empty.")
        if getattr(target, name) != value:
            changed[name] = value
            setattr(target, name, value)
    return changed


def update_organization(ctx: Context, data: OrganizationUpdate) -> Organization:
    organization = get_organization(ctx)
    changed = apply_changes(organization, data.model_dump(exclude_unset=True))
    if changed:
        record(ctx, "organization.updated", "organization", organization.id, changes=changed)
    return organization


def list_branches(ctx: Context) -> list[Branch]:
    query = select(Branch).where(Branch.organization_id == ctx.organization_id)
    if ctx.branch_ids is not None:
        query = query.where(Branch.id.in_(ctx.branch_ids))
    return list(ctx.db.scalars(query.order_by(Branch.name)))


def get_branch(ctx: Context, branch_id: uuid.UUID, *, must_be_active: bool = False) -> Branch:
    branch = ctx.db.scalar(
        select(Branch).where(Branch.organization_id == ctx.organization_id, Branch.id == branch_id)
    )
    if branch is None:
        raise NotFound("Branch not found.")
    ctx.require_branch(branch_id)
    if must_be_active and not branch.is_active:
        raise RuleViolation("This branch is closed.", code="branch_inactive")
    return branch


def create_branch(ctx: Context, data: BranchCreate) -> Branch:
    taken = ctx.db.scalar(
        select(Branch.id).where(
            Branch.organization_id == ctx.organization_id, Branch.code == data.code
        )
    )
    if taken:
        raise Conflict("Another branch already uses this code.", code="code_taken")
    branch = Branch(organization_id=ctx.organization_id, **data.model_dump())
    ctx.db.add(branch)
    ctx.db.flush()
    _add_first_till(ctx.db, branch)
    record(ctx, "branch.created", "branch", branch.id, name=branch.name, code=branch.code)
    return branch


def update_branch(ctx: Context, branch_id: uuid.UUID, data: BranchUpdate) -> Branch:
    branch = get_branch(ctx, branch_id)
    changed = apply_changes(branch, data.model_dump(exclude_unset=True))
    if changed:
        record(ctx, "branch.updated", "branch", branch.id, changes=changed)
    return branch


def list_devices(ctx: Context) -> list[Device]:
    query = select(Device).where(Device.organization_id == ctx.organization_id)
    if ctx.branch_ids is not None:
        query = query.where(Device.branch_id.in_(ctx.branch_ids))
    return list(ctx.db.scalars(query.order_by(Device.code)))


def get_device(ctx: Context, device_id: uuid.UUID) -> Device:
    device = ctx.db.scalar(
        select(Device).where(Device.organization_id == ctx.organization_id, Device.id == device_id)
    )
    if device is None:
        raise NotFound("Till not found.")
    ctx.require_branch(device.branch_id)
    return device


def create_device(ctx: Context, data: DeviceCreate) -> Device:
    get_branch(ctx, data.branch_id, must_be_active=True)
    taken = ctx.db.scalar(
        select(Device.id).where(
            Device.organization_id == ctx.organization_id,
            Device.branch_id == data.branch_id,
            Device.code == data.code,
        )
    )
    if taken:
        raise Conflict("Another till of this branch already uses this code.", code="code_taken")
    device = Device(organization_id=ctx.organization_id, **data.model_dump())
    ctx.db.add(device)
    ctx.db.flush()
    record(ctx, "device.created", "device", device.id, code=device.code)
    return device


def update_device(ctx: Context, device_id: uuid.UUID, data: DeviceUpdate) -> Device:
    device = get_device(ctx, device_id)
    changed = apply_changes(device, data.model_dump(exclude_unset=True))
    if changed:
        record(ctx, "device.updated", "device", device.id, changes=changed)
    return device
