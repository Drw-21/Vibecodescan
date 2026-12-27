import random
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from app.core.context import Context
from app.core.db import session_scope
from app.core.errors import Conflict
from app.modules.accounting import service as accounting
from app.modules.inventory import ledger
from app.modules.inventory.ledger import Adding, Taking, now_source
from tests.books import assert_books_agree

TODAY = datetime.now(ZoneInfo("Africa/Kampala")).date()


def day(offset: int) -> str:
    return (TODAY + timedelta(days=offset)).isoformat()


def adjust(business, kind, item, quantity, expect=201, **line):
    return business.post(
        "/stock/adjustments",
        {
            "branch_id": business.branch["id"],
            "kind": kind,
            "reason": "Test",
            "lines": [{"variant_id": item.variant_id, "quantity": quantity, **line}],
        },
        expect=expect,
    )


def engine_context(db, business) -> Context:
    return Context(
        db=db,
        organization_id=uuid.UUID(business.id),
        user_id=None,
        membership_id=None,
        currency="UGX",
        timezone=ZoneInfo("Africa/Kampala"),
    )


def sell(business, item, quantity, *, offline=False):
    """Use the engine the way the till will, including the accounting."""
    with session_scope(uuid.UUID(business.id)) as db:
        ctx = engine_context(db, business)
        source = now_source("sale", "test_sale", uuid.uuid4())
        taken = ledger.take(
            ctx,
            uuid.UUID(business.branch["id"]),
            [Taking(uuid.UUID(item.variant_id), Decimal(quantity))],
            source,
            allow_shortage=offline,
        )
        cost = sum(piece.value for piece in taken)
        accounting.post(
            ctx,
            source_type="test_sale",
            source_id=source.source_id,
            description="Test",
            lines=[
                accounting.debit("cost_of_sales", cost),
                accounting.credit("inventory", cost),
            ],
        )
        return taken


def test_opening_stock_updates_quantity_value_and_books(business, owner_db):
    item = business.product(stock="10", cost="600")
    row = business.stock_of(item.variant_id)
    assert (row["on_hand"], row["value"], row["average_cost"]) == (
        "10.000",
        "6000.0000",
        "600.000000",
    )
    assert business.balances() == {
        "inventory": Decimal(6000),
        "opening_balance_equity": Decimal(-6000),
    }
    assert_books_agree(owner_db, business.id)


def test_weighted_average_cost(business, owner_db):
    item = business.product(stock="10", cost="600")
    business.add_stock(item.variant_id, "30", "1000")
    assert business.stock_of(item.variant_id)["average_cost"] == "900.000000"
    [piece] = sell(business, item, "4")
    assert piece.value == 3600
    assert business.stock_of(item.variant_id)["average_cost"] == "900.000000"
    assert_books_agree(owner_db, business.id)


def test_awkward_costs_leave_no_value_behind(business, owner_db):
    item = business.product(stock="3", cost="333.3333")
    business.add_stock(item.variant_id, "4", "100.0001")
    for _ in range(7):
        sell(business, item, "1")
    row = business.stock_of(item.variant_id)
    assert (row["on_hand"], row["value"]) == ("0.000", "0.0000")
    assert_books_agree(owner_db, business.id)


def test_earliest_expiry_is_used_first_and_expired_is_never_sold(business, owner_db):
    item = business.product(track_batches=True)
    business.add_stock(item.variant_id, "5", "100", batch="LATE", expiry=day(300))
    business.add_stock(item.variant_id, "5", "100", batch="SOON", expiry=day(30))
    business.add_stock(item.variant_id, "5", "100", batch="LAST-DAY", expiry=day(0))
    business.add_stock(item.variant_id, "5", "100", batch="OLD", expiry=day(-1))
    row = business.stock_of(item.variant_id)
    assert (row["on_hand"], row["sellable"]) == ("20.000", "15.000")
    sell(business, item, "8")
    assert business.batches_of(item.variant_id) == {
        "OLD": "5.000",
        "SOON": "2.000",
        "LATE": "5.000",
    }
    with pytest.raises(Conflict, match="Only 7"):
        sell(business, item, "8")
    soon = business.get(
        "/stock/batches",
        params={"branch_id": business.branch["id"], "expiring_within_days": 60},
    )
    assert [(row["number"], row["is_expired"]) for row in soon] == [("OLD", True), ("SOON", False)]
    old = next(row for row in soon if row["number"] == "OLD")
    adjust(business, "expired", item, "5", batch_id=old["id"])
    assert "OLD" not in business.batches_of(item.variant_id)
    assert_books_agree(owner_db, business.id)


def test_batch_rules(business):
    item = business.product(track_batches=True)
    problem = adjust(business, "opening", item, "5", expect=422, unit_cost="1")
    assert problem["code"] == "batch_required"
    business.add_stock(item.variant_id, "5", "1", batch="b1", expiry=day(50))
    problem = adjust(
        business, "opening", item, "5", 409, unit_cost="1", batch_number="B1", expiry_date=day(60)
    )
    assert problem["code"] == "batch_expiry_differs"
    problem = business.patch(f"/products/{item.id}", {"track_batches": False}, expect=422)
    assert problem["code"] == "has_stock"


def test_stock_cannot_go_below_zero(business, owner_db):
    item = business.product(stock="3")
    problem = adjust(business, "damaged", item, "4", expect=409)
    assert problem["code"] == "insufficient_stock"
    assert problem["details"]["items"][0]["available"] == "3"
    assert business.stock_of(item.variant_id)["on_hand"] == "3.000"
    assert_books_agree(owner_db, business.id)


def test_offline_oversell_is_corrected_when_goods_arrive(business, owner_db):
    item = business.product(stock="2", cost="100")
    taken = sell(business, item, "5", offline=True)
    assert [piece.short for piece in taken] == [0, 3]
    row = business.stock_of(item.variant_id)
    assert (row["on_hand"], row["value"]) == ("-3.000", "-300.0000")
    assert_books_agree(owner_db, business.id)
    # The three sold early really cost 120 each, so 60 more goes to cost of sales.
    business.add_stock(item.variant_id, "10", "120")
    row = business.stock_of(item.variant_id)
    assert (row["on_hand"], row["value"]) == ("7.000", "840.0000")
    assert business.balances()["cost_of_sales"] == 500 + 60
    assert_books_agree(owner_db, business.id)


def test_storekeeper_changes_wait_for_a_manager(business, owner_db):
    item = business.product(stock="10")
    storekeeper = business.staff("Storekeeper")
    waiting = adjust(storekeeper, "damaged", item, "2")
    assert waiting["status"] == "pending"
    assert business.stock_of(item.variant_id)["on_hand"] == "10.000"
    path = f"/stock/adjustments/{waiting['id']}/decision"
    storekeeper.post(path, {"approve": True}, expect=403)
    assert business.post(path, {"approve": True}, expect=200)["status"] == "posted"
    business.post(path, {"approve": True}, expect=409)
    assert business.stock_of(item.variant_id)["on_hand"] == "8.000"
    rejected = adjust(storekeeper, "lost", item, "5")
    business.post(f"/stock/adjustments/{rejected['id']}/decision", {"approve": False}, expect=200)
    assert business.stock_of(item.variant_id)["on_hand"] == "8.000"
    assert_books_agree(owner_db, business.id)


def test_costs_are_hidden_from_people_who_may_not_see_them(business):
    item = business.product(stock="10")
    storekeeper = business.staff("Storekeeper")
    row = storekeeper.stock_of(item.variant_id)
    assert (row["value"], row["average_cost"]) == (None, None)
    moves = storekeeper.get("/stock/movements", params={"branch_id": business.branch["id"]})
    assert moves["items"][0]["value"] is None


def test_counting_corrects_the_records(business, owner_db):
    plus, minus = business.product("Plus", stock="10"), business.product("Minus", stock="10")
    count = business.post(
        "/stock/counts",
        {
            "branch_id": business.branch["id"],
            "lines": [
                {"variant_id": plus.variant_id, "counted": "12"},
                {"variant_id": minus.variant_id, "counted": "7"},
            ],
        },
    )
    assert sorted(line["quantity"] for line in count["lines"]) == ["-3.000", "2.000"]
    assert business.stock_of(plus.variant_id)["on_hand"] == "12.000"
    assert business.stock_of(minus.variant_id)["on_hand"] == "7.000"
    assert business.balances()["stock_variance"] == 600
    assert_books_agree(owner_db, business.id)


def test_transfer_between_branches(business, owner_db):
    other = business.post("/branches", {"name": "Ntinda", "code": "NTD"})
    item = business.product(track_batches=True)
    business.add_stock(item.variant_id, "4", "100", batch="A", expiry=day(10))
    business.add_stock(item.variant_id, "10", "130", batch="B", expiry=day(90))
    transfer = business.post(
        "/stock/transfers",
        {
            "from_branch_id": business.branch["id"],
            "to_branch_id": other["id"],
            "lines": [{"variant_id": item.variant_id, "quantity": "6"}],
        },
    )
    assert [(line["batch_number"], line["quantity"]) for line in transfer["lines"]] == [
        ("A", "4.000"),
        ("B", "2.000"),
    ]
    assert business.balances()["goods_in_transit"] > 0
    assert_books_agree(owner_db, business.id)

    path = f"/stock/transfers/{transfer['id']}/receive"
    home_only = business.staff("Storekeeper", branch_ids=[business.branch["id"]])
    home_only.post(path, {}, expect=403)
    short = {"lines": [{"line_id": transfer["lines"][1]["id"], "received": "1"}]}
    assert business.post(path, short, expect=200)["status"] == "received"
    business.post(path, short, expect=409)
    assert business.batches_of(item.variant_id, other["id"]) == {"A": "4.000", "B": "1.000"}
    balances = business.balances()
    assert "goods_in_transit" not in balances
    assert balances["stock_variance"] > 0
    assert_books_agree(owner_db, business.id)


def test_cancelled_transfer_returns_everything(business, owner_db):
    other = business.post("/branches", {"name": "Ntinda", "code": "NTD"})
    item = business.product(stock="7", cost="33.3333")
    transfer = business.post(
        "/stock/transfers",
        {
            "from_branch_id": business.branch["id"],
            "to_branch_id": other["id"],
            "lines": [{"variant_id": item.variant_id, "quantity": "7"}],
        },
    )
    before = Decimal("233.3331")
    business.post(f"/stock/transfers/{transfer['id']}/cancel", expect=200)
    row = business.stock_of(item.variant_id)
    assert (row["on_hand"], Decimal(row["value"])) == ("7.000", before)
    assert_books_agree(owner_db, business.id)


def test_low_stock_list(business):
    low = business.product("Low", stock="3", reorder_level="5")
    business.product("Fine", stock="30", reorder_level="5")
    never = business.product("Never stocked", reorder_level="1")
    params = {"branch_id": business.branch["id"], "low_only": True}
    rows = business.get("/stock", params=params)["items"]
    assert {row["id"] for row in rows} == {low.variant_id, never.variant_id}


def test_import_saves_everything_or_nothing(business, owner_db):
    rows = [
        {
            "name": "Amoxicillin 250mg",
            "category": "Antibiotics",
            "unit": "capsule",
            "price": "300",
            "barcode": "900",
            "opening_quantity": "100",
            "unit_cost": "150",
            "batch_number": "AX1",
            "expiry_date": day(400),
        },
        {"name": "Soap", "price": "2500", "barcode": "901"},
    ]
    body = {"branch_id": business.branch["id"], "rows": rows}
    broken = {**body, "rows": [*rows, {"name": "Copy", "price": "1", "barcode": "900"}]}
    problem = business.post("/products/import", broken, expect=409)
    assert problem["title"].startswith("Row 3")
    assert business.get("/products")["items"] == []
    assert business.post("/products/import", body) == {"products": 2, "with_stock": 1}
    assert business.balances()["inventory"] == 15000
    assert_books_agree(owner_db, business.id)


@pytest.mark.concurrency
def test_simultaneous_sales_never_oversell(business, owner_db):
    item = business.product(stock="20")

    def attempt(_):
        try:
            sell(business, item, "1")
        except Conflict:
            return False
        return True

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(attempt, range(35)))
    assert sum(results) == 20
    assert business.stock_of(item.variant_id)["on_hand"] == "0.000"
    assert_books_agree(owner_db, business.id)


def test_books_agree_after_many_random_events(business, owner_db):
    """Hundreds of random receipts, sales and offline sales, with awkward costs."""
    rng = random.Random(20260101)
    items = [business.product(f"Item {n}") for n in range(4)]
    branch = uuid.UUID(business.branch["id"])
    for _ in range(300):
        item = rng.choice(items)
        quantity = Decimal(rng.randint(1, 9000)) / 1000
        if rng.random() < 0.5:
            with session_scope(uuid.UUID(business.id)) as db:
                ctx = engine_context(db, business)
                source = now_source("receipt", "test_receipt", uuid.uuid4())
                value = Decimal(rng.randint(1, 10_000_000)) / 10_000
                added = ledger.add(
                    ctx, branch, [Adding(uuid.UUID(item.variant_id), quantity, value)], source
                )
                accounting.post(
                    ctx,
                    source_type="test_receipt",
                    source_id=source.source_id,
                    description="Test",
                    lines=[
                        accounting.debit("inventory", added.inventory_change),
                        accounting.debit("cost_of_sales", added.correction),
                        accounting.credit("accounts_payable", added.value),
                    ],
                )
        else:
            sell(business, item, quantity, offline=True)
    assert_books_agree(owner_db, business.id)
    worst = owner_db.execute(
        "SELECT min(CASE WHEN quantity > 0 THEN value ELSE -value END) FROM stock_costs"
        " WHERE organization_id = %s",
        [business.id],
    ).fetchone()
    assert worst[0] >= 0, "positive stock has a negative value"
