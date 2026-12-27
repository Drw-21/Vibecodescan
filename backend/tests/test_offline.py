from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import psycopg
import pytest

from tests.books import assert_books_agree
from tests.client import Business, Item


class Till:
    """A till that has lost its connection."""

    def __init__(self, business: Business) -> None:
        self.business = business
        self.shift = business.open_till()
        device = next(
            row for row in business.get("/devices") if row["id"] == self.shift["device_id"]
        )
        self.prefix = f"{business.branch['code']}-{device['code']}"
        self.count = 0

    def sale(self, item: Item, quantity: str = "1", **changes: Any) -> dict[str, Any]:
        self.count += 1
        now = datetime.now(UTC)
        price = changes.pop("price", item.variant["packs"][0]["price"])
        rate = changes.pop("rate", "0")
        return {
            "number": f"{self.prefix}-OFF-261227-120000-{self.count:04d}",
            "shift_id": self.shift["id"],
            "sold_by": user_id(self.business),
            "occurred_at": now.isoformat(),
            "sent_at": now.isoformat(),
            "tax_inclusive": True,
            "lines": [
                {
                    "pack_id": item.pack_id,
                    "quantity": quantity,
                    "unit_price": price,
                    "tax_rate": rate,
                }
            ],
            "payments": [{"method": "cash", "amount": str(Decimal(price) * Decimal(quantity))}],
            **changes,
        }

    def send(self, sale: dict[str, Any], expect: int = 201, **kw: Any) -> Any:
        return self.business.post("/sync/sales", sale, expect, **kw)


def left(shop: Business, item: Item) -> str:
    result: str = shop.stock_of(item.variant_id)["on_hand"]
    return result


def user_id(business: Business) -> str:
    me = business.api.get("/auth/me")
    result: str = me["user"]["id"]
    return result


def issues(business: Business, status: str = "open") -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = business.get(
        "/sync/issues", params={"branch_id": business.branch["id"], "status": status}
    )["items"]
    return rows


@pytest.fixture
def till(business: Business) -> Till:
    return Till(business)


def test_an_offline_sale_is_saved_once(till: Till, owner_db: Any) -> None:
    shop = till.business
    soap = shop.product("Soap", "2500", stock="10")
    sale = till.sale(soap, "2")
    first = till.send(sale, key="abc")
    # Sent again, as if the answer never arrived. The clock has moved on.
    again = sale | {"sent_at": (datetime.now(UTC) + timedelta(seconds=30)).isoformat()}
    assert till.send(again, key="abc")["sale_id"] == first["sale_id"]
    assert first["number"] == sale["number"]
    saved = shop.get(f"/sales/{first['sale_id']}")
    assert (saved["total"], saved["is_offline"]) == ("5000", True)
    assert left(shop, soap) == "8"
    assert issues(shop) == []
    assert_books_agree(owner_db, shop.id)


def test_a_sale_the_server_already_had_is_not_made_twice(till: Till) -> None:
    """The connection broke after the server saved the sale, so the till kept it as offline."""
    shop = till.business
    soap = shop.product("Soap", "2500", stock="10")
    online = shop.sell([(soap, "1")], shift=till.shift, key="same-key")
    result = till.send(till.sale(soap), key="same-key")
    assert (result["sale_id"], result["number"]) == (online["id"], online["number"])
    assert left(shop, soap) == "9"
    log = [row["action"] for row in shop.get("/audit-log")["items"]]
    assert "sale.already_saved" in log


def test_a_basket_changed_after_the_answer_was_lost_is_reported(till: Till) -> None:
    shop = till.business
    soap = shop.product("Soap", "2500", stock="10")
    shop.sell([(soap, "1")], shift=till.shift, key="same-key")
    for _ in range(2):
        till.send(till.sale(soap, "3"), key="same-key")
    (issue,) = issues(shop)
    assert (issue["kind"], issue["details"]["paid"]) == ("changed", "7500")
    assert left(shop, soap) == "9"


def test_the_same_sale_sent_twice_at_once(till: Till) -> None:
    shop = till.business
    soap = shop.product("Soap", "2500", stock="10")
    sale = till.sale(soap)
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda _: till.send(sale, key="race"), range(4)))
    assert len({row["sale_id"] for row in results}) == 1
    assert left(shop, soap) == "9"


def test_two_tills_sell_the_same_last_item(till: Till, owner_db: Any) -> None:
    shop = till.business
    other = Till(shop)
    soap = shop.product("Soap", "2500", stock="1", cost="1000")
    till.send(till.sale(soap))
    assert other.send(other.sale(soap))["issues"] == 1
    assert left(shop, soap) == "-1"
    (issue,) = issues(shop)
    assert (issue["kind"], issue["details"]["short"]) == ("stock", "1")
    assert_books_agree(owner_db, shop.id)
    # It turns out one more was on the shelf than recorded.
    shop.post(
        "/stock/adjustments",
        {
            "branch_id": shop.branch["id"],
            "kind": "found",
            "reason": "Sold offline",
            "lines": [{"variant_id": soap.variant_id, "quantity": "1", "unit_cost": "1000"}],
        },
    )
    settled = shop.post(f"/sync/issues/{issue['id']}/settle", {"note": "Counted"}, expect=200)
    assert settled["status"] == "settled"
    shop.post(f"/sync/issues/{issue['id']}/settle", {"note": "Again"}, expect=409)
    assert left(shop, soap) == "0"
    assert_books_agree(owner_db, shop.id)


def test_missing_stock_is_matched_to_its_batch(till: Till, owner_db: Any) -> None:
    shop = till.business
    milk = shop.product("Milk", "2500", track_batches=True)
    shop.add_stock(milk.variant_id, "1", "1000", batch="A", expiry="2031-01-31")
    till.send(till.sale(milk, "3"))
    (issue,) = issues(shop)
    assert issue["details"]["short"] == "2"
    # A delivery that had not been entered yet.
    shop.add_stock(milk.variant_id, "5", "1000", batch="B", expiry="2031-02-28")
    batches = shop.get(
        "/stock/batches",
        params={"branch_id": shop.branch["id"], "variant_id": milk.variant_id},
    )
    batch = next(row for row in batches if row["number"] == "B")
    body = {"note": "From the new delivery", "batch_id": batch["id"]}
    shop.post(f"/sync/issues/{issue['id']}/settle", body, expect=200)
    left = owner_db.execute(
        "SELECT quantity FROM stock_balances WHERE variant_id = %s ORDER BY quantity",
        (milk.variant_id,),
    ).fetchall()
    assert [row[0] for row in left] == [0, 0, 3]
    assert_books_agree(owner_db, shop.id)


def test_old_prices_and_taxes_are_kept_and_reported(till: Till, owner_db: Any) -> None:
    shop = till.business
    soap = shop.product("Soap", "2500", stock="10")
    # The customer paid 2,000 including 18%, which the server no longer asks for.
    result = till.send(till.sale(soap, price="2000", rate="0.18"))
    saved = shop.get(f"/sales/{result['sale_id']}")
    assert (saved["total"], saved["tax"]) == ("2000", "305")
    assert {row["kind"] for row in issues(shop)} == {"price", "tax"}
    assert_books_agree(owner_db, shop.id)


def test_a_price_changed_after_the_sale_is_not_a_problem(till: Till) -> None:
    shop = till.business
    soap = shop.product("Soap", "2500", stock="10")
    sale = till.sale(soap)
    shop.patch(f"/packs/{soap.pack_id}", {"price": "3000"})
    # Sending took a while, which must not move the sale to after the change.
    sale["sent_at"] = (datetime.now(UTC) - timedelta(seconds=20)).isoformat()
    assert till.send(sale)["issues"] == 0


def test_a_wrong_clock_is_corrected(till: Till) -> None:
    shop = till.business
    soap = shop.product("Soap", "2500", stock="10")
    wrong = datetime.now(UTC) + timedelta(days=400)
    result = till.send(till.sale(soap, occurred_at=wrong.isoformat(), sent_at=wrong.isoformat()))
    saved = shop.get(f"/sales/{result['sale_id']}")
    moment = datetime.fromisoformat(saved["occurred_at"])
    assert abs(datetime.now(UTC) - moment) < timedelta(minutes=1)
    assert [row["kind"] for row in issues(shop)] == ["clock"]


def test_a_sale_for_a_till_that_was_already_closed(till: Till, owner_db: Any) -> None:
    shop = till.business
    soap = shop.product("Soap", "2500", stock="10")
    # The drawer holds 2,500 from a sale the server has not heard of.
    closed = shop.post(f"/shifts/{till.shift['id']}/close", {"counted_cash": "2500"}, expect=200)
    assert closed["difference"] == "2500"
    till.send(till.sale(soap))
    shift = shop.get("/shifts", params={"branch_id": shop.branch["id"]})["items"][0]
    assert (shift["expected_cash"], shift["difference"]) == ("2500", "0")
    balances = shop.balances()
    assert balances["cash"] == 2500
    assert [row["kind"] for row in issues(shop)] == ["closed_till"]
    assert_books_agree(owner_db, shop.id)


def test_what_cannot_be_sent(till: Till, new_business: Callable[..., Business]) -> None:
    shop = till.business
    soap = shop.product("Soap", "2500", stock="10")
    credit = [{"method": "credit", "amount": "2500"}]
    till.send(till.sale(soap, payments=credit), expect=422)
    till.send(till.sale(soap, number="OTHER-X-OFF-261227-120000-AAAA"), expect=422)
    till.send(till.sale(soap, payments=[{"method": "cash", "amount": "1"}]), expect=422)
    other = new_business()
    other.post("/sync/sales", till.sale(soap) | {"sold_by": user_id(other)}, 404)
    shop.staff("Storekeeper").post("/sync/sales", till.sale(soap), expect=403)
    assert left(shop, soap) == "10"


def test_only_a_manager_sends_sales_for_someone_else(till: Till) -> None:
    shop = till.business
    soap = shop.product("Soap", "2500", stock="10")
    cashier = shop.staff("Cashier")
    cashier_id = user_id(cashier)
    # A cashier cannot claim that the owner made a sale.
    cashier.post("/sync/sales", till.sale(soap), expect=403)
    result = shop.staff("Manager").post("/sync/sales", till.sale(soap, sold_by=cashier_id))
    assert shop.get(f"/sales/{result['sale_id']}")["created_by"] == cashier_id
    cashier.get("/sync/issues", expect=403, params={"branch_id": shop.branch["id"]})


def test_restricted_medicine_sold_offline_is_reported(
    new_business: Callable[..., Business],
) -> None:
    shop = new_business(pharmacy_enabled=True)
    till = Till(shop)
    brandex = shop.product("Brandex", "500", stock="50")
    controlled = next(
        row for row in shop.get("/pharmacy/classes") if row["name"] == "Controlled medicine"
    )
    shop.api.request(
        "PUT",
        f"{shop.path}/pharmacy/medicines/{brandex.id}",
        json={"class_id": controlled["id"], "generic_name": "Testamol"},
        expect=200,
    )
    (row,) = shop.get("/sync/items", params={"branch_id": shop.branch["id"]})["items"]
    assert row["is_restricted"] is True
    till.send(till.sale(brandex))
    assert [row["kind"] for row in issues(shop)] == ["restricted"]


def test_items_for_offline_use(till: Till, owner_db: psycopg.Connection[Any]) -> None:
    shop = till.business
    soap = shop.product("Soap", "2500", stock="10")
    shop.product("Sugar", "3000", stock="5")
    params: dict[str, Any] = {"branch_id": shop.branch["id"], "limit": 1}
    first = shop.get("/sync/items", params=params)
    second = shop.get("/sync/items", params=params | {"cursor": first["next_cursor"]})
    assert {first["items"][0]["label"], second["items"][0]["label"]} == {"Soap", "Sugar"}
    assert second["next_cursor"] is None

    # Push everything into the past, then change one thing at a time.
    for table in ("products", "variants", "packs"):
        owner_db.execute(
            f"UPDATE {table} SET updated_at = now() - interval '1 day' WHERE organization_id = %s",
            (shop.id,),
        )
    since = {"branch_id": shop.branch["id"], "since": datetime.now(UTC).isoformat()}
    assert shop.get("/sync/items", params=since)["items"] == []
    shop.sell([(soap, "4")])
    (moved,) = shop.get("/sync/items", params=since)["items"]
    assert (moved["label"], moved["sellable"]) == ("Soap", "6")
    shop.patch(f"/products/{soap.id}", {"is_active": False})
    assert shop.get("/sync/items", params=since)["items"][0]["is_active"] is False


def test_issues_stay_inside_the_branch_and_organization(
    till: Till, new_business: Callable[..., Business]
) -> None:
    shop = till.business
    soap = shop.product("Soap", "2500")
    till.send(till.sale(soap))
    (issue,) = issues(shop)
    settle = {"note": "Not mine"}
    new_business().post(f"/sync/issues/{issue['id']}/settle", settle, expect=404)
    second = shop.post("/branches", {"name": "Second", "code": "SEC"})
    manager = shop.staff("Manager", branch_ids=[second["id"]])
    manager.post(f"/sync/issues/{issue['id']}/settle", settle, expect=403)


def test_recent_records_are_found_by_id() -> None:
    from app.core.ids import first_id_at, new_id

    now = datetime.now(UTC)
    assert (
        first_id_at(now - timedelta(seconds=1)) < new_id() < first_id_at(now + timedelta(seconds=5))
    )
