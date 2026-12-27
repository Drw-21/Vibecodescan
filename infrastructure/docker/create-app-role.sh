#!/bin/sh
# Runs once, when the database is first created. Makes the restricted application account.
set -eu
: "${APP_DATABASE_PASSWORD:?Set APP_DATABASE_PASSWORD}"
psql -v ON_ERROR_STOP=1 -v password="$APP_DATABASE_PASSWORD" \
  --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
CREATE ROLE businessos_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD :'password';
GRANT USAGE ON SCHEMA public TO businessos_app;
SQL
