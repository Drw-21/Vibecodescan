"""The one place that knows every module: endpoints, hooks and background handlers."""

from fastapi import APIRouter

from app.modules.audit.router import router as audit_router
from app.modules.authentication.router import router as authentication_router
from app.modules.members.router import router as members_router
from app.modules.members.service import set_up_owner
from app.modules.organizations.router import router as organizations_router
from app.modules.organizations.service import organization_created

ROUTERS: list[APIRouter] = [
    authentication_router,
    organizations_router,
    members_router,
    audit_router,
]


def register_hooks() -> None:
    organization_created.register(set_up_owner)
