"""Fills an EMPTY test installation with businesses, products and months of sales.

cd backend && uv run python ../load-tests/prepare.py https://localhost DATABASE_URL OUT.json \
    --businesses 50 --users 1000 --sales 4000

Everything is invented. Never run this against a real installation.
"""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx
import psycopg

sys.path.insert(0, str(Path(__file__).parents[1] / "backend"))
from tests.client import PASSWORD, Api, Business

PRODUCTS = 200
TILLS = 8
TEMPLATES = 10

# Everything one sale writes. Each copy gets IDs that sort by its time, like real ones.
TABLES = {
    "sales": "t.id = ANY(%(sales)s)",
    "sale_lines": "t.sale_id = ANY(%(sales)s)",
    "sale_line_batches": (
        "t.sale_line_id IN (SELECT id FROM sale_lines WHERE sale_id = ANY(%(sales)s))"
    ),
    "payments": "t.source_id = ANY(%(sales)s)",
    "stock_movements": "t.source_id = ANY(%(sales)s)",
    "journal_entries": "t.source_id = ANY(%(sales)s)",
    "journal_lines": (
        "t.entry_id IN (SELECT id FROM journal_entries WHERE source_id = ANY(%(sales)s))"
    ),
}
LINKS = {
    "sales": [],
    "sale_lines": ["sale_id"],
    "sale_line_batches": ["sale_line_id"],
    "payments": ["source_id"],
    "stock_movements": ["source_id"],
    "journal_entries": ["source_id"],
    "journal_lines": ["entry_id"],
}


def client(url: str) -> Any:
    return httpx.Client(base_url=url, verify=False, timeout=60)


def build(url: str, number: int) -> dict[str, Any]:
    api = Api(client(url))
    api.register(f"load-{number}@example.com", f"Owner {number}")
    shop = Business.create(api, lambda: Api(client(url)), name=f"Load shop {number}")
    names = ["Soap", "Sugar", "Rice", "Milk", "Tea", "Salt", "Oil", "Bread", "Pens", "Candles"]
    rows = [
        {
            "name": f"{names[index % 10]} brand {index}",
            "price": str(1000 + index * 50),
            "unit_cost": str(600 + index * 30),
            "opening_quantity": "1000000",
            "barcode": f"60{number:04d}{index:05d}",
        }
        for index in range(PRODUCTS)
    ]
    shop.post("/products/import", {"branch_id": shop.branch["id"], "rows": rows})
    items: list[dict[str, Any]] = []
    cursor = None
    while cursor or not items:
        page = shop.get(
            "/till/items",
            params={"branch_id": shop.branch["id"], "limit": 100, "cursor": cursor or ""}
            if cursor
            else {"branch_id": shop.branch["id"], "limit": 100},
        )
        items += page["items"]
        cursor = page["next_cursor"]
    tills = [shop.open_till()["id"] for _ in range(TILLS)]
    supplier = shop.post("/suppliers", {"name": "Wholesaler", "payment_days": 30})
    sales = []
    for index in range(TEMPLATES):
        lines = [
            (
                items[(index * 17 + step) % PRODUCTS]["id"],
                "1",
                items[(index * 17 + step) % PRODUCTS]["price"],
            )
            for step in range(1 + index % 3)
        ]
        sales.append(shop.sell(lines, shift={"id": tills[0]})["id"])
    return {
        "id": shop.id,
        "email": api.email,
        "branch": shop.branch["id"],
        "supplier": supplier["id"],
        "tills": tills,
        "items": [[item["id"], item["price"]] for item in items],
        "templates": sales,
    }


def add_history(database: str, shop: dict[str, Any], copies: int) -> None:
    """Copies the template sales over the last 180 days, with their stock and accounting."""
    values = {"sales": shop["templates"], "copies": copies, "org": shop["id"]}
    with psycopg.connect(database) as db:
        db.execute(
            """
            CREATE FUNCTION pg_temp.moment(n int, copies int) RETURNS timestamptz STABLE AS $$
              SELECT date_trunc('day', now()) - interval '1 day'
                - (n * interval '179 days' / copies)
            $$ LANGUAGE sql;
            CREATE FUNCTION pg_temp.copy_id(id uuid, n int, copies int) RETURNS uuid STABLE AS $$
              SELECT (lpad(to_hex((extract(epoch FROM pg_temp.moment(n, copies)) * 1000)::bigint),
                12, '0') || '7' || substr(md5(id::text || n), 1, 3) || '8'
                || substr(md5(id::text || n), 4, 15))::uuid
            $$ LANGUAGE sql;
            """
        )
        for table, where in TABLES.items():
            found = db.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = %s", (table,)
            )
            columns = [row[0] for row in found]
            picked = []
            for name in columns:
                if name == "id" or name in LINKS[table]:
                    picked.append(f"pg_temp.copy_id(t.{name}, n, %(copies)s)")
                elif name in ("occurred_at", "created_at"):
                    picked.append("pg_temp.moment(n, %(copies)s)")
                elif name == "entry_date":
                    picked.append("(pg_temp.moment(n, %(copies)s))::date")
                elif name in ("number", "reference") and table != "payments":
                    picked.append(f"t.{name} || '-' || n")
                else:
                    picked.append(f"t.{name}")
            db.execute(
                f"INSERT INTO {table} ({', '.join(columns)}) SELECT {', '.join(picked)}"
                f" FROM {table} t, generate_series(1, %(copies)s) n WHERE {where}",
                values,
            )
        for table, extra in (("stock_balances", ""), ("stock_costs", ", value = value + m.v")):
            db.execute(
                f"UPDATE {table} b SET quantity = b.quantity + m.q{extra} FROM"
                " (SELECT variant_id, sum(quantity) * %(copies)s q, sum(value) * %(copies)s v"
                "  FROM stock_movements WHERE source_id = ANY(%(sales)s) GROUP BY 1) m"
                " WHERE b.organization_id = %(org)s AND b.variant_id = m.variant_id",
                values,
            )


def sign_in(url: str, email: str) -> dict[str, str]:
    with client(url) as session:
        me = session.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
        me.raise_for_status()
        return {"session": session.cookies["businessos_session"], "csrf": me.json()["csrf_token"]}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("database")
    parser.add_argument("output", type=Path)
    parser.add_argument("--businesses", type=int, default=50)
    parser.add_argument("--users", type=int, default=1000)
    parser.add_argument("--sales", type=int, default=4000, help="past sales for each business")
    options = parser.parse_args()
    with ThreadPoolExecutor(6) as pool:
        shops = list(pool.map(lambda n: build(options.url, n), range(options.businesses)))
        copies = options.sales // TEMPLATES
        list(pool.map(lambda shop: add_history(options.database, shop, copies), shops))
        emails = [shops[n % len(shops)]["email"] for n in range(options.users)]
        users = list(pool.map(lambda email: sign_in(options.url, email), emails))
    with psycopg.connect(options.database, autocommit=True) as db:
        db.execute("VACUUM ANALYZE")
    options.output.write_text(json.dumps({"shops": shops, "users": users}))


if __name__ == "__main__":
    main()
