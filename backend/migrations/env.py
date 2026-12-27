"""Runs migrations with the owner account. The application account cannot change tables."""

from alembic import context
from sqlalchemy import create_engine

from app.core.config import get_settings
from app.models import Base


def _url() -> str:
    settings = get_settings()
    if settings.migration_database_url is None:
        raise RuntimeError("Set BUSINESSOS_MIGRATION_DATABASE_URL to run migrations")
    return settings.migration_database_url.get_secret_value()


def run() -> None:
    engine = create_engine(_url(), connect_args={"options": "-c lock_timeout=10000"})
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=Base.metadata,
            compare_type=True,
            transaction_per_migration=True,
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


run()
