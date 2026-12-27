"""Imports every model, so Alembic and SQLAlchemy know about all tables."""

from app.core.db import Base
from app.modules.accounting import models as accounting
from app.modules.audit import models as audit
from app.modules.authentication import models as authentication
from app.modules.catalog import models as catalog
from app.modules.inventory import models as inventory
from app.modules.members import models as members
from app.modules.organizations import models as organizations
from app.modules.platform import models as platform
from app.modules.taxes import models as taxes

__all__ = [
    "Base",
    "accounting",
    "audit",
    "authentication",
    "catalog",
    "inventory",
    "members",
    "organizations",
    "platform",
    "taxes",
]
