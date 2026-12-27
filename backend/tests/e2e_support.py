"""What the browser tests cannot do through the screens: add past sales, and play the AI service.

python -m tests.e2e_support history ORGANIZATION_ID
python -m tests.e2e_support answer ORGANIZATION_ID QUESTION_ID
"""

import sys
import uuid
from datetime import UTC, datetime

import numpy as np
import psycopg

from app.core.config import get_settings
from app.modules.analyst import service
from app.modules.insights import jobs
from tests.history import History
from tests.test_analyst import Script


def add_history(organization_id: str) -> None:
    address = get_settings().migration_database_url
    assert address
    owner = address.get_secret_value().replace("+psycopg", "")
    random = np.random.default_rng(3)
    with psycopg.connect(owner, autocommit=True) as db:
        sales = db.execute(
            "SELECT s.id, l.variant_id FROM sales s JOIN sale_lines l ON l.sale_id = s.id"
            " WHERE s.organization_id = %s ORDER BY s.id",
            (organization_id,),
        ).fetchall()
        for number, (sale_id, variant_id) in enumerate(sales):
            history = History.of_sale(db, str(sale_id), str(variant_id))
            for back in range(1, 125):
                saturday = history.day(back).weekday() == 5
                units = (12 - number * 4) * (1.6 if saturday else 1) - number * back * -0.05
                quantity = max(round(units + random.normal(0, 1)), 1)
                history.sell(back, quantity * 2500, quantity=quantity, hour=6 + back % 9)
            if number == 0:
                history.sell(1, 900_000, quantity=20)
    jobs.refresh(uuid.UUID(organization_id))


def answer(organization_id: str, question_id: str) -> None:
    today = datetime.now(UTC).date().isoformat()
    script = Script(
        ("sales_overview", {"since": today, "until": today}),
        "You have sold UGX 5,000 today.\n\nThat is 2 sales.",
    )
    service.answer(uuid.UUID(organization_id), uuid.UUID(question_id), script)


if __name__ == "__main__":
    {"history": add_history, "answer": answer}[sys.argv[1]](*sys.argv[2:])
