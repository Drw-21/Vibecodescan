import uuid
from datetime import datetime

from pydantic import Field, SecretStr, model_validator

from app.core.permissions import Permission
from app.core.schemas import Input, Output
from app.modules.authentication.schemas import AnyPassword, Email, NewPassword


class RoleInput(Input):
    name: str = Field(min_length=1, max_length=100)
    permissions: list[Permission] = Field(max_length=100)


class RoleOutput(Output):
    id: uuid.UUID
    name: str
    permissions: list[str]
    is_system: bool


class BranchAccess(Input):
    all_branches: bool = False
    branch_ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)

    @model_validator(mode="after")
    def needs_a_branch(self) -> "BranchAccess":
        if not self.all_branches and not self.branch_ids:
            raise ValueError("Choose at least one branch, or all branches")
        return self


class MemberUpdate(Input):
    role_ids: list[uuid.UUID] | None = Field(default=None, min_length=1, max_length=20)
    branch_access: BranchAccess | None = None
    is_active: bool | None = None


class MemberOutput(Output):
    id: uuid.UUID
    user_id: uuid.UUID
    email: str
    full_name: str
    is_active: bool
    all_branches: bool
    branch_ids: list[uuid.UUID]
    roles: list[str]
    role_ids: list[uuid.UUID]
    has_pin: bool


class PinInput(Input):
    password: AnyPassword
    pin: SecretStr = Field(min_length=4, max_length=8)

    @model_validator(mode="after")
    def digits_only(self) -> "PinInput":
        pin = self.pin.get_secret_value()
        if not pin.isdigit() or len(set(pin)) < 2:
            raise ValueError("Use 4 to 8 digits that are not all the same")
        return self


class InvitationCreate(Input):
    email: Email
    role_id: uuid.UUID
    branch_access: BranchAccess


class InvitationOutput(Output):
    id: uuid.UUID
    email: str
    role_id: uuid.UUID
    expires_at: datetime
    accepted_at: datetime | None
    revoked_at: datetime | None


class InvitationPreview(Output):
    organization_name: str
    email: str
    has_account: bool


class InvitationToken(Input):
    token: str = Field(min_length=40, max_length=200)


class InvitationAccept(InvitationToken):
    """A new person gives a name and password. Someone with an account signs in instead."""

    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    password: NewPassword | None = None


class ManagerApproval(Input):
    """A manager confirms a restricted action at someone else's till."""

    membership_id: uuid.UUID
    pin: SecretStr = Field(min_length=4, max_length=8)


class MyAccess(Output):
    membership_id: uuid.UUID
    permissions: list[str]
    all_branches: bool
    branch_ids: list[uuid.UUID]
    has_pin: bool
