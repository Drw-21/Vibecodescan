import uuid
from typing import Annotated

from pydantic import AfterValidator, EmailStr, Field, SecretStr

from app.core.schemas import Input, Output


def _lower(value: str) -> str:
    return value.lower()


def _strong_enough(value: SecretStr) -> SecretStr:
    password = value.get_secret_value()
    if len(password) < 10:
        raise ValueError("Use at least 10 characters")
    if len(password) > 200:
        raise ValueError("Use at most 200 characters")
    if len(set(password)) < 5 or password.isdigit():
        raise ValueError("This password is too easy to guess")
    return value


Email = Annotated[EmailStr, AfterValidator(_lower)]
NewPassword = Annotated[SecretStr, AfterValidator(_strong_enough)]
AnyPassword = Annotated[SecretStr, Field(max_length=200)]
OneTimeCode = Annotated[str, Field(pattern=r"^\d{6}$")]


class RegisterInput(Input):
    email: Email
    full_name: str = Field(min_length=1, max_length=200)
    password: NewPassword


class LoginInput(Input):
    email: Email
    password: AnyPassword
    one_time_code: OneTimeCode | None = None


class PasswordResetRequest(Input):
    email: Email


class PasswordResetConfirm(Input):
    token: str = Field(min_length=20, max_length=200)
    password: NewPassword


class PasswordChange(Input):
    current_password: AnyPassword
    new_password: NewPassword


class TwoStepEnable(Input):
    one_time_code: OneTimeCode


class TwoStepDisable(Input):
    password: AnyPassword


class TwoStepSetup(Output):
    secret: str
    uri: str


class UserOutput(Output):
    id: uuid.UUID
    email: str
    full_name: str
    totp_enabled: bool


class OrganizationSummary(Output):
    id: uuid.UUID
    name: str
    roles: list[str]


class Me(Output):
    user: UserOutput
    organizations: list[OrganizationSummary]
    csrf_token: str
