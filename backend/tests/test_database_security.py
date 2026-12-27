"""Checks that apply to every table and endpoint, including ones added in later phases."""

import uuid

import psycopg
import pytest

from app.api.dependencies import RequirePermission, organization_context, require_sign_in
from app.core.db import session_scope

# Tables about a person or the platform, not one business. Everything else must be isolated.
PLATFORM_TABLES = {
    "alembic_version",
    "users",
    "sessions",
    "password_resets",
    "login_attempts",
    "email_messages",
}
# Endpoints that work before signing in, on purpose.
PUBLIC_ENDPOINTS = {
    ("POST", "/api/v1/auth/register"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/password-reset"),
    ("POST", "/api/v1/auth/password-reset/confirm"),
    ("POST", "/api/v1/auth/invitation/preview"),
    ("POST", "/api/v1/auth/invitation/accept"),
    ("GET", "/health/live"),
    ("GET", "/health/ready"),
    ("GET", "/metrics"),
}


def business_tables(owner_db) -> list[str]:
    rows = owner_db.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
    ).fetchall()
    return [name for (name,) in rows if name not in PLATFORM_TABLES]


def test_every_business_table_is_isolated(owner_db):
    for table in business_tables(owner_db):
        enabled = owner_db.execute(
            "SELECT relrowsecurity FROM pg_class WHERE oid = %s::regclass", [table]
        ).fetchone()
        assert enabled[0], f"{table} has row-level security switched off"
        writable = owner_db.execute(
            "SELECT count(*) FROM pg_policies WHERE tablename = %s AND cmd = 'ALL'"
            " AND qual LIKE '%%current_organization_id()%%'"
            " AND with_check LIKE '%%current_organization_id()%%'",
            [table],
        ).fetchone()
        assert writable[0] == 1, f"{table} has no tenant policy"


def test_the_application_account_is_restricted(owner_db):
    role = owner_db.execute(
        "SELECT rolsuper, rolbypassrls, rolcreaterole FROM pg_roles WHERE rolname='businessos_app'"
    ).fetchone()
    assert role == (False, False, False)
    owned = owner_db.execute(
        "SELECT count(*) FROM pg_tables WHERE tableowner = 'businessos_app'"
    ).fetchone()
    assert owned[0] == 0


def test_links_between_business_tables_include_the_organization(owner_db):
    """Otherwise a record could point at another business's record."""
    rows = owner_db.execute(
        """
        SELECT c.conname, c.conrelid::regclass::text, c.confrelid::regclass::text,
               ARRAY(SELECT a.attname::text FROM unnest(c.conkey) k
                     JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k)
        FROM pg_constraint c WHERE c.contype = 'f'
        """
    ).fetchall()
    assert rows
    for name, source, target, columns in rows:
        if source in PLATFORM_TABLES or target in PLATFORM_TABLES or target == "organizations":
            continue
        assert "organization_id" in columns, f"{name}: {source} -> {target}"


def test_every_link_has_an_index(owner_db):
    missing = owner_db.execute(
        """
        SELECT c.conrelid::regclass::text, c.conname FROM pg_constraint c
        WHERE c.contype = 'f' AND NOT EXISTS (
          SELECT 1 FROM pg_index i WHERE i.indrelid = c.conrelid AND i.indpred IS NULL
          AND (i.indkey::int2[])[0:cardinality(c.conkey) - 1] @> c.conkey)
        """
    ).fetchall()
    assert missing == []


def test_reading_without_a_business_shows_nothing(business, owner_db):
    with session_scope() as db:
        for table in business_tables(owner_db):
            count = db.connection().exec_driver_sql(f"SELECT count(*) FROM {table}").scalar()
            assert count == 0, f"{table} is readable without choosing a business"


def test_another_business_sees_none_of_these_rows(business, new_business, owner_db):
    other = new_business()
    with session_scope(uuid.UUID(other.id)) as db:
        for table in business_tables(owner_db):
            column = "id" if table == "organizations" else "organization_id"
            seen = db.connection().exec_driver_sql(
                f"SELECT count(*) FROM {table} WHERE {column} <> '{other.id}'"
            )
            assert seen.scalar() == 0, f"{table} leaks another business's rows"


def test_writing_into_another_business_is_refused(business, new_business):
    other = new_business()
    with (
        pytest.raises(Exception, match="row-level security"),
        session_scope(uuid.UUID(other.id)) as db,
    ):
        db.connection().exec_driver_sql(
            "INSERT INTO branches (id, organization_id, name, code, is_active)"
            f" VALUES (gen_random_uuid(), '{business.id}', 'Spy', 'SPY', true)"
        )


def test_the_audit_log_cannot_be_changed_even_by_the_database_owner(business, owner_db):
    business.patch("/settings", {"name": "Renamed"})
    for statement in ("UPDATE audit_log SET action = 'x'", "DELETE FROM audit_log"):
        with pytest.raises(psycopg.DatabaseError, match="cannot be changed"):
            owner_db.execute(statement)


def _dependencies(dependant):
    for child in dependant.dependencies:
        yield child.call
        yield from _dependencies(child)


def _routes(application):
    from fastapi.routing import APIRoute

    from app.bootstrap import ROUTERS

    own = [(route.path, route) for route in application.routes if isinstance(route, APIRoute)]
    modules = [
        ("/api/v1" + route.path, route)
        for router in ROUTERS
        for route in router.routes
        if isinstance(route, APIRoute)
    ]
    documented = set(application.openapi()["paths"])
    assert documented <= {path for path, _ in own + modules}
    return own + modules


def test_every_endpoint_checks_who_is_asking(application):
    seen = 0
    for path, route in _routes(application):
        for method in route.methods:
            if (method, path) in PUBLIC_ENDPOINTS:
                continue
            seen += 1
            calls = list(_dependencies(route.dependant))
            assert require_sign_in in calls, f"{method} {path} does not need sign-in"
            if "{organization_id}" in path:
                assert organization_context in calls, f"{method} {path} skips the business check"
                changes = method not in {"GET", "HEAD"}
                has_permission = any(isinstance(call, RequirePermission) for call in calls)
                assert has_permission or not changes or path.endswith("/me/pin"), (
                    f"{method} {path} changes data without a permission"
                )
    assert seen > 20


def test_outsiders_get_not_found_on_every_business_endpoint(application, business, new_business):
    outsider = new_business()
    checked = 0
    for path, route in _routes(application):
        if "{organization_id}" not in path:
            continue
        address = path.removeprefix("/api/v1").replace("{organization_id}", business.id)
        while "{" in address:
            start, end = address.index("{"), address.index("}")
            address = address[:start] + str(uuid.uuid4()) + address[end + 1 :]
        for method in route.methods:
            response = outsider.api.request(method, address, json={}, key=uuid.uuid4().hex)
            assert response.status_code in {404, 422}, f"{method} {path}: {response.status_code}"
            if response.status_code == 422:
                # The input was refused before the business was looked at, so nothing leaked.
                assert response.json()["code"] == "invalid_input"
            checked += 1
    assert checked > 15
