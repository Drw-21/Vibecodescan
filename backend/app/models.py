"""Imports every model, so Alembic and SQLAlchemy know about all tables."""

from app.core.db import Base
from app.modules.audit import models as audit
from app.modules.authentication import models as authentication
from app.modules.members import models as members
from app.modules.organizations import models as organizations
from app.modules.platform import models as platform

__all__ = ["Base", "audit", "authentication", "members", "organizations", "platform"]
