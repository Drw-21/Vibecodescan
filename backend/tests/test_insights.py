import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import psycopg
import pytest

from app.modules.insights import jobs
from app.modules.insights.anomalies import Finder
from app.modules.inventory import ledger
from tests.client import Business
from tests.history import History, copy_row
from tests.test_reports import category

Db = psycopg.Connection[Any]


@pytest.fixture
def shop(business: Business) -> Business:
    return business


def refresh(shop: Business) -> dict[str, Any]:
    jobs.refresh(uuid.UUID(shop.id))
    result: dict[str, Any] = shop.get("/insights/forecasts")
    return result


def busy_days(history: History, days: int, level: float = 100_000) -> None:
    random = np.random.default_rng(5)
    for back in range(1, days + 1):
        weekend = 1.6 if history.day(back).weekday() == 5 else 1.0
        units = max(round(20 * weekend + random.normal(0, 2)), 1)
        history.sell(back, level * weekend + random.normal(0, 5_000), quantity=units)


def test_a_new_business_gets_reasons_instead_of_predictions(shop: Business) -> None:
    soap = shop.product("Soap", stock="50")
    shop.sell([(soap, "2")])
    result = refresh(shop)
    assert {row["subject"] for row in result["forecasts"]} == {"sales", "cash"}
    for row in result["forecasts"]:
        assert row["reason"].startswith("Needs")
        assert row["total"] is None
        assert row["days"] == []
    trends = shop.get("/insights/trends")
    assert "full weeks" in trends["reason"]
    assert trends["products"] == []
    advice = shop.get("/insights/stock", params={"branch_id": shop.branch["id"]})["items"][0]
    assert (advice["basis"], advice["risk"], advice["suggested_order"]) == ("none", "unknown", "0")


def test_forecasts_are_stored_with_their_evaluation(shop: Business, owner_db: Db) -> None:
    history = History(owner_db, shop, shop.product("Soap", stock="500"))
    busy_days(history, 130)
    result = refresh(shop)
    sales = {row["horizon"]: row for row in result["forecasts"] if row["subject"] == "sales"}
    week, month, quarter = sales[7], sales[28], sales[84]
    assert quarter["reason"].startswith("Needs 231 days")
    assert month["data_until"] == history.day(1).isoformat()
    assert len(month["days"]) == 28
    assert month["days"][0]["day"] == history.today.isoformat()
    # 24 ordinary days and 4 Saturdays.
    assert Decimal(month["total"]) == pytest.approx(3_040_000, rel=0.05)
    assert Decimal(month["low"]) < Decimal(month["total"]) < Decimal(month["high"])
    assert month["model_version"]
    assert month["checks"] >= 5
    assert Decimal(week["error"]) < Decimal("0.2")
    assert result["refreshed_at"]

    # Demand feeds the reorder advice.
    advice = shop.get("/insights/stock", params={"branch_id": shop.branch["id"]})["items"][0]
    assert advice["basis"] == "forecast"
    assert Decimal(advice["daily_demand"]) == pytest.approx(Decimal("21.7"), rel=Decimal("0.1"))
    assert advice["movement"] == "moving"


def test_old_forecasts_are_compared_with_what_happened(shop: Business, owner_db: Db) -> None:
    history = History(owner_db, shop, shop.product("Soap", stock="500"))
    busy_days(history, 100)
    refresh(shop)
    # Pretend the forecasts were made earlier, when only older days were known.
    for step in range(1, 7):
        owner_db.execute(
            "INSERT INTO forecast_runs SELECT (jsonb_populate_record(r, jsonb_build_object("
            "'id', gen_random_uuid(), 'data_until', data_until - %s::int, 'low', '1',"
            " 'high', '2'))).* FROM forecast_runs r WHERE organization_id = %s"
            " AND subject = 'sales' AND horizon = 7 AND high > 2",
            (7 * step, shop.id),
        )
    record = refresh(shop)["record"]
    assert len(record) == 1
    assert record[0]["compared"] == 6
    # Every range was made impossible, so the record must say the forecasts are not working.
    assert record[0]["inside_range"] == "0"
    assert record[0]["is_drifting"] is True
    assert Decimal(record[0]["average_error"]) < 1


def test_real_trends_are_told_apart_from_noise(shop: Business, owner_db: Db) -> None:
    random = np.random.default_rng(2)
    rising = History(owner_db, shop, shop.product("Rising", stock="9"))
    steady = History(owner_db, shop, shop.product("Steady", stock="9"))
    for back in range(1, 100):
        rising.sell(back, 1000, quantity=max(round(40 - back * 0.3 + random.normal(0, 2)), 1))
        steady.sell(back, 1000, quantity=max(round(20 + random.normal(0, 4)), 1))
    result = shop.get("/insights/trends")
    assert result["reason"] is None
    assert result["weeks"] == 12
    assert result["products_checked"] == 2
    assert [(row["label"], row["direction"]) for row in result["products"]] == [
        ("Rising", "rising")
    ]
    assert result["yearly_pattern"] is None
    slot = result["slots"][0]
    assert slot["hour"] == 12 or len(result["slots"]) > 1


def test_reorder_advice_counts_orders_and_delivery_time(shop: Business, owner_db: Db) -> None:
    soap = shop.product("Soap", stock="60")
    history = History(owner_db, shop, soap)
    for back in range(1, 57):
        history.sell(back, 1000, quantity=10)
    supplier = shop.post("/suppliers", {"name": "Wholesaler", "lead_days": 3})
    order = {
        "supplier_id": supplier["id"],
        "branch_id": shop.branch["id"],
        "lines": [{"pack_id": soap.pack_id, "quantity": "1", "unit_cost": "600"}],
    }
    shop.post("/goods-receipts", order)

    def advice() -> dict[str, Any]:
        params = {"branch_id": shop.branch["id"], "cover_days": 14}
        row: dict[str, Any] = shop.get("/insights/stock", params=params)["items"][0]
        return row

    # 60 on the shelf at 10 a day, and a delivery takes 3 days.
    enough = advice()
    assert (enough["basis"], enough["daily_demand"], enough["days_left"]) == ("average", "10", "6")
    assert (enough["lead_basis"], enough["lead_days"]) == ("promised", "3")
    assert (enough["supplier_name"], enough["suggested_order"]) == ("Wholesaler", "0")
    shop.sell([(soap, "35")])
    # 25 left: order enough for 3 days of waiting and 14 of selling, less what is there.
    low = advice()
    assert (low["risk"], low["suggested_order"]) == ("high", "145")
    order["lines"][0]["quantity"] = "100"
    placed = shop.post("/purchase-orders", order)
    if placed["status"] == "draft":
        shop.post(f"/purchase-orders/{placed['id']}/place", expect=200)
    waiting = advice()
    assert (waiting["on_order"], waiting["suggested_order"]) == ("100", "0")


def test_dead_and_expiring_stock(shop: Business, owner_db: Db) -> None:
    milk = shop.product("Milk", track_batches=True)
    day = datetime.now(UTC).date()
    shop.add_stock(milk.variant_id, "31", "500", batch="A", expiry=str(day + timedelta(days=9)))
    shop.add_stock(milk.variant_id, "500", "500", batch="B", expiry=str(day + timedelta(days=29)))
    history = History(owner_db, shop, milk)
    for back in range(1, 57):
        history.sell(back, 1000, quantity=10)
    row = shop.get("/insights/stock", params={"branch_id": shop.branch["id"]})["items"][0]
    # The first batch sells out in time. In 30 days 300 can be sold, 30 of them from the first.
    assert Decimal(row["expiry_quantity"]) == pytest.approx(Decimal(230), abs=11)
    assert Decimal(row["expiry_value"]) == Decimal(row["expiry_quantity"]) * 500
    lamp = shop.product("Lamp", stock="4", cost="5000")
    movement = owner_db.execute(
        "SELECT id FROM stock_movements WHERE variant_id = %s", (lamp.variant_id,)
    ).fetchone()
    assert movement
    copy_row(owner_db, "stock_movements", str(movement[0]), occurred_at="2020-01-01Z")
    result = shop.get("/insights/stock", params={"branch_id": shop.branch["id"]})
    dead = next(item for item in result["items"] if item["label"] == "Lamp")
    assert (dead["movement"], dead["excess_quantity"]) == ("dead", "4")
    assert result["dead_value"] == "20000"


def test_unusual_prices_expenses_and_losses(shop: Business) -> None:
    soap = shop.product("Soap", stock="500", cost="600")
    supplier = shop.post("/suppliers", {"name": "Wholesaler"})
    rent = category(shop)
    for number in range(8):
        last = number == 7
        line = {"pack_id": soap.pack_id, "quantity": "1", "unit_cost": "900" if last else "600"}
        shop.post(
            "/goods-receipts",
            {"supplier_id": supplier["id"], "branch_id": shop.branch["id"], "lines": [line]},
        )
        shop.post(
            "/expenses",
            {
                "branch_id": shop.branch["id"],
                "account_id": rent,
                "description": "Transport",
                "spent_on": datetime.now(ZoneInfo("Africa/Kampala")).date().isoformat(),
                "net": "80000" if last else f"{10_000 + number * 100}",
                "method": "bank",
            },
        )
        damaged = {"variant_id": soap.variant_id, "quantity": "90" if last else "1"}
        shop.post(
            "/stock/adjustments",
            {
                "branch_id": shop.branch["id"],
                "kind": "damaged",
                "reason": "Broken",
                "lines": [damaged],
            },
        )
    with jobs.system_context(uuid.UUID(shop.id)) as ctx:
        # Seen from tomorrow, as only finished days are checked.
        assert Finder(ctx, ledger.today(ctx) + timedelta(days=1)).run() == 3
    found = {row["kind"]: row for row in shop.get("/insights/anomalies")["items"]}
    assert set(found) == {"supplier_price", "expense", "stock_loss"}
    price = found["supplier_price"]
    assert (price["value"], price["usual"], len(price["records"])) == ("900", "600", 8)
    assert found["expense"]["value"] == "80000"


def test_what_changed_adds_up(shop: Business, owner_db: Db) -> None:
    soap = History(owner_db, shop, shop.product("Soap", stock="9"))
    sugar = History(owner_db, shop, shop.product("Sugar", stock="9"))
    for back in (8, 9, 10):
        soap.sell(back, 10_000)
    sugar.sell(9, 6_000)
    soap.sell(2, 10_000)
    sugar.sell(3, 9_000)
    result = shop.get(
        "/insights/changes",
        params={"since": soap.day(7).isoformat(), "until": soap.day(1).isoformat()},
    )
    assert (result["previous_sales"], result["sales"], result["change"]) == (
        "36000",
        "19000",
        "-17000",
    )
    assert [(row["name"], row["change"]) for row in result["products_down"]] == [("Soap", "-20000")]
    assert [(row["name"], row["change"]) for row in result["products_up"]] == [("Sugar", "3000")]
    for part in ("branches", "categories"):
        assert sum(Decimal(row["change"]) for row in result[part]) == -17000
    # Two fewer sales at the old average of 9,000; the rest is larger sales.
    assert (result["from_sale_count"], result["from_sale_size"]) == ("-18000", "1000")


def test_customer_groups_hide_small_groups(shop: Business, owner_db: Db) -> None:
    history = History(owner_db, shop, shop.product("Soap", stock="9"))
    people = [shop.post("/customers", {"name": f"Person {n}"})["id"] for n in range(6)]
    for person in people[:4]:
        for back in (100, 80, 60, 40, 20, 5):
            history.sell(back, 10_000, customer_id=person)
    result = shop.get("/insights/customers")
    assert result["known_customers"] == 4
    assert result["segments"] == []
    assert result["repeat_share"] is None
    for person in people[4:]:
        for back in (100, 80, 60, 40, 20, 5):
            history.sell(back, 10_000, customer_id=person)
    regular = shop.get("/insights/customers")["segments"][0]
    assert (regular["name"], regular["customers"], regular["sales"]) == ("regular", 6, "360000")
    # 24,000 gross profit in 100 days.
    assert regular["yearly_profit"] == "87600"


def test_restricted_medicines_never_appear_in_buying_patterns(
    new_business: Callable[..., Business],
) -> None:
    pharmacy = new_business(pharmacy_enabled=True)
    salts, brandex = pharmacy.product("Salts", stock="50"), pharmacy.product("Brandex", stock="50")
    water = pharmacy.product("Water", stock="50")
    for _ in range(5):
        pharmacy.sell([(salts, "1"), (brandex, "1")])
        pharmacy.sell([(water, "1")])
    pairs = pharmacy.get("/insights/customers")["pairs"]
    assert {pairs[0]["first"], pairs[0]["second"]} == {"Salts", "Brandex"}
    controlled = next(
        row for row in pharmacy.get("/pharmacy/classes") if row["name"] == "Controlled medicine"
    )
    pharmacy.api.request(
        "PUT",
        f"{pharmacy.path}/pharmacy/medicines/{brandex.id}",
        json={"class_id": controlled["id"], "generic_name": "Testamol"},
        expect=200,
    )
    assert pharmacy.get("/insights/customers")["pairs"] == []


def test_unusual_sales_are_reported_once_and_reviewed(shop: Business, owner_db: Db) -> None:
    history = History(owner_db, shop, shop.product("Soap", stock="9"))
    busy_days(history, 80)
    spike = history.sell(1, 900_000)
    refresh(shop)
    refresh(shop)
    found = [row for row in shop.get("/insights/anomalies")["items"] if row["kind"] == "sales"]
    assert len(found) == 1
    assert found[0]["title"] == "Unusually high sales at Main branch"
    assert found[0]["happened_on"] == history.day(1).isoformat()
    assert found[0]["records"][0]["id"] == spike
    url = f"/insights/anomalies/{found[0]['id']}/review"
    review = {"status": "explained", "note": "Bulk order from a school"}
    assert shop.post(url, review, expect=200)["status"] == "explained"
    assert shop.post(url, review, expect=409)["code"] == "already_reviewed"
    assert shop.get("/insights/anomalies", params={"status": "reviewed"})["items"]


def test_insights_stay_inside_the_organization_and_branch(
    shop: Business, new_business: Callable[..., Business], owner_db: Db
) -> None:
    history = History(owner_db, shop, shop.product("Soap", stock="9"))
    busy_days(history, 80)
    history.sell(1, 900_000)
    refresh(shop)
    other = new_business()
    assert refresh(other)["forecasts"][0]["total"] is None
    assert other.get("/insights/anomalies")["items"] == []
    anomaly = shop.get("/insights/anomalies")["items"][0]
    review = {"status": "problem", "note": "Not mine"}
    other.post(f"/insights/anomalies/{anomaly['id']}/review", review, expect=404)

    second = shop.post("/branches", {"name": "Second", "code": "SEC"})
    manager = shop.staff("Manager", branch_ids=[second["id"]])
    # Whole-business forecasts would reveal the other branch.
    assert manager.get("/insights/forecasts")["forecasts"] == []
    assert manager.get("/insights/anomalies")["items"] == []
    manager.get("/insights/stock", params={"branch_id": shop.branch["id"]}, expect=403)
    shop.staff("Cashier").get("/insights/forecasts", expect=403)


def test_refresh_is_queued_once(shop: Business, owner_db: Db) -> None:
    for _ in range(2):
        shop.api.request("POST", f"{shop.path}/insights/refresh", expect=202)
    count = owner_db.execute(
        "SELECT count(*) FROM outbox_events WHERE organization_id = %s AND topic = %s",
        (shop.id, jobs.REFRESH),
    ).fetchone()
    assert count == (1,)
    assert shop.get("/insights/forecasts")["is_refreshing"] is True
