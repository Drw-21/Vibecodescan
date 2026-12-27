from fastapi import APIRouter, Request, Response

from app.api.dependencies import CurrentSignIn, Database, client_of
from app.core import security
from app.core.config import get_settings
from app.core.db import set_tenant
from app.modules.authentication import repository, service
from app.modules.authentication.models import User
from app.modules.authentication.schemas import (
    LoginInput,
    Me,
    OrganizationSummary,
    PasswordChange,
    PasswordResetConfirm,
    PasswordResetRequest,
    RegisterInput,
    TwoStepDisable,
    TwoStepEnable,
    TwoStepSetup,
    UserOutput,
)
from app.modules.members import repository as members

router = APIRouter(prefix="/auth", tags=["Sign-in"])


def set_session_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=settings.session_absolute_days * 86_400,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
        path="/",
    )


def describe(db: Database, user: User, token: str) -> Me:
    db.flush()
    set_tenant(db, organization_id=None, user_id=user.id)
    organizations = []
    for organization_id, name, membership_id in members.organizations_of(db, user.id):
        set_tenant(db, organization_id=organization_id, user_id=user.id)
        roles = members.roles_by_member(db, organization_id, [membership_id])[membership_id]
        organizations.append(
            OrganizationSummary(id=organization_id, name=name, roles=[role.name for role in roles])
        )
    return Me(
        user=UserOutput.model_validate(user),
        organizations=organizations,
        csrf_token=security.csrf_token(token),
    )


@router.post("/register", status_code=201)
def register(data: RegisterInput, request: Request, response: Response, db: Database) -> Me:
    user, token = service.register(db, data, client_of(request))
    set_session_cookie(response, token)
    return describe(db, user, token)


@router.post("/login")
def log_in(data: LoginInput, request: Request, response: Response, db: Database) -> Me:
    user, token = service.log_in(db, data, client_of(request))
    set_session_cookie(response, token)
    return describe(db, user, token)


@router.post("/logout", status_code=204)
def log_out(signed_in: CurrentSignIn, response: Response, db: Database) -> None:
    db.delete(signed_in.session)
    response.delete_cookie(get_settings().session_cookie_name, path="/")


@router.post("/logout-everywhere", status_code=204)
def log_out_everywhere(signed_in: CurrentSignIn, response: Response, db: Database) -> None:
    repository.delete_sessions(db, signed_in.user.id)
    response.delete_cookie(get_settings().session_cookie_name, path="/")


@router.get("/me")
def me(signed_in: CurrentSignIn, db: Database) -> Me:
    return describe(db, signed_in.user, signed_in.token)


@router.post("/password-reset", status_code=202)
def request_password_reset(data: PasswordResetRequest, db: Database) -> dict[str, str]:
    service.request_password_reset(db, data.email)
    return {"message": "If this email has an account, a reset link is on its way."}


@router.post("/password-reset/confirm", status_code=204)
def confirm_password_reset(data: PasswordResetConfirm, db: Database) -> None:
    service.confirm_password_reset(db, data)


@router.post("/password", status_code=204)
def change_password(data: PasswordChange, signed_in: CurrentSignIn, db: Database) -> None:
    service.change_password(db, signed_in.user, signed_in.session.id, data)


@router.post("/two-step/setup")
def set_up_two_step(signed_in: CurrentSignIn) -> TwoStepSetup:
    return service.begin_two_step(signed_in.user)


@router.post("/two-step/enable", status_code=204)
def enable_two_step(data: TwoStepEnable, signed_in: CurrentSignIn) -> None:
    service.enable_two_step(signed_in.user, data.one_time_code)


@router.post("/two-step/disable", status_code=204)
def disable_two_step(data: TwoStepDisable, signed_in: CurrentSignIn) -> None:
    service.disable_two_step(signed_in.user, data.password.get_secret_value())
