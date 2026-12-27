import uuid

from fastapi import APIRouter

from app.api.dependencies import AnyMember, CurrentSignIn, Database, allowed
from app.core.context import Context
from app.core.permissions import Permission
from app.modules.organizations import service
from app.modules.organizations.schemas import (
    BranchCreate,
    BranchOutput,
    BranchUpdate,
    DeviceCreate,
    DeviceOutput,
    DeviceUpdate,
    OrganizationCreate,
    OrganizationOutput,
    OrganizationUpdate,
)

router = APIRouter(tags=["Organizations"])
BASE = "/organizations/{organization_id}"


@router.post("/organizations", status_code=201)
def create_organization(
    data: OrganizationCreate, signed_in: CurrentSignIn, db: Database
) -> OrganizationOutput:
    organization = service.create_organization(db, signed_in.user.id, data)
    return OrganizationOutput.model_validate(organization)


@router.get(BASE + "/settings")
def read_settings(ctx: AnyMember) -> OrganizationOutput:
    return OrganizationOutput.model_validate(service.get_organization(ctx))


@router.patch(BASE + "/settings")
def update_settings(
    data: OrganizationUpdate, ctx: Context = allowed(Permission.ORGANIZATION_MANAGE)
) -> OrganizationOutput:
    return OrganizationOutput.model_validate(service.update_organization(ctx, data))


@router.get(BASE + "/branches")
def list_branches(ctx: AnyMember) -> list[BranchOutput]:
    return [BranchOutput.model_validate(item) for item in service.list_branches(ctx)]


@router.post(BASE + "/branches", status_code=201)
def create_branch(
    data: BranchCreate, ctx: Context = allowed(Permission.ORGANIZATION_MANAGE)
) -> BranchOutput:
    return BranchOutput.model_validate(service.create_branch(ctx, data))


@router.patch(BASE + "/branches/{branch_id}")
def update_branch(
    branch_id: uuid.UUID,
    data: BranchUpdate,
    ctx: Context = allowed(Permission.ORGANIZATION_MANAGE),
) -> BranchOutput:
    return BranchOutput.model_validate(service.update_branch(ctx, branch_id, data))


@router.get(BASE + "/devices")
def list_devices(ctx: AnyMember) -> list[DeviceOutput]:
    return [DeviceOutput.model_validate(item) for item in service.list_devices(ctx)]


@router.post(BASE + "/devices", status_code=201)
def create_device(
    data: DeviceCreate, ctx: Context = allowed(Permission.DEVICES_MANAGE)
) -> DeviceOutput:
    return DeviceOutput.model_validate(service.create_device(ctx, data))


@router.patch(BASE + "/devices/{device_id}")
def update_device(
    device_id: uuid.UUID, data: DeviceUpdate, ctx: Context = allowed(Permission.DEVICES_MANAGE)
) -> DeviceOutput:
    return DeviceOutput.model_validate(service.update_device(ctx, device_id, data))
