# Working on BusinessOS

The owner is not a programmer: explain in plain English, and say plainly what was not tested.

## Rules that must not be broken
- Never show invented figures, and never present unfinished work as finished.
- Every business table uses `TenantMixin` and `tenant_table`, is passed to `helpers.isolate` in its
  migration, and links to other business tables with `organization_id` included. `tests/test_database_security.py` checks this.
- Money and quantities are `Decimal` in Python, `NUMERIC` in PostgreSQL, and text in JSON. Never floats.
- The stock ledger, journal and audit log only grow. Mistakes are reversed, not edited.
- Tax rates and rules are settings, never code.
- Manually recorded mobile money is never shown as verified.
- No diagnosis, treatment or dosing advice anywhere, including AI answers.
- Services hold the rules, repositories hold queries, routers hold neither.
- `app/core` never imports `app/modules`. Lower modules reach higher ones through `app/core/hooks.py`.

## Checks (all must pass before a commit)
- `backend`: `uv run ruff check . && uv run ruff format . && uv run mypy && uv run lint-imports && uv run pytest -n 4`
- `frontend`: `npm run typecheck && npm run lint && npm run format && npm test && npm run e2e -- --trace off`
- After an API change: `scripts/export-api-schema.sh`
- New migration: `uv run alembic revision --autogenerate -m "..."`, then add `helpers.isolate(...)` and triggers by hand.

Update `docs/IMPLEMENTATION_STATUS.md` and `docs/CHANGELOG.md` with every phase.
