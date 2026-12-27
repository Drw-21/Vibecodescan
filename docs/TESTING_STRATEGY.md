# Testing strategy

| Kind | Tool | What it proves |
|---|---|---|
| Server | Pytest on real PostgreSQL and Redis | Rules, permissions, separation, behaviour under simultaneous use |
| Whole-system guards | Pytest | New tables and endpoints cannot skip the security rules |
| Screen logic | Vitest | Exact money, input checks, error handling |
| Real use | Playwright in Chromium | Main tasks on computer and phone, and accessibility (axe) |
| Load | k6 | Speed with many users. See `PERFORMANCE_REPORT.md` |
| Failure | `load-tests/drills.py` | No sale is lost or doubled when a part stops |
| Known weaknesses | pip-audit, npm audit | Nothing we use has a published security problem |

Tests never use a pretend database, because locks and row-level security only exist in a real one.
Automated accessibility checks find only some problems; people should also test with a screen reader.
