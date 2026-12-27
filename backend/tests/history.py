"""Builds months of past sales by copying one real sale, as the API can only sell today.

Used only to test analytics. Stock and the journal are not changed by the copies.
"""

import json
import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import psycopg

from tests.client import Business, Item


def copy_row(db: psycopg.Connection[Any], table: str, row_id: str, **changes: Any) -> str:
    new_id = str(uuid.uuid4())
    db.execute(
        f"INSERT INTO {table} SELECT (jsonb_populate_record(t, %s::jsonb)).*"
        f" FROM {table} t WHERE id = %s",
        (json.dumps({"id": new_id, **changes}, default=str), row_id),
    )
    return new_id


class History:
    """Past sales of one item, all copied from a single template sale of quantity 1."""

    def __init__(self, db: psycopg.Connection[Any], shop: Business, item: Item) -> None:
        self._prepare(db, shop.sell([(item, "1")])["id"], item.variant_id)

    @classmethod
    def of_sale(cls, db: psycopg.Connection[Any], sale_id: str, variant_id: str) -> "History":
        history = cls.__new__(cls)
        history._prepare(db, sale_id, variant_id)
        return history

    def _prepare(self, db: psycopg.Connection[Any], sale_id: str, variant_id: str) -> None:
        self.db, self.template = db, sale_id
        line = db.execute("SELECT id FROM sale_lines WHERE sale_id = %s", (sale_id,)).fetchone()
        assert line
        self.line = str(line[0])
        self.today = datetime.now(ZoneInfo("Africa/Kampala")).date()
        opening = db.execute(
            "SELECT id FROM stock_movements WHERE variant_id = %s ORDER BY id LIMIT 1",
            (variant_id,),
        ).fetchone()
        assert opening
        # The shelf was already full before the first copied sale.
        copy_row(
            db, "stock_movements", str(opening[0]), quantity="1000000", occurred_at="2020-01-01Z"
        )

    def sell(
        self,
        days_ago: int,
        amount: float,
        *,
        quantity: float = 1,
        customer_id: str | None = None,
        branch_id: str | None = None,
        hour: int = 9,
    ) -> str:
        """``hour`` is in UTC, three hours behind Kampala."""
        moment = datetime.combine(self.day(days_ago), time(hour), UTC)
        money = f"{amount:.0f}"
        cost = f"{amount * 0.6:.0f}"
        changes: dict[str, Any] = {} if branch_id is None else {"branch_id": branch_id}
        sale = copy_row(
            self.db,
            "sales",
            self.template,
            number=f"H-{uuid.uuid4().hex[:12]}",
            occurred_at=moment.isoformat(),
            net=money,
            tax="0",
            total=money,
            cost=cost,
            customer_id=customer_id,
            **changes,
        )
        copy_row(
            self.db,
            "sale_lines",
            self.line,
            sale_id=sale,
            quantity=f"{quantity:.0f}",
            units=f"{quantity:.0f}",
            net=money,
            tax="0",
            total=money,
            cost=cost,
        )
        return sale

    def day(self, days_ago: int) -> date:
        return self.today - timedelta(days=days_ago)
