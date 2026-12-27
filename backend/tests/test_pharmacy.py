from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from tests.books import assert_books_agree

TODAY = datetime.now(ZoneInfo("Africa/Kampala")).date()
PERIOD = {"since": str(TODAY), "until": str(TODAY)}
SOON = str(TODAY + timedelta(days=200))
LATER = str(TODAY + timedelta(days=400))


@pytest.fixture
def pharmacy(business):
    business.patch("/settings", {"pharmacy_enabled": True})
    return business


def medicine(business, kind, name="Brandex", **stock):
    """A medicine of one class, with 100 tablets in stock."""
    item = business.product(name, "500", track_batches=True, unit="tablet")
    classes = {row["name"]: row["id"] for row in business.get("/pharmacy/classes")}
    business.api.request(
        "PUT",
        f"{business.path}/pharmacy/medicines/{item.id}",
        json={"class_id": classes[kind], "generic_name": "Testamol", "strength": "500mg"},
        expect=200,
    )
    business.add_stock(item.variant_id, "100", "200", batch="B1", expiry=SOON, **stock)
    return item


def prescribe(business, item, quantity="20", expect=201, **options):
    return business.post(
        "/pharmacy/prescriptions",
        {
            "branch_id": business.branch["id"],
            "patient_name": "Patient One",
            "prescriber_name": "Dr Example",
            "issued_on": str(TODAY),
            "lines": [{"variant_id": item.variant_id, "quantity": quantity}],
            **options,
        },
        expect,
    )


def register(business, **options):
    params = {**PERIOD, "branch_id": business.branch["id"], **options}
    return business.get("/pharmacy/register", params=params)


def test_restricted_medicine_needs_prescription_and_pharmacist(pharmacy, owner_db):
    item = medicine(pharmacy, "Controlled medicine")
    pharmacist = pharmacy.staff("Pharmacist")
    approver = pharmacist.set_pin()
    cashier = pharmacy.staff("Cashier")
    till = cashier.open_till()

    def sell(quantity, expect, **options):
        return cashier.sell([(item, quantity)], shift=till, expect=expect, **options)

    assert sell("10", 422)["code"] == "prescription_required"
    script = prescribe(pharmacist, item)
    given = {"extras": {"prescription": script["number"].lower()}}
    assert sell("10", 403, **given)["code"] == "pharmacist_approval_required"
    manager_pin = pharmacy.set_pin("7391")
    wrong = {"pharmacist": {"membership_id": manager_pin, "pin": "7391"}}
    assert sell("10", 403, **given, approvals=wrong)["code"] == "approver_forbidden"
    approved = {"pharmacist": {"membership_id": approver, "pin": "4812"}}
    sale = sell("15", 201, **given, approvals=approved)
    assert sell("6", 422, **given, approvals=approved)["code"] == "prescription_used"

    [row] = register(pharmacist)
    assert (row["quantity"], row["batch_numbers"], row["patient_name"]) == (
        "15",
        "B1",
        "Patient One",
    )
    assert (row["pharmacist"], row["sale_number"]) == ("Test Pharmacist", sale["number"])

    pharmacy.refund(
        sale, [("5", False)], shift=till, refunds=[{"method": "cash", "amount": "2500"}]
    )
    assert [row["quantity"] for row in register(pharmacist)] == ["-5", "15"]
    sell("10", 201, **given, approvals=approved)
    path = f"/pharmacy/prescriptions/{script['id']}"
    assert pharmacist.get(path)["status"] == "completed"
    assert sell("1", 422, **given, approvals=approved)["code"] == "prescription_closed"
    assert_books_agree(owner_db, pharmacy.id)


def test_rules_belong_to_the_business(pharmacy):
    item = medicine(pharmacy, "Pharmacy medicine")
    cashier = pharmacy.staff("Cashier")
    assert cashier.sell([(item, "1")], expect=403)["code"] == "pharmacist_approval_required"
    kind = next(
        row for row in pharmacy.get("/pharmacy/classes") if row["name"] == "Pharmacy medicine"
    )
    assert len(cashier.get("/pharmacy/restrictions")) == 1
    pharmacy.api.request(
        "PUT",
        f"{pharmacy.path}/pharmacy/classes/{kind['id']}",
        json={"name": "Pharmacy medicine", "needs_pharmacist": False},
        expect=200,
    )
    assert cashier.get("/pharmacy/restrictions") == []
    cashier.sell([(item, "1")])


def test_expired_and_cancelled_prescriptions_are_refused(pharmacy):
    item = medicine(pharmacy, "Prescription only")
    pharmacist = pharmacy.staff("Pharmacist")
    yesterday = str(TODAY - timedelta(days=1))
    old = prescribe(pharmacist, item, issued_on=yesterday, valid_until=yesterday)
    refused = pharmacist.sell([(item, "1")], expect=422, extras={"prescription": old["number"]})
    assert refused["code"] == "prescription_expired"
    script = prescribe(pharmacist, item)
    pharmacist.post(
        f"/pharmacy/prescriptions/{script['id']}/cancel", {"reason": "Wrong patient"}, 200
    )
    refused = pharmacist.sell([(item, "1")], expect=422, extras={"prescription": script["number"]})
    assert refused["code"] == "prescription_closed"
    other = medicine(pharmacy, "Prescription only", name="Otherex")
    script = prescribe(pharmacist, other)
    refused = pharmacist.sell([(item, "1")], expect=422, extras={"prescription": script["number"]})
    assert refused["code"] == "not_prescribed"


def test_generic_name_finds_the_brand(pharmacy):
    item = medicine(pharmacy, "General sale")
    params = {"branch_id": pharmacy.branch["id"], "search": "testamol"}
    assert [row["variant_id"] for row in pharmacy.get("/till/items", params=params)["items"]] == [
        item.variant_id
    ]
    assert len(pharmacy.get("/stock", params=params)["items"]) == 1
    row = pharmacy.get("/pharmacy/medicines", params={"search": "testamol"})["items"][0]
    assert row["medicine"]["strength"] == "500mg"


def test_patient_records_are_for_pharmacists(pharmacy):
    for role in ("Manager", "Cashier", "Accountant"):
        person = pharmacy.staff(role)
        params = {"branch_id": pharmacy.branch["id"]}
        person.get("/pharmacy/prescriptions", 403, params=params)
        person.get("/pharmacy/register", 403, params={**params, **PERIOD})


def test_recall_blocks_and_traces_a_batch(pharmacy, owner_db):
    supplier = pharmacy.post("/suppliers", {"name": "Medical Stores"})
    item = medicine(pharmacy, "General sale")
    pharmacy.post(
        "/goods-receipts",
        {
            "supplier_id": supplier["id"],
            "branch_id": pharmacy.branch["id"],
            "lines": [
                {
                    "pack_id": item.pack_id,
                    "quantity": "50",
                    "unit_cost": "200",
                    "batch_number": "B2",
                    "expiry_date": LATER,
                }
            ],
        },
    )
    customer = pharmacy.post("/customers", {"name": "Sarah", "phone": "0700000001"})
    pharmacy.sell([(item, "110")], customer_id=customer["id"])
    batches = pharmacy.get("/pharmacy/batches", params={"search": "testamol b2"})
    recall = pharmacy.post(
        "/pharmacy/recalls", {"reason": "Failed quality test", "batch_ids": [batches[0]["id"]]}
    )
    assert [(row["branch_name"], row["quantity"]) for row in recall["in_stock"]] == [
        ("Main branch", "40")
    ]
    assert [(row["customer_name"], row["quantity"]) for row in recall["sold"]] == [("Sarah", "10")]
    assert [row["supplier_name"] for row in recall["supplied"]] == ["Medical Stores"]
    pharmacy.sell([(item, "1")], expect=409)

    second = pharmacy.post(
        "/pharmacy/recalls", {"reason": "Second notice", "batch_ids": [batches[0]["id"]]}
    )
    close = {"outcome": "Notice withdrawn", "release": True}
    pharmacy.post(f"/pharmacy/recalls/{second['id']}/close", close, 200)
    pharmacy.sell([(item, "1")], expect=409)
    pharmacy.post(f"/pharmacy/recalls/{recall['id']}/close", close, 200)
    pharmacy.sell([(item, "1")])
    assert_books_agree(owner_db, pharmacy.id)


def test_other_businesses_ignore_pharmacy_rules(business):
    item = business.product(stock="5")
    business.sell([(item, "1")])
    assert business.get("/pharmacy/restrictions") == []
    assert business.get("/pharmacy/medicines", 422)["code"] == "pharmacy_off"
