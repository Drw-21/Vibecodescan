"""Who is asking, for which organization, and what they are allowed to do."""

import uuid
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.core.errors import Forbidden
from app.core.permissions import Permission


@dataclass(frozen=True)
class Context:
    """Passed to every service call. ``branch_ids`` is None when all branches are allowed."""

    db: Session
    organization_id: uuid.UUID
    user_id: uuid.UUID | None
    membership_id: uuid.UUID | None
    currency: str
    timezone: ZoneInfo
    permissions: frozenset[Permission] = field(default_factory=frozenset)
    branch_ids: frozenset[uuid.UUID] | None = None
    request_id: str | None = None

    def can(self, permission: Permission) -> bool:
        return permission in self.permissions

    def require(self, permission: Permission) -> None:
        if permission not in self.permissions:
            raise Forbidden("You do not have permission to do this.", permission=permission.value)

    def require_branch(self, branch_id: uuid.UUID) -> None:
        if self.branch_ids is not None and branch_id not in self.branch_ids:
            raise Forbidden("You do not have access to this branch.", code="branch_forbidden")
