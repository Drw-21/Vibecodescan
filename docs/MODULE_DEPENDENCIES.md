# Module dependencies

Arrows mean "may use". `import-linter` checks the rules in `backend/pyproject.toml` on every push.

```mermaid
flowchart TD
  API[routers] --> Services
  Services[module services] --> Core[app/core]
  Services --> Audit[audit]
  Services --> Platform[platform: idempotency, numbering, outbox]
  members --> organizations
  members --> authentication
  accounting --> organizations
  taxes --> organizations
  catalog --> taxes
  inventory --> catalog
  inventory --> accounting
  payments --> accounting
  customers --> payments
  sales --> customers
  sales --> inventory
  sales --> members
  pharmacy --> sales
  pharmacy --> purchasing
  expenses --> payments
  employees --> members
  reporting --> sales
  reporting --> inventory
  reporting --> accounting
  purchasing --> inventory
  insights --> reporting
  insights --> pharmacy
  insights --> purchasing
  analyst --> insights
  analyst --> reporting
  purchasing --> payments
  sync --> sales
  sync --> pharmacy
```

A lower module that must trigger something in a higher one uses a hook in `app/core/hooks.py`.
Hooks are connected in one place, `app/bootstrap.py`.
