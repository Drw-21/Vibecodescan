"""Imports every model, so Alembic and SQLAlchemy know about all tables."""

from app.core.db import Base
from app.modules.accounting import models as accounting
from app.modules.analyst import models as analyst
from app.modules.audit import models as audit
from app.modules.authentication import models as authentication
from app.modules.catalog import models as catalog
from app.modules.customers import models as customers
from app.modules.employees import models as employees
from app.modules.expenses import models as expenses
from app.modules.insights import models as insights
from app.modules.inventory import models as inventory
from app.modules.members import models as members
from app.modules.organizations import models as organizations
from app.modules.payments import models as payments
from app.modules.pharmacy import models as pharmacy
from app.modules.platform import models as platform
from app.modules.purchasing import models as purchasing
from app.modules.sales import models as sales
from app.modules.sync import models as sync
from app.modules.taxes import models as taxes

__all__ = [
    "Base",
    "accounting",
    "analyst",
    "audit",
    "authentication",
    "catalog",
    "customers",
    "employees",
    "expenses",
    "insights",
    "inventory",
    "members",
    "organizations",
    "payments",
    "pharmacy",
    "platform",
    "purchasing",
    "sales",
    "sync",
    "taxes",
]
