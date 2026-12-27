from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from tests.books import assert_books_agree


@pytest.fixture
def supplier(business):
    return business.post("/suppliers", {"name": "Kampala Wholesale", "payment_days": 30})


def order_for(business, supplier, *lines, place=True):
    order = business.post(
        "/purchase-orders",
        {
            "supplier_id": supplier["id"],
            "branch_id": business.branch["id"],
            "lines": [
                {"pack_id": pack, "quantity": quantity, "unit_cost": cost}
                for pack, quantity, cost in lines
            ],
        },
    )
    if place:
        order = business.post(f"/purchase-orders/{order['id']}/place", expect=200)
    return order


def receive(business, supplier, lines, *, order=None, expect=201):
    return business.post(
        "/goods-receipts",
        {
            "supplier_id": supplier["id"],
            "branch_id": business.branch["id"],
            "order_id": order and order["id"],
            "lines": lines,
        },
        expect,
    )


def invoice(business, supplier, receipts, net, *, tax="0", reference="INV-1", expect=201, **more):
    return business.post(
        "/supplier-invoices",
        {
            "supplier_id": supplier["id"],
            "receipt_ids": [receipt["id"] for receipt in receipts],
            "reference": reference,
            "invoice_date": datetime.now(UTC).date().isoformat(),
            "net": net,
            "tax": tax,
            **more,
        },
        expect,
    )


def pay(business, supplier, amount, expect=201, **options):
    body = {"supplier_id": supplier["id"], "branch_id": business.branch["id"], "amount": amount}
    return business.post("/supplier-payments", {**body, "method": "bank", **options}, expect)


def test_order_deliver_in_parts_invoice_and_pay(business, supplier, owner_db):
    item = business.product(
        "Panadol",
        unit="tablet",
        packs=[
            {"name": "tablet", "price": "100"},
            {"name": "Box", "units": "100", "price": "9000"},
        ],
        track_batches=True,
    )
    order = order_for(business, supplier, (item.packs["Box"], "10", "6000"))
    assert (order["status"], order["total"]) == ("ordered", "60000")
    line = {"pack_id": item.packs["Box"], "order_line_id": order["lines"][0]["id"]}
    batch = {"batch_number": "B1", "expiry_date": "2035-01-01"}
    first = receive(business, supplier, [{**line, "quantity": "4", **batch}], order=order)
    assert first["value"] == "24000"
    assert business.get(f"/purchase-orders/{order['id']}")["status"] == "part_received"
    second = receive(business, supplier, [{**line, "quantity": "6", **batch}], order=order)
    after = business.get(f"/purchase-orders/{order['id']}")
    assert (after["status"], after["lines"][0]["received"]) == ("received", "10")
    assert business.batches_of(item.variant_id) == {"B1": "1000"}
    assert business.stock_of(item.variant_id)["average_cost"] == "60"
    assert business.balances() == {"inventory": 60000, "goods_received_not_invoiced": -60000}
    refused = receive(
        business, supplier, [{**line, "quantity": "1", **batch}], order=order, expect=409
    )
    assert refused["code"] == "order_not_open"

    bill = invoice(business, supplier, [first, second], "61000")
    due = (datetime.now(UTC) + timedelta(days=30)).date().isoformat()
    assert (bill["total"], bill["outstanding"], bill["due_date"]) == ("61000", "61000", due)
    assert business.balances() == {
        "inventory": 60000,
        "purchase_price_variance": 1000,
        "accounts_payable": -61000,
    }
    pay(business, supplier, "41000")
    assert business.get("/supplier-invoices")["items"][0]["outstanding"] == "20000"
    seen = business.get(f"/suppliers/{supplier['id']}")
    assert (seen["balance"], seen["measured_orders"]) == ("20000", 1)
    amounts = [
        row["amount"] for row in business.get(f"/suppliers/{supplier['id']}/statement")["items"]
    ]
    assert amounts == ["-41000", "61000"]
    prices = business.get(f"/variants/{item.variant_id}/supplier-prices")
    assert [price["unit_cost"] for price in prices] == ["60", "60"]
    assert_books_agree(owner_db, business.id)


def test_payments_settle_the_oldest_invoices_first(business, supplier):
    item = business.product()
    line = {"pack_id": item.pack_id, "quantity": "1", "unit_cost": "1000"}
    today = datetime.now(UTC).date()
    for number, days in (("LATE", 60), ("SOON", 5), ("NEXT", 20)):
        receipt = receive(business, supplier, [line])
        due = (today + timedelta(days=days)).isoformat()
        invoice(business, supplier, [receipt], "1000", reference=number, due_date=due)
    pay(business, supplier, "1500")

    def unpaid():
        rows = business.get("/supplier-invoices", params={"unpaid_only": True})["items"]
        return {row["reference"]: row["outstanding"] for row in rows}

    assert unpaid() == {"NEXT": "500", "LATE": "1000"}
    paid = pay(business, supplier, "2000")
    assert unpaid() == {}
    assert business.get(f"/suppliers/{supplier['id']}")["balance"] == "-500"
    path = f"/supplier-payments/{paid['id']}/cancel"
    business.post(path, {"reason": "Bounced"}, expect=200)
    business.post(path, {"reason": "Bounced"}, expect=409)
    assert unpaid() == {"NEXT": "500", "LATE": "1000"}


def test_cancelled_invoice_can_be_entered_again(business, supplier, owner_db):
    item = business.product()
    receipt = receive(
        business, supplier, [{"pack_id": item.pack_id, "quantity": "2", "unit_cost": "500"}]
    )
    before = business.balances()
    wrong = invoice(business, supplier, [receipt], "10000")
    assert invoice(business, supplier, [receipt], "1000", reference="B", expect=409)["code"] == (
        "already_invoiced"
    )
    business.post(f"/supplier-invoices/{wrong['id']}/cancel", {"reason": "Typing"}, expect=200)
    assert business.balances() == before
    assert invoice(business, supplier, [receipt], "1000")["outstanding"] == "1000"
    assert_books_agree(owner_db, business.id)


def test_input_tax_only_for_registered_businesses(business, supplier):
    item = business.product()
    receipt = receive(
        business, supplier, [{"pack_id": item.pack_id, "quantity": "1", "unit_cost": "10000"}]
    )
    refused = invoice(business, supplier, [receipt], "10000", tax="1800", expect=422)
    assert refused["code"] == "not_tax_registered"
    business.patch("/settings", {"tax_registered": True})
    invoice(business, supplier, [receipt], "10000", tax="1800")
    balances = business.balances()
    assert (balances["input_tax"], balances["accounts_payable"]) == (1800, -11800)


def test_goods_returned_to_supplier(business, supplier, owner_db):
    item = business.product(track_batches=True)
    line = {"pack_id": item.pack_id, "quantity": "10", "unit_cost": "500"}
    receive(business, supplier, [{**line, "batch_number": "X", "expiry_date": "2035-01-01"}])
    batch = business.get(
        "/stock/batches",
        params={"branch_id": business.branch["id"], "variant_id": item.variant_id},
    )[0]
    body = {
        "supplier_id": supplier["id"],
        "branch_id": business.branch["id"],
        "variant_id": item.variant_id,
        "batch_id": batch["id"],
        "reason": "Damaged box",
        "credit": "1900",
    }
    business.post("/purchase-returns", {**body, "quantity": "11"}, expect=409)
    business.post("/purchase-returns", {**body, "quantity": "4"})
    balances = business.balances()
    assert balances["accounts_payable"] == 1900
    assert balances["purchase_price_variance"] == 100
    assert balances["inventory"] == 3000
    assert_books_agree(owner_db, business.id)


def test_cash_from_the_till_pays_a_supplier(business, supplier):
    till = business.open_till("5000")
    refused = pay(business, supplier, "6000", method="cash", shift_id=till["id"], expect=422)
    assert refused["code"] == "not_enough_cash"
    paid = pay(business, supplier, "2000", method="cash", shift_id=till["id"])
    business.post(f"/supplier-payments/{paid['id']}/cancel", {"reason": "Wrong"}, expect=200)
    pay(business, supplier, "1500", method="cash", shift_id=till["id"])
    closed = business.post(f"/shifts/{till['id']}/close", {"counted_cash": "3500"}, expect=200)
    assert closed["difference"] == "0"


def test_storekeeper_receives_without_seeing_or_changing_costs(business, supplier):
    item = business.product()
    order = order_for(business, supplier, (item.pack_id, "5", "700"))
    keeper = business.staff("Storekeeper")
    assert keeper.get(f"/purchase-orders/{order['id']}")["total"] is None
    line = {
        "pack_id": item.pack_id,
        "order_line_id": order["lines"][0]["id"],
        "quantity": "5",
    }
    receive(keeper, supplier, [{**line, "unit_cost": "1"}], order=order, expect=403)
    receipt = receive(keeper, supplier, [line], order=order)
    assert (receipt["value"], receipt["lines"][0]["unit_cost"]) == (None, None)
    assert business.stock_of(item.variant_id)["value"] == "3500"
    keeper.get("/supplier-invoices", expect=403)
    pay(keeper, supplier, "1", expect=403)


def test_order_rules(business, supplier):
    item = business.product()
    order = order_for(business, supplier, (item.pack_id, "5", "700"), place=False)
    body = {
        "supplier_id": supplier["id"],
        "branch_id": business.branch["id"],
        "lines": [{"pack_id": item.pack_id, "quantity": "9", "unit_cost": "650"}],
    }
    path = f"/purchase-orders/{order['id']}"
    changed = business.api.request("PUT", business.path + path, json=body, expect=200).json()
    assert Decimal(changed["total"]) == 5850
    line = {"pack_id": item.pack_id, "quantity": "1", "unit_cost": "650"}
    receive(business, supplier, [line], order=order, expect=409)
    business.post(f"{path}/place", expect=200)
    business.api.request("PUT", business.path + path, json=body, expect=409)
    assert business.post(f"{path}/close", expect=200)["status"] == "cancelled"
    business.post(f"{path}/close", expect=409)
    receive(business, supplier, [{**line, "unit_cost": None}], expect=422)
    tracked = business.product("Syrup", track_batches=True)
    expired = {
        "pack_id": tracked.pack_id,
        "quantity": "1",
        "unit_cost": "1",
        "batch_number": "OLD",
        "expiry_date": "2020-01-01",
    }
    assert receive(business, supplier, [expired], expect=422)["code"] == "already_expired"
