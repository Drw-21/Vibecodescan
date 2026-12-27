"""Reports are checked against figures worked out by hand."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from tests.books import assert_books_agree
from tests.test_sales import vat

TODAY = datetime.now(ZoneInfo("Africa/Kampala")).date()
PERIOD = {"since": str(TODAY), "until": str(TODAY)}
NOW = {"day": str(TODAY)}


def category(business, name="Rent"):
    return next(row["id"] for row in business.get("/expense-categories") if row["name"] == name)


def spend(business, net, expect=201, **options):
    return business.post(
        "/expenses",
        {
            "branch_id": business.branch["id"],
            "account_id": category(business),
            "description": "Shop rent",
            "spent_on": str(TODAY),
            "net": net,
            "method": "bank",
            **options,
        },
        expect,
    )


def amounts(rows):
    return {row["name"]: row["amount"] for row in rows}


@pytest.fixture
def trading(business):
    """10 bought at 600. 4 sold at 1,000, 1 returned to the shelf. 500 of rent."""
    item = business.product("Soap", "1000", stock="10", cost="600")
    sale = business.sell([(item, "4")])
    business.refund(sale, [("1", True)], refunds=[{"method": "cash", "amount": "1000"}])
    spend(business, "500")
    return business


def test_profit_and_loss(trading):
    report = trading.get("/reports/profit-and-loss", params=PERIOD)
    assert report["total_sales"] == "3000"
    assert amounts(report["cost_of_sales"]) == {"Cost of goods sold": "1800"}
    assert report["gross_profit"] == "1200"
    assert amounts(report["expenses"]) == {"Rent": "500"}
    assert report["net_profit"] == "700"


def test_statements_balance(trading, owner_db):
    sheet = trading.get("/reports/balance-sheet", params=NOW)
    assert amounts(sheet["assets"]) == {"Cash": "3000", "Bank account": "-500", "Stock": "4200"}
    assert amounts(sheet["equity"]) == {"Opening balances": "6000", "Profit this year": "700"}
    assert sheet["total_assets"] == "6700"
    trial = trading.get("/reports/trial-balance", params=NOW)
    assert trial["total"] == "9500"
    assert trial["total"] == str(sum(int(row["credit"]) for row in trial["rows"]))
    assert_books_agree(owner_db, trading.id)


def test_cash_flow_explains_every_shilling(trading):
    accounts = {row["system_key"]: row["id"] for row in trading.get("/accounts")}
    for debit, credit, amount in (
        ("cash", "loans", "10000"),
        ("equipment", "cash", "4000"),
        ("owner_drawings", "cash", "200"),
    ):
        trading.post(
            "/journal",
            {
                "entry_date": str(TODAY),
                "description": "By hand",
                "lines": [
                    {"account_id": accounts[debit], "debit": amount},
                    {"account_id": accounts[credit], "credit": amount},
                ],
            },
        )
    report = trading.get("/reports/cash-flow", params=PERIOD)
    assert amounts(report["operating"]) == {
        "Received from customers": "3000",
        "Paid for expenses": "-500",
    }
    assert amounts(report["investing"]) == {"Equipment and vehicles": "-4000"}
    assert amounts(report["financing"]) == {"Loans": "10000", "Taken out by the owner": "-200"}
    assert (report["opening"], report["change"], report["closing"]) == ("0", "8300", "8300")


def test_ledger_keeps_a_running_balance(trading):
    cash = next(row["id"] for row in trading.get("/accounts") if row["system_key"] == "cash")
    report = trading.get(f"/reports/ledger/{cash}", params=PERIOD)
    assert [row["balance"] for row in report["lines"]] == ["4000", "3000"]
    second = trading.get(f"/reports/ledger/{cash}", params={**PERIOD, "offset": 1})
    assert [row["balance"] for row in second["lines"]] == ["3000"]
    tomorrow = str(TODAY + timedelta(days=1))
    later = trading.get(f"/reports/ledger/{cash}", params={"since": tomorrow, "until": tomorrow})
    assert (later["opening"], later["lines"]) == ("3000", [])


def test_dashboard(trading):
    trading.product("Low", "500", stock="1", cost="100", reorder_level="5")
    board = trading.get("/reports/dashboard", params=PERIOD)
    assert board["figures"] == {
        "sales": "3000",
        "sale_count": 1,
        "average_sale": "3000",
        "gross_profit": "1200",
        "gross_margin": "0.4",
        "expenses": "500",
        "net_profit": "700",
    }
    assert board["previous"]["sales"] == "0"
    assert board["previous"]["gross_margin"] is None
    assert board["trend_step"] == "hour"
    assert sum(int(point["sales"]) for point in board["trend"]) == 3000
    assert [(row["label"], row["quantity"]) for row in board["top_products"]] == [("Soap", "3")]
    assert board["payment_methods"] == [{"method": "cash", "amount": "3000"}]
    assert board["branches"][0]["gross_profit"] == "1200"
    assert board["now"]["stock_value"] == "4300"
    assert board["now"]["low_stock_items"] == 1
    assert amounts(board["now"]["cash"]) == {"Cash": "3000", "Bank account": "-500"}


@pytest.mark.parametrize(("days", "step"), [(7, "day"), (200, "month")])
def test_trend_has_no_gaps(trading, days, step):
    since = str(TODAY - timedelta(days=days - 1))
    board = trading.get("/reports/dashboard", params={"since": since, "until": str(TODAY)})
    assert board["trend_step"] == step
    assert len(board["trend"]) == (days if step == "day" else len(set(board_months(days))))
    assert board["trend"][-1]["sales"] == "3000"


def board_months(days):
    return [str(TODAY - timedelta(days=back))[:7] for back in range(days)]


def test_dashboard_shows_a_manager_only_their_branch(trading):
    other = trading.post("/branches", {"name": "Second", "code": "TWO"})
    manager = trading.staff("Manager", branch_ids=[other["id"]])
    board = manager.get("/reports/dashboard", params=PERIOD)
    assert board["figures"]["sales"] == "0"
    # Unknown, not zero: money is kept for the whole business.
    assert board["now"]["cash"] is None
    manager.get("/reports/dashboard", 403, params={**PERIOD, "branch_id": trading.branch["id"]})
    trading.staff("Cashier").get("/reports/dashboard", 403, params=PERIOD)


def test_tax_report(business):
    business.patch("/settings", {"tax_registered": True, "prices_include_tax": True})
    item = business.product("Soap", "1180", stock="10", cost="600", tax_code_id=vat(business)["id"])
    business.sell([(item, "2")])
    spend(business, "1000", tax="180")
    report = business.get("/reports/tax", params=PERIOD)
    assert [(row["rate"], row["net"], row["tax"]) for row in report["sales"]] == [
        ("0.18", "2000", "360")
    ]
    assert (report["collected"], report["paid_on_purchases"]) == ("360", "180")
    assert report["difference"] == "180"


def test_staff_activity(trading):
    rows = trading.get("/reports/staff-activity", params=PERIOD)
    assert len(rows) == 1
    assert (rows[0]["sale_count"], rows[0]["sales"], rows[0]["returns"]) == (1, "4000", "1000")


def test_expense_waits_for_approval(business, owner_db):
    asker = business.staff("Storekeeper")
    expense = spend(asker, "700")
    assert expense["status"] == "pending"
    assert "bank" not in business.balances()
    decision = f"/expenses/{expense['id']}/decision"
    asker.post(decision, {"approve": True}, 403)
    assert business.post(decision, {"approve": True}, 200)["status"] == "approved"
    assert business.balances()["bank"] == -700
    business.post(decision, {"approve": True}, 409)
    business.post(f"/expenses/{expense['id']}/cancel", {"reason": "Recorded twice"}, 200)
    assert business.balances().get("bank", 0) == 0
    assert_books_agree(owner_db, business.id)


def test_expense_from_the_till_changes_the_cash_expected(business):
    shift = business.open_till("5000")
    spend(business, "1500", method="cash", shift_id=shift["id"])
    closed = business.post(f"/shifts/{shift['id']}/close", {"counted_cash": "3500"}, 200)
    assert closed["expected_cash"] == "3500"


def test_expense_rules(business):
    spend(business, "100", 422, spent_on=str(TODAY + timedelta(days=1)))
    spend(business, "100", 422, tax="18")
    cost = next(
        row["id"] for row in business.get("/accounts") if row["system_key"] == "cost_of_sales"
    )
    spend(business, "100", 422, account_id=cost)


def test_attendance(business):
    cashier = business.staff("Cashier")
    assert cashier.get("/me/attendance")["is_available"] is False
    here = {"branch_id": business.branch["id"]}
    cashier.post("/me/attendance/start", here, 422)
    business.patch("/settings", {"attendance_enabled": True})
    membership = cashier.get("/me")["membership_id"]
    business.post("/employees", {"full_name": "Test Cashier", "membership_id": membership, **here})
    assert cashier.post("/me/attendance/start", here, 200)["current"]
    cashier.post("/me/attendance/start", here, 409)
    assert cashier.post("/me/attendance/stop", None, 200)["current"] is None
    cashier.post("/me/attendance/stop", None, 409)
    row = business.get("/attendance", params=PERIOD)[0]
    assert row["employee_name"] == "Test Cashier"
    start = datetime.fromisoformat(row["started_at"])
    fixed = business.patch(
        f"/attendance/{row['id']}",
        {
            "started_at": (start - timedelta(hours=8)).isoformat(),
            "ended_at": row["ended_at"],
            "reason": "Forgot to start",
        },
    )
    assert fixed["is_corrected"] is True
    cashier.get("/employees", 403)
