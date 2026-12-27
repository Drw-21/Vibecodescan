#!/bin/sh
# Starts the API on a new, empty database for browser tests. Never use a real server here:
# the database named businessos_e2e is deleted and rebuilt.
set -eu
cd "$(dirname "$0")/../backend"
server="${E2E_DATABASE_SERVER:-localhost:55432}"
export BUSINESSOS_ENVIRONMENT=test BUSINESSOS_LOG_LEVEL=WARNING
export BUSINESSOS_DATABASE_URL="postgresql+psycopg://businessos_app:app@$server/businessos_e2e"
export BUSINESSOS_MIGRATION_DATABASE_URL="postgresql+psycopg://postgres:postgres@$server/businessos_e2e"
export BUSINESSOS_REDIS_URL="${E2E_REDIS_URL:-redis://localhost:56379/2}"
export BUSINESSOS_SESSION_COOKIE_SECURE=false
export BUSINESSOS_RATE_LIMIT_PER_MINUTE=0 BUSINESSOS_RATE_LIMIT_AUTH_PER_MINUTE=0
# No worker runs here, so nothing is ever sent to the outside AI service.
export BUSINESSOS_ANTHROPIC_API_KEY=not-a-real-key BUSINESSOS_ANALYST_MODEL=none
uv run -q python - "$server" <<'PYTHON'
import sys
import psycopg
with psycopg.connect(f"postgresql://postgres:postgres@{sys.argv[1]}/postgres", autocommit=True) as db:
    if not db.execute("SELECT 1 FROM pg_roles WHERE rolname = 'businessos_app'").fetchone():
        db.execute("CREATE ROLE businessos_app LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD 'app'")
    db.execute("DROP DATABASE IF EXISTS businessos_e2e WITH (FORCE)")
    db.execute("CREATE DATABASE businessos_e2e")
PYTHON
uv run -q alembic upgrade head
exec uv run -q uvicorn app.main:app --port "${E2E_API_PORT:-8100}" --workers 2 --no-access-log
