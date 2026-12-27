"""After a load test: is every sale there once, and do the books of every business agree?

cd backend && uv run python ../load-tests/check.py DATABASE_URL
"""

import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).parents[1] / "backend"))
from tests.books import assert_books_agree

with psycopg.connect(sys.argv[1]) as db:

    def number(query: str) -> int:
        row = db.execute(query).fetchone()
        return int(row[0]) if row else 0

    for (organization_id,) in db.execute("SELECT id FROM organizations").fetchall():
        assert_books_agree(db, str(organization_id))
    problems = {
        "sales without exactly one accounting entry": number(
            "SELECT count(*) FROM (SELECT s.id FROM sales s LEFT JOIN journal_entries e"
            " ON e.source_type = 'sale' AND e.source_id = s.id GROUP BY s.id"
            " HAVING count(e.id) <> 1) x"
        ),
        "sales whose payments differ from the total": number(
            "SELECT count(*) FROM (SELECT s.id FROM sales s LEFT JOIN payments p"
            " ON p.source_type = 'sale' AND p.source_id = s.id GROUP BY s.id, s.total"
            " HAVING coalesce(sum(p.amount), 0) <> s.total) x"
        ),
        "receipt numbers used twice": number(
            "SELECT count(*) FROM (SELECT 1 FROM sales GROUP BY organization_id, number"
            " HAVING count(*) > 1) x"
        ),
        "events waiting for the worker": number(
            "SELECT count(*) FROM outbox_events WHERE status = 'pending'"
        ),
    }
    total = number("SELECT count(*) FROM sales WHERE number !~ '-[0-9]{6}-[0-9]{1,4}$'")
    print("Books of every business agree. Sales made through the API:", total)
    for name, count in problems.items():
        print(f"{name}: {count}")
