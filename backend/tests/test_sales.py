import json
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

import pytest

from app.modules.sales.pricing import PriceLine, price_sale
from tests.books import assert_books_agree

CASES = json.loads((Path(__file__).parents[2] / "shared/pricing-cases.json").read_text())


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_price_arithmetic(case):
    lines = [
        PriceLine(**{name: Decimal(value) for name, value in line.items()})
        for line in case["lines"]
    ]
    priced = price_sale(
        lines,
        Decimal(case["discount"]),
        tax_inclusive=case["tax_inclusive"],
        currency=case["currency"],
    )
    actual = [{"discount": p.discount, "net": p.net, "tax": p.tax} for p in priced]
    assert actual == [{k: Decimal(v) for k, v in line.items()} for line in case["expected"]]


def vat(business):
    rate = {"rate": "0.18", "valid_from": "2020-01-01"}
    return business.post("/tax-codes", {"name": "VAT", "kind": "taxable", "rate": rate})


def test_cash_sale_reaches_stock_till_and_books(business, owner_db):
    soap = business.product("Soap", "2500", stock="10", cost="1800")
    sale = business.sell([(soap, "2")], cash="10000")
    assert (sale["total"], sale["change"], sale["cost"]) == ("5000", "5000", "3600")
    assert sale["number"].startswith(f"{business.branch['code']}-")
    assert business.stock_of(soap.variant_id)["on_hand"] == "8"
    assert business.balances() == {
        "cash": 5000,
        "sales": -5000,
        "cost_of_sales": 3600,
        "inventory": 14400,
        "opening_balance_equity": -18000,
    }
    assert_books_agree(owner_db, business.id)


def test_split_payment_and_unverified_mobile_money(business, owner_db):
    item = business.product(stock="10")
    sale = business.sell(
        [(item, "5")],
        payments=[
            {"method": "mtn_momo", "amount": "3000", "reference": "MP123"},
            {"method": "cash", "amount": "5000"},
        ],
    )
    assert sale["change"] == "3000"
    assert {p["method"]: p["amount"] for p in sale["payments"]} == {
        "mtn_momo": "3000",
        "cash": "2000",
    }
    assert not any(payment["is_verified"] for payment in sale["payments"])
    balances = business.balances()
    assert (balances["cash"], balances["mobile_money_mtn"]) == (2000, 3000)


@pytest.mark.parametrize(
    ("payments", "code"),
    [
        ([{"method": "cash", "amount": "900"}], "underpaid"),
        ([{"method": "card", "amount": "1100"}], "overpaid"),
        ([], "underpaid"),
        ([{"method": "credit", "amount": "1000"}], "no_customer"),
        ([{"method": "loyalty", "amount": "1000"}], "no_customer"),
    ],
)
def test_wrong_payments_change_nothing(business, owner_db, payments, code):
    item = business.product(stock="5")
    refused = business.sell([(item, "1")], payments=payments, expect=422)
    assert refused["code"] == code
    assert business.stock_of(item.variant_id)["on_hand"] == "5"
    assert "sales" not in business.balances()


def test_registered_business_charges_the_rate_of_the_day(business, owner_db):
    code = vat(business)
    item = business.product(price="11800", stock="5", tax_code_id=code["id"])
    assert business.sell([(item, "1")])["tax"] == "0"
    business.patch("/settings", {"tax_registered": True})
    sale = business.sell([(item, "1")])
    assert (sale["net"], sale["tax"], sale["total"]) == ("10000", "1800", "11800")
    assert business.balances()["output_tax"] == -1800


def test_repeated_request_makes_one_sale(business, owner_db):
    item = business.product(stock="5")
    first = business.sell([(item, "1")], key="same-key-1")
    assert business.sell([(item, "1")], key="same-key-1") == first
    assert business.stock_of(item.variant_id)["on_hand"] == "4"
    clash = business.sell([(item, "2")], key="same-key-1", expect=409)
    assert clash["code"] == "idempotency_key_reused"


def test_old_price_is_refused(business):
    item = business.product(stock="5")
    business.patch(f"/packs/{item.pack_id}", {"price": "1200"})
    refused = business.sell([(item, "1", "1000")], expect=409)
    assert refused["code"] == "price_changed"
    assert refused["details"]["prices"][0]["price"] == "1200"


def test_discounts_over_the_limit_need_a_manager(business, owner_db):
    item = business.product(price="10000", stock="20")
    cashier, manager = business.staff("Cashier"), business.staff("Manager")
    manager_id = manager.set_pin("4812")
    till = cashier.open_till()
    assert cashier.sell([(item, "1")], discount="500", shift=till)["total"] == "9500"
    refused = cashier.sell([(item, "1")], discount="501", shift=till, expect=403)
    assert refused["code"] == "approval_required"
    wrong = {"membership_id": manager_id, "pin": "0000"}
    refused = cashier.sell([(item, "1")], discount="501", shift=till, approval=wrong, expect=403)
    assert refused["code"] == "wrong_pin"
    right = {"membership_id": manager_id, "pin": "4812"}
    assert cashier.sell([(item, "1")], discount="501", shift=till, approval=right)
    log = business.get("/audit-log")["items"]
    entry = next(row for row in log if row["action"] == "sale.approved")
    assert entry["details"]["discount"] == "501"
    assert_books_agree(owner_db, business.id)


def test_credit_sale_limit_payment_and_statement(business, owner_db):
    item = business.product(price="10000", stock="20")
    cashier = business.staff("Cashier")
    customer = cashier.post("/customers", {"name": "Okello John", "phone": "0772000001"})
    till = cashier.open_till()
    credit = [{"method": "credit", "amount": "10000"}]
    options = {"payments": credit, "customer_id": customer["id"], "shift": till}
    assert cashier.sell([(item, "1")], **options, expect=403)["code"] == ("approval_required")
    cashier.patch(f"/customers/{customer['id']}", {"credit_limit": "15000"}, expect=403)
    business.patch(f"/customers/{customer['id']}", {"credit_limit": "15000"})
    cashier.sell([(item, "1")], **options)
    cashier.sell([(item, "1")], **options, expect=403)
    path = f"/customers/{customer['id']}"
    pay = {"method": "cash", "branch_id": business.branch["id"], "shift_id": till["id"]}
    too_much = cashier.post(f"{path}/payments", {**pay, "amount": "10001"}, expect=409)
    assert too_much["code"] == "overpayment"
    paid = cashier.post(f"{path}/payments", {**pay, "amount": "4000"})
    assert paid["balance"] == "6000"
    assert cashier.get(path)["balance"] == "6000"
    amounts = [row["amount"] for row in business.get(f"{path}/statement")["items"]]
    assert amounts == ["-4000", "10000"]
    owing = business.get("/customers", params={"owing_only": True})["items"]
    assert [row["name"] for row in owing] == ["Okello John"]
    business.post(f"{path}/erase", expect=422)
    business.post(f"{path}/payments", {**pay, "amount": "6000"})
    business.post(f"{path}/erase", expect=204)
    business.get(path, expect=404)
    assert "Okello" not in json.dumps(business.get("/audit-log"))
    assert business.balances().get("accounts_receivable") is None


def test_loyalty_points(business, owner_db):
    business.patch("/settings", {"loyalty_spend_per_point": "1000", "loyalty_point_value": "50"})
    item = business.product(price="10000", stock="20")
    customer = business.post("/customers", {"name": "Akello"})
    path = f"/customers/{customer['id']}"
    sale = business.sell([(item, "2")], customer_id=customer["id"])
    assert sale["points_earned"] == 20
    pay = [{"method": "loyalty", "amount": "1000"}, {"method": "cash", "amount": "9000"}]
    second = business.sell([(item, "1")], customer_id=customer["id"], payments=pay)
    assert second["points_earned"] == 9
    assert business.get(path)["loyalty_points"] == 9
    refused = business.sell([(item, "1")], customer_id=customer["id"], payments=pay, expect=409)
    assert refused["code"] == "not_enough_points"
    # A full refund gives the 20 used points back and takes the 9 earned.
    business.refund(second, [("1", False)], refunds=pay)
    assert business.get(path)["loyalty_points"] == 20
    assert_books_agree(owner_db, business.id)


def test_returns_put_back_stock_money_and_batches(business, owner_db):
    item = business.product("Syrup", "1000", track_batches=True)
    business.add_stock(item.variant_id, "2", "600", batch="A", expiry="2035-01-01")
    business.add_stock(item.variant_id, "5", "700", batch="B", expiry="2036-01-01")
    sale = business.sell([(item, "4")])
    assert business.batches_of(item.variant_id) == {"B": "3"}
    cash = [{"method": "cash", "amount": "3000"}]
    business.refund(sale, [("3", True)], refunds=cash)
    assert business.batches_of(item.variant_id) == {"A": "1", "B": "5"}
    assert_books_agree(owner_db, business.id)
    refused = business.refund(sale, [("2", False)], refunds=cash, expect=409)
    assert refused["code"] == "too_many_returned"
    one = [{"method": "cash", "amount": "1000"}]
    business.refund(sale, [("1", False)], refunds=[{**one[0], "amount": "999"}], expect=422)
    business.refund(sale, [("1", False)], refunds=one)
    after = business.get(f"/sales/{sale['id']}")
    assert after["returned_total"] == after["total"] == "4000"
    assert len(business.get(f"/sales/{sale['id']}/returns")) == 2
    balances = business.balances()
    assert "sales" not in balances
    assert "cash" not in balances
    assert_books_agree(owner_db, business.id)


def test_partial_refunds_add_up_exactly(business, owner_db):
    business.patch("/settings", {"tax_registered": True, "prices_include_tax": False})
    code = vat(business)
    item = business.product(price="333", stock="10", tax_code_id=code["id"])
    sale = business.sell([(item, "3")], discount="100")
    left = Decimal(sale["total"])
    for amount in ("354", "353"):
        wrong = business.refund(
            sale, [("1", True)], refunds=[{"method": "cash", "amount": "1"}], expect=422
        )
        exact = wrong["details"]["total"]
        assert abs(Decimal(exact) - Decimal(amount)) < 5
        business.refund(sale, [("1", True)], refunds=[{"method": "cash", "amount": exact}])
        left -= Decimal(exact)
    business.refund(sale, [("1", True)], refunds=[{"method": "cash", "amount": str(left)}])
    assert business.balances().keys() == {"inventory", "opening_balance_equity"}
    assert_books_agree(owner_db, business.id)


def test_refunds_need_permission_and_go_back_the_way_they_came(business):
    item = business.product(price="10000", stock="20")
    cashier = business.staff("Cashier")
    till = cashier.open_till()
    customer = business.post("/customers", {"name": "Akello", "credit_limit": "50000"})
    sale = cashier.sell(
        [(item, "1")],
        shift=till,
        customer_id=customer["id"],
        payments=[{"method": "credit", "amount": "10000"}],
    )
    cash = [{"method": "cash", "amount": "10000"}]
    refused = cashier.refund(sale, [("1", True)], refunds=cash, shift=till, expect=403)
    assert refused["code"] == "approval_required"
    refused = business.refund(sale, [("1", True)], refunds=cash, shift=till, expect=422)
    assert refused["code"] == "refund_method"
    credit = [{"method": "credit", "amount": "10000"}]
    business.refund(sale, [("1", True)], refunds=credit, shift=till)
    assert business.get(f"/customers/{customer['id']}")["balance"] == "0"


def test_closing_a_till_finds_the_difference(business, owner_db):
    item = business.product(stock="20")
    cashier = business.staff("Cashier")
    till = cashier.open_till("50000")
    cashier.post("/shifts", {"device_id": till["device_id"], "opening_float": "0"}, expect=409)
    cashier.sell([(item, "5")], shift=till)
    seen = cashier.get(f"/devices/{till['device_id']}/shift")
    assert (seen["expected_cash"], seen["totals"]) == (None, [])
    business.post(f"/shifts/{till['id']}/cash", {"kind": "to_bank", "amount": "30000"})
    business.post(f"/shifts/{till['id']}/cash", {"kind": "to_bank", "amount": "30000"}, expect=422)
    closed = cashier.post(f"/shifts/{till['id']}/close", {"counted_cash": "24500"}, expect=200)
    assert (closed["expected_cash"], closed["difference"]) == ("25000", "-500")
    assert business.balances()["cash_over_short"] == 500
    refused = cashier.sell([(item, "1")], shift=till, expect=409)
    assert refused["code"] == "shift_closed"
    assert cashier.get(f"/devices/{till['device_id']}/shift") is None


def test_only_the_opener_or_a_manager_closes_a_till(business):
    till = business.staff("Cashier").open_till()
    path = f"/shifts/{till['id']}/close"
    business.staff("Cashier").post(path, {"counted_cash": "0"}, expect=403)
    business.staff("Manager").post(path, {"counted_cash": "0"}, expect=200)


def test_cashiers_see_only_their_own_sales_and_no_costs(business):
    item = business.product(stock="20")
    first, second = business.staff("Cashier"), business.staff("Cashier")
    till = first.open_till()
    mine = first.sell([(item, "1")], shift=till)
    assert mine["cost"] is None
    assert mine["lines"][0]["cost"] is None
    params = {"branch_id": business.branch["id"]}
    assert len(first.get("/sales", params=params)["items"]) == 1
    assert second.get("/sales", params=params)["items"] == []
    second.get(f"/sales/{mine['id']}", expect=404)
    assert business.get(f"/sales/{mine['id']}")["cost"] == "600"


def test_till_items(business):
    paracetamol = business.product(
        "Paracetamol",
        unit="tablet",
        stock="100",
        packs=[
            {"name": "tablet", "price": "100"},
            {"name": "Box", "units": "50", "price": "4000", "barcode": "6001234567890"},
        ],
    )
    params = {"branch_id": business.branch["id"]}
    rows = business.get("/till/items", params=params)["items"]
    assert [row["label"] for row in rows] == ["Paracetamol", "Paracetamol (Box)"]
    found = business.get("/till/items", params={**params, "search": "6001234567890"})["items"]
    assert [(row["pack_name"], row["units"], row["sellable"]) for row in found] == [
        ("Box", "50", "100")
    ]
    box = paracetamol.packs["Box"]
    business.sell([(box, "1", "4000")])
    assert business.stock_of(paracetamol.variant_id)["on_hand"] == "50"
    first = business.get("/till/items", params={**params, "limit": 1})
    rest = business.get("/till/items", params={**params, "cursor": first["next_cursor"]})
    assert len(rest["items"]) == 1


def test_many_tills_sell_the_last_items_once(business, owner_db):
    item = business.product(stock="7")
    tills = [business.open_till() for _ in range(4)]

    def attempt(number):
        response = business.api.request(
            "POST",
            f"{business.path}/sales",
            json={
                "shift_id": tills[number % 4]["id"],
                "lines": [{"pack_id": item.pack_id, "quantity": "1", "unit_price": "1000"}],
                "payments": [{"method": "cash", "amount": "1000"}],
            },
            key=f"race-{number}-key",
        )
        return response.status_code

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(attempt, range(20)))
    assert sorted(set(results)) in ([201, 409], [201, 422])
    assert results.count(201) == 7
    params = {"branch_id": business.branch["id"]}
    numbers = [row["number"] for row in business.get("/sales", params=params)["items"]]
    assert len(set(numbers)) == 7
    assert_books_agree(owner_db, business.id)
