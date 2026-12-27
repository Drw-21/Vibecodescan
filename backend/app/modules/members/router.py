import uuid

from fastapi import APIRouter, Request, Response

from app.api.dependencies import (
    AnyMember,
    CurrentSignIn,
    Database,
    OptionalSignIn,
    allowed,
    client_of,
)
from app.core.context import Context
from app.core.permissions import Permission
from app.modules.authentication import service as authentication
from app.modules.authentication.router import describe, set_session_cookie
from app.modules.authentication.schemas import Me
from app.modules.members import service
from app.modules.members.schemas import (
    InvitationAccept,
    InvitationCreate,
    InvitationOutput,
    InvitationPreview,
    InvitationToken,
    MemberOutput,
    MemberUpdate,
    MyAccess,
    PinInput,
    RoleInput,
    RoleOutput,
)

router = APIRouter(tags=["Staff and roles"])
BASE = "/organizations/{organization_id}"
MANAGE = Permission.MEMBERS_MANAGE


@router.get(BASE + "/me")
def my_access(ctx: AnyMember) -> MyAccess:
    me = service.list_members(ctx, ctx.membership_id)[0]
    return MyAccess(
        membership_id=me.id,
        permissions=sorted(ctx.permissions),
        all_branches=me.all_branches,
        branch_ids=me.branch_ids,
        has_pin=me.has_pin,
    )


@router.put(BASE + "/me/pin", status_code=204)
def set_my_pin(data: PinInput, ctx: AnyMember, signed_in: CurrentSignIn) -> None:
    service.set_pin(ctx, signed_in.user, data)


@router.get(BASE + "/roles")
def list_roles(ctx: Context = allowed(MANAGE)) -> list[RoleOutput]:
    return [RoleOutput.model_validate(role) for role in service.list_roles(ctx)]


@router.post(BASE + "/roles", status_code=201)
def create_role(data: RoleInput, ctx: Context = allowed(MANAGE)) -> RoleOutput:
    return RoleOutput.model_validate(service.create_role(ctx, data))


@router.put(BASE + "/roles/{role_id}")
def update_role(role_id: uuid.UUID, data: RoleInput, ctx: Context = allowed(MANAGE)) -> RoleOutput:
    return RoleOutput.model_validate(service.update_role(ctx, role_id, data))


@router.get(BASE + "/members")
def list_members(ctx: Context = allowed(MANAGE)) -> list[MemberOutput]:
    return service.list_members(ctx)


@router.get(BASE + "/approvers")
def list_approvers(ctx: AnyMember) -> list[dict[str, str]]:
    """Names of colleagues with a PIN, so a cashier can pick who is approving."""
    return [
        {"membership_id": str(member.id), "full_name": member.full_name}
        for member in service.list_members(ctx)
        if member.has_pin and member.is_active
    ]


@router.patch(BASE + "/members/{membership_id}")
def update_member(
    membership_id: uuid.UUID, data: MemberUpdate, ctx: Context = allowed(MANAGE)
) -> MemberOutput:
    return service.update_member(ctx, membership_id, data)


@router.get(BASE + "/invitations")
def list_invitations(ctx: Context = allowed(MANAGE)) -> list[InvitationOutput]:
    return [InvitationOutput.model_validate(item) for item in service.list_invitations(ctx)]


@router.post(BASE + "/invitations", status_code=201)
def invite(data: InvitationCreate, ctx: Context = allowed(MANAGE)) -> InvitationOutput:
    return InvitationOutput.model_validate(service.invite(ctx, data))


@router.delete(BASE + "/invitations/{invitation_id}", status_code=204)
def revoke_invitation(invitation_id: uuid.UUID, ctx: Context = allowed(MANAGE)) -> None:
    service.revoke_invitation(ctx, invitation_id)


@router.post("/auth/invitation/preview")
def preview_invitation(data: InvitationToken, db: Database) -> InvitationPreview:
    return service.preview_invitation(db, data.token)


@router.post("/auth/invitation/accept")
def accept_invitation(
    data: InvitationAccept,
    request: Request,
    response: Response,
    db: Database,
    signed_in: OptionalSignIn,
) -> Me:
    user = service.accept_invitation(db, data, signed_in.user if signed_in else None)
    if signed_in:
        return describe(db, user, signed_in.token)
    token = authentication.start_session(db, user, client_of(request))
    set_session_cookie(response, token)
    return describe(db, user, token)
