"""Security rules applied to every new table. Do not change these after release: add new ones."""

from alembic import op

APP_ROLE = "businessos_app"


def create_foundations() -> None:
    op.execute(
        """
        CREATE FUNCTION current_organization_id() RETURNS uuid LANGUAGE sql STABLE
        AS $$ SELECT nullif(current_setting('app.organization_id', true), '')::uuid $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION current_user_id() RETURNS uuid LANGUAGE sql STABLE
        AS $$ SELECT nullif(current_setting('app.user_id', true), '')::uuid $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION refuse_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          RAISE EXCEPTION 'Posted records cannot be changed. Record a correction instead.'
            USING ERRCODE = 'BO001';
        END $$
        """
    )


def drop_foundations() -> None:
    op.execute("DROP FUNCTION refuse_change()")
    op.execute("DROP FUNCTION current_user_id()")
    op.execute("DROP FUNCTION current_organization_id()")


def grant(table: str, privileges: str = "SELECT, INSERT, UPDATE, DELETE") -> None:
    op.execute(f"GRANT {privileges} ON {table} TO {APP_ROLE}")


def isolate(*tables: str) -> None:
    """Only rows of the current organization can be seen or written."""
    for table in tables:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant ON {table} TO {APP_ROLE}"
            " USING (organization_id = current_organization_id())"
            " WITH CHECK (organization_id = current_organization_id())"
        )
        grant(table)


def append_only(*tables: str) -> None:
    """Rows can be added and read, but never edited or deleted, even by the table owner."""
    for table in tables:
        op.execute(f"REVOKE UPDATE, DELETE ON {table} FROM {APP_ROLE}")
        op.execute(
            f"CREATE TRIGGER refuse_change BEFORE UPDATE OR DELETE ON {table}"
            " FOR EACH ROW EXECUTE FUNCTION refuse_change()"
        )
