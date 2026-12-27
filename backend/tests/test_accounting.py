import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import psycopg
import pytest
from sqlalchemy.exc import DBAPIError

from app.core.db import get_session_factory, set_tenant
from app.modules.taxes.service import split_tax
from tests.books import assert_books_agree

TODAY = datetime.now(UTC).date()


def accounts(business):
    return {item["system_key"]: item["id"] for item in business.get("/accounts")}


def entry(business, amount="50000", day=TODAY, **changes):
    ids = accounts(business)
    return {
        "entry_date": day.isoformat(),
        "description": "Owner puts in cash",
        "lines": [
            {"account_id": ids["cash"], "debit": amount},
            {"account_id": ids["owner_capital"], "credit": changes.pop("credit", amount)},
        ],
        **changes,
    }


def test_manual_entries_must_balance(business, owner_db):
    posted = business.post("/journal", entry(business))
    assert posted["reference"] == "JE-000001"
    assert business.balances() == {"cash": Decimal(50000), "owner_capital": Decimal(-50000)}
    problem = business.post("/journal", entry(business, credit="49999"), expect=422)
    assert problem["code"] == "unbalanced"
    assert_books_agree(owner_db, business.id)


def test_the_database_refuses_unbalanced_entries(business):
    """Even if the program had a mistake."""
    ids = accounts(business)
    organization = uuid.UUID(business.id)

    def insert_half_an_entry(db):
        connection = db.connection()
        entry_id = uuid.uuid4()
        connection.exec_driver_sql(
            "INSERT INTO journal_entries (id, organization_id, entry_date, occurred_at,"
            " source_type, source_id, description) VALUES"
            f" ('{entry_id}', '{organization}', current_date, now(), 'x', '{entry_id}', 'x')"
        )
        connection.exec_driver_sql(
            "INSERT INTO journal_lines (id, organization_id, entry_id, account_id, debit)"
            f" VALUES (gen_random_uuid(), '{organization}', '{entry_id}', '{ids['cash']}', 5)"
        )

    db = get_session_factory()()
    set_tenant(db, organization_id=organization, user_id=None)
    insert_half_an_entry(db)
    with pytest.raises(DBAPIError, match="must be equal"):
        db.commit()
    db.close()


def test_posted_entries_cannot_be_edited(business, owner_db):
    business.post("/journal", entry(business))
    for statement in (
        "UPDATE journal_lines SET debit = 1 WHERE debit > 0",
        "DELETE FROM journal_entries",
    ):
        with pytest.raises(psycopg.DatabaseError, match="cannot be changed"):
            owner_db.execute(statement)


def test_reversal_works_once(business):
    posted = business.post("/journal", entry(business))
    path = f"/journal/{posted['id']}/reverse"
    business.post(path, {"reason": "Typed twice"})
    assert business.balances() == {}
    assert business.post(path, {"reason": "Again"}, expect=409)["code"] == "already_reversed"


def test_stock_account_cannot_be_changed_by_hand(business):
    ids = accounts(business)
    body = entry(business)
    body["lines"][0]["account_id"] = ids["inventory"]
    assert business.post("/journal", body, expect=422)["code"] == "control_account"


def test_repeating_a_request_posts_once(business):
    body = entry(business)
    first = business.post("/journal", body, key="same")
    assert business.post("/journal", body, key="same") == first
    business.post("/journal", entry(business, "1"), key="same", expect=409)
    assert business.balances()["cash"] == 50000


def test_closed_books_stay_closed(business, owner_db):
    yesterday = TODAY - timedelta(days=1)
    lock = f"{business.path}/accounting-lock"

    def close(day, expect=200):
        body = {"closed_through": day.isoformat() if day else None}
        business.api.request("PUT", lock, json=body, expect=expect)

    close(TODAY + timedelta(days=1), expect=422)
    close(yesterday)
    problem = business.post("/journal", entry(business, day=yesterday), expect=422)
    assert problem["code"] == "period_closed"
    with pytest.raises(psycopg.DatabaseError, match="books are closed"):
        owner_db.execute(
            "INSERT INTO journal_entries (id, organization_id, entry_date, occurred_at,"
            " source_type, source_id, description)"
            " VALUES (gen_random_uuid(), %s, %s, now(), 'x', gen_random_uuid(), 'x')",
            [business.id, yesterday],
        )
    close(None)
    business.post("/journal", entry(business, day=yesterday))


def test_managers_do_not_post_entries(business):
    manager = business.staff("Manager")
    manager.post("/journal", {}, expect=403)
    manager.get("/accounts", expect=403)


@pytest.mark.parametrize(
    ("amount", "rate", "inclusive", "currency", "expected"),
    [
        ("11800", "0.18", True, "UGX", ("10000", "1800")),
        ("1000", "0.18", True, "UGX", ("847", "153")),
        ("1000", "0.18", False, "UGX", ("1000", "180")),
        ("9.99", "0.18", True, "USD", ("8.47", "1.52")),
        ("500", "0", True, "UGX", ("500", "0")),
    ],
)
def test_tax_split_always_adds_up(amount, rate, inclusive, currency, expected):
    result = split_tax(Decimal(amount), Decimal(rate), inclusive=inclusive, currency=currency)
    assert (result.net, result.tax) == tuple(Decimal(item) for item in expected)
    if inclusive:
        assert result.gross == Decimal(amount)
