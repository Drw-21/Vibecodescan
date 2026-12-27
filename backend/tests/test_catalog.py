from datetime import UTC, datetime, timedelta


def test_product_with_several_packs(business):
    item = business.product(
        "Paracetamol 500mg",
        unit="tablet",
        sku="PARA500",
        packs=[
            {"name": "Tablet", "price": "100", "barcode": "111"},
            {"name": "Strip", "units": "10", "price": "900", "barcode": "222"},
        ],
    )
    found = business.get("/products", params={"search": "222"})["items"]
    assert [product["id"] for product in found] == [item.id]
    assert [pack["units"] for pack in found[0]["variants"][0]["packs"]] == ["1.000", "10.000"]
    assert business.get("/products", params={"search": "para 500"})["items"]
    assert business.get("/products", params={"search": "100%"})["items"] == []


def test_barcodes_and_codes_are_unique(business, new_business):
    pack = {"name": "piece", "price": "1", "barcode": "555"}
    business.product("A", packs=[pack], sku="A1")
    body = {"name": "B", "variants": [{"packs": [pack]}]}
    assert business.post("/products", body, expect=409)["code"] == "barcode_taken"
    body = {"name": "B", "variants": [{"sku": "A1", "packs": [{"name": "x", "price": "1"}]}]}
    assert business.post("/products", body, expect=409)["code"] == "sku_taken"
    new_business().product("A", packs=[pack], sku="A1")


def test_price_changes_keep_a_history(business):
    item = business.product(price="1000")
    business.patch(f"/packs/{item.pack_id}", {"price": "1200"})
    history = business.get(f"/packs/{item.pack_id}/prices")
    assert [(row["old_price"], row["new_price"]) for row in history] == [
        ("1000.0000", "1200.0000"),
        (None, "1000.0000"),
    ]


def test_amounts_must_be_exact_text(business):
    body = {"name": "A", "variants": [{"packs": [{"name": "piece", "price": 10.5}]}]}
    business.post("/products", body, expect=422)
    body["variants"][0]["packs"][0]["price"] = "-1"
    business.post("/products", body, expect=422)


def test_cashiers_see_but_do_not_change_products(business):
    item = business.product()
    cashier = business.staff("Cashier")
    assert cashier.get("/products")["items"]
    cashier.patch(f"/packs/{item.pack_id}", {"price": "1"}, expect=403)


def test_products_of_another_business_cannot_be_used(business, new_business):
    other = new_business()
    item = other.product()
    business.get(f"/products/{item.id}", expect=404)
    business.patch(f"/packs/{item.pack_id}", {"price": "1"}, expect=404)
    category = other.post("/categories", {"name": "Drinks"})
    body = {
        "name": "A",
        "category_id": category["id"],
        "variants": [{"packs": [{"name": "piece", "price": "1"}]}],
    }
    business.post("/products", body, expect=404)


def test_product_pages_follow_names_without_gaps(business):
    for number in range(7):
        business.product(f"Item {number % 3}")
    seen, cursor = [], None
    while True:
        page = business.get(
            "/products", params={"limit": 2, **({"cursor": cursor} if cursor else {})}
        )
        seen += [item["id"] for item in page["items"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert len(seen) == len(set(seen)) == 7


def test_tax_rates_follow_dates(business):
    today = datetime.now(UTC).date()
    codes = business.get("/tax-codes")
    assert [(code["name"], code["is_default"]) for code in codes] == [("No tax", True)]
    code = business.post(
        "/tax-codes",
        {"name": "VAT", "kind": "taxable", "rate": {"rate": "0.18", "valid_from": "2020-01-01"}},
    )
    assert code["current_rate"] == "0.180000"
    path = f"/tax-codes/{code['id']}/rates"
    later = (today + timedelta(days=30)).isoformat()
    assert business.post(path, {"rate": "0.2", "valid_from": later})["current_rate"] == "0.180000"
    business.post(path, {"rate": "0.2", "valid_from": "2021-01-01"}, expect=422)
    business.patch(f"/tax-codes/{code['id']}", {"is_default": True})
    assert business.product().product["tax_code_id"] == code["id"]
    business.patch(f"/tax-codes/{code['id']}", {"is_active": False}, expect=422)
