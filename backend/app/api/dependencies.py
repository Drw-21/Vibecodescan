"""Turns an HTTP request into a checked ``Context``. Every business endpoint goes through here."""

import uuid
from dataclasses import dataclass
from typing import Annotated, Any
from zoneinfo import ZoneInfo

import structlog
from fastapi import Depends, Header, Path, Request
from sqlalchemy.orm import Session

from app.core import security
from app.core.config import get_settings
from app.core.context import Context
from app.core.db import request_session, set_tenant
from app.core.errors import Forbidden, NotAuthenticated, NotFound
from app.core.permissions import Permission
from app.modules.authentication import service as authentication
from app.modules.authentication.models import User, UserSession
from app.modules.members import repository as members
from app.modules.organizations.models import Organization

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

# "function" scope commits before the response is sent, so a success message is never premature.
Database = Annotated[Session, Depends(request_session, scope="function")]
IdempotencyKey = Annotated[str | None, Header(alias="Idempotency-Key", max_length=100)]


@dataclass(frozen=True)
class SignedIn:
    user: User
    session: UserSession
    token: str


def client_of(request: Request) -> authentication.Client:
    return authentication.Client(
        ip_address=request.client.host if request.client else "unknown",
        user_agent=request.headers.get("user-agent"),
    )


def optional_sign_in(request: Request, db: Database) -> SignedIn | None:
    token = request.cookies.get(get_settings().session_cookie_name)
    if not token:
        return None
    found = authentication.resolve_session(db, token)
    if not found:
        return None
    # The cookie is sent automatically, so changes also need a value only our own pages can read.
    if request.method not in SAFE_METHODS and not security.csrf_matches(
        token, request.headers.get("x-csrf-token")
    ):
        raise Forbidden("Your page is out of date. Reload and try again.", code="csrf_failed")
    session, user = found
    set_tenant(db, organization_id=None, user_id=user.id)
    structlog.contextvars.bind_contextvars(user_id=str(user.id))
    return SignedIn(user=user, session=session, token=token)


def require_sign_in(
    signed_in: Annotated[SignedIn | None, Depends(optional_sign_in, scope="function")],
) -> SignedIn:
    if signed_in is None:
        raise NotAuthenticated("Please sign in.")
    return signed_in


CurrentSignIn = Annotated[SignedIn, Depends(require_sign_in, scope="function")]
OptionalSignIn = Annotated[SignedIn | None, Depends(optional_sign_in, scope="function")]


def organization_context(
    request: Request,
    db: Database,
    signed_in: CurrentSignIn,
    organization_id: Annotated[uuid.UUID, Path()],
) -> Context:
    set_tenant(db, organization_id=organization_id, user_id=signed_in.user.id)
    membership = members.membership_of(db, organization_id, signed_in.user.id)
    organization = db.get(Organization, organization_id) if membership else None
    if membership is None or organization is None or not membership.is_active:
        # "Not found" rather than "forbidden", so nobody can discover which organizations exist.
        raise NotFound("Organization not found.")
    # Holding on to it keeps it in the session, so services do not load it again.
    db.info["organization"] = organization
    structlog.contextvars.bind_contextvars(organization_id=str(organization_id))
    held = members.permissions_of(db, organization_id, membership.id)
    return Context(
        db=db,
        organization_id=organization_id,
        user_id=signed_in.user.id,
        membership_id=membership.id,
        currency=organization.currency,
        timezone=ZoneInfo(organization.timezone),
        permissions=frozenset(Permission(item) for item in held if item in Permission),
        branch_ids=None
        if membership.all_branches
        else members.branches_of(db, organization_id, membership.id),
        request_id=getattr(request.state, "request_id", None),
    )


AnyMember = Annotated[Context, Depends(organization_context, scope="function")]


class RequirePermission:
    """A dependency that refuses the request unless the person holds the permission."""

    def __init__(self, *permissions: Permission) -> None:
        self.permissions = permissions

    def __call__(self, ctx: AnyMember) -> Context:
        for permission in self.permissions:
            ctx.require(permission)
        return ctx


def allowed(*permissions: Permission) -> Any:
    return Depends(RequirePermission(*permissions), scope="function")
