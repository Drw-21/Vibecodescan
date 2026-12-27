"""Every test worker gets its own real PostgreSQL database, built by the real migrations.

The application connects with its restricted account, exactly as in production, so row-level
security is active in every test.
"""

import os
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import psycopg
import pytest

ADMIN_URL = os.environ.get(
    "TEST_ADMIN_DATABASE_URL", "postgresql://postgres:postgres@localhost:55432/postgres"
)
WORKER = os.environ.get("PYTEST_XDIST_WORKER", "main")
DATABASE = f"businessos_test_{WORKER}"
SERVER = ADMIN_URL.split("@", 1)[1].rsplit("/", 1)[0]
OWNER_URL = f"{ADMIN_URL.rsplit('/', 1)[0]}/{DATABASE}"

os.environ.update(
    BUSINESSOS_ENVIRONMENT="test",
    BUSINESSOS_LOG_LEVEL="ERROR",
    BUSINESSOS_DATABASE_URL=f"postgresql+psycopg://businessos_app:app@{SERVER}/{DATABASE}",
    BUSINESSOS_MIGRATION_DATABASE_URL=OWNER_URL.replace("postgresql://", "postgresql+psycopg://"),
    BUSINESSOS_SESSION_COOKIE_SECURE="false",
    BUSINESSOS_RATE_LIMIT_PER_MINUTE="0",
    BUSINESSOS_RATE_LIMIT_AUTH_PER_MINUTE="0",
    BUSINESSOS_REDIS_URL=os.environ.get("TEST_REDIS_URL", "redis://localhost:56379/1"),
)

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from tests.client import Api, Business  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def database() -> Iterator[None]:
    with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
        admin.execute("SELECT pg_advisory_lock(427001)")
        if not admin.execute("SELECT 1 FROM pg_roles WHERE rolname = 'businessos_app'").fetchone():
            admin.execute("CREATE ROLE businessos_app LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD 'app'")
        admin.execute("SELECT pg_advisory_unlock(427001)")
        admin.execute(f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)")
        admin.execute(f"CREATE DATABASE {DATABASE}")
    command.upgrade(Config("alembic.ini"), "head")
    yield
    from app.core.db import get_engine

    get_engine().dispose()


@pytest.fixture(scope="session")
def application(database: None) -> Any:
    from app.main import app

    return app


@pytest.fixture
def owner_db() -> Iterator[psycopg.Connection[Any]]:
    """A connection that skips row-level security, for checking what was really stored."""
    with psycopg.connect(OWNER_URL, autocommit=True) as connection:
        yield connection


@pytest.fixture
def new_api(application: Any) -> Iterator[Callable[[], Api]]:
    clients: list[TestClient] = []

    def build() -> Api:
        client = TestClient(application, raise_server_exceptions=False)
        clients.append(client)
        return Api(client)

    yield build
    for client in clients:
        client.close()


@pytest.fixture
def new_business(new_api: Callable[[], Api]) -> Callable[..., Business]:
    def build(**options: Any) -> Business:
        api = new_api()
        api.register(f"owner-{uuid.uuid4().hex[:12]}@example.com", "Test Owner")
        return Business.create(api, new_api, **options)

    return build


@pytest.fixture
def business(new_business: Callable[..., Business]) -> Business:
    return new_business()
