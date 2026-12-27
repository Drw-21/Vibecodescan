"""Small helpers that use the public API the way the real screens do."""

import uuid
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import httpx
from fastapi.testclient import TestClient

PASSWORD = "Correct-horse-9-battery"


class Api:
    def __init__(self, client: TestClient) -> None:
        self.client = client
        self.csrf: str | None = None
        self.email = ""

    def request(
        self,
        method: str,
        path: str,
        *,
        expect: int | None = None,
        key: str | None = None,
        **kw: Any,
    ) -> httpx.Response:
        headers = kw.pop("headers", {})
        if self.csrf:
            headers.setdefault("X-CSRF-Token", self.csrf)
        if key is not None:
            headers["Idempotency-Key"] = key
        response = self.client.request(method, f"/api/v1{path}", headers=headers, **kw)
        if expect is not None:
            assert response.status_code == expect, f"{method} {path}: {response.text}"
        return response

    def get(self, path: str, expect: int | None = 200, **kw: Any) -> Any:
        return self.request("GET", path, expect=expect, **kw).json()

    def post(self, path: str, body: Any = None, expect: int | None = 201, **kw: Any) -> Any:
        response = self.request("POST", path, json=body or {}, expect=expect, **kw)
        return response.json() if response.content else None

    def register(self, email: str, name: str) -> dict[str, Any]:
        me: dict[str, Any] = self.post(
            "/auth/register", {"email": email, "full_name": name, "password": PASSWORD}
        )
        self.csrf, self.email = me["csrf_token"], email
        return me

    def log_in(self, email: str, password: str = PASSWORD) -> dict[str, Any]:
        me: dict[str, Any] = self.post(
            "/auth/login", {"email": email, "password": password}, expect=200
        )
        self.csrf, self.email = me["csrf_token"], email
        return me


class Business:
    """One organization, with a signed-in owner and helpers to add staff."""

    def __init__(self, api: Api, new_api: Callable[[], Api], organization: dict[str, Any]) -> None:
        self.api = api
        self.new_api = new_api
        self.organization = organization
        self.id: str = organization["id"]
        self.path = f"/organizations/{self.id}"
        self.branch: dict[str, Any] = self.get("/branches")[0]

    @classmethod
    def create(cls, api: Api, new_api: Callable[[], Api], **options: Any) -> "Business":
        organization = api.post("/organizations", {"name": "Test Shop", **options})
        return cls(api, new_api, organization)

    def get(self, path: str, expect: int | None = 200, **kw: Any) -> Any:
        return self.api.get(self.path + path, expect, **kw)

    def post(self, path: str, body: Any = None, expect: int | None = 201, **kw: Any) -> Any:
        kw.setdefault("key", uuid.uuid4().hex)
        return self.api.post(self.path + path, body, expect, **kw)

    def patch(self, path: str, body: Any, expect: int = 200) -> Any:
        return self.api.request("PATCH", self.path + path, json=body, expect=expect).json()

    def role_id(self, name: str) -> str:
        return next(role["id"] for role in self.get("/roles") if role["name"] == name)

    def staff(self, role: str, *, branch_ids: list[str] | None = None) -> "Business":
        """Invite someone, accept as them, and return the business as they see it."""
        email = f"{role.lower()}-{uuid.uuid4().hex[:12]}@example.com"
        access = {"branch_ids": branch_ids} if branch_ids else {"all_branches": True}
        self.post(
            "/invitations",
            {"email": email, "role_id": self.role_id(role), "branch_access": access},
        )
        api = self.new_api()
        me = api.post(
            "/auth/invitation/accept",
            {"token": last_email_token(email), "full_name": f"Test {role}", "password": PASSWORD},
            expect=200,
        )
        api.csrf, api.email = me["csrf_token"], email
        person = Business.__new__(Business)
        person.__dict__.update(self.__dict__, api=api)
        return person

    def set_pin(self, pin: str = "4812") -> str:
        """Set this person's PIN and return their membership ID."""
        self.api.request(
            "PUT", f"{self.path}/me/pin", json={"password": PASSWORD, "pin": pin}, expect=204
        )
        membership_id: str = self.get("/me")["membership_id"]
        return membership_id

    # ---- Products and stock ----

    def product(
        self,
        name: str = "Item",
        price: str = "1000",
        *,
        stock: str | None = None,
        cost: str = "600",
        packs: list[dict[str, Any]] | None = None,
        **options: Any,
    ) -> "Item":
        """Create a product with one variant, and optionally its opening stock."""
        variant = {"packs": packs or [{"name": "piece", "price": price}]}
        for field in ("reorder_level", "reorder_quantity", "sku", "unit"):
            if field in options:
                variant[field] = options.pop(field)
        created = self.post("/products", {"name": name, "variants": [variant], **options})
        item = Item(created)
        if stock is not None:
            self.add_stock(item.variant_id, stock, cost)
        return item

    def add_stock(
        self,
        variant_id: str,
        quantity: str,
        cost: str,
        *,
        batch: str | None = None,
        expiry: str | None = None,
        branch_id: str | None = None,
    ) -> dict[str, Any]:
        line = {
            "variant_id": variant_id,
            "quantity": quantity,
            "unit_cost": cost,
            "batch_number": batch,
            "expiry_date": expiry,
        }
        result: dict[str, Any] = self.post(
            "/stock/adjustments",
            {"branch_id": branch_id or self.branch["id"], "kind": "opening", "lines": [line]},
        )
        return result

    def stock_of(self, variant_id: str, branch_id: str | None = None) -> dict[str, Any]:
        rows = self.get("/stock", params={"branch_id": branch_id or self.branch["id"]})["items"]
        return next(row for row in rows if row["id"] == variant_id)

    def batches_of(self, variant_id: str, branch_id: str | None = None) -> dict[str, str]:
        rows = self.get(
            "/stock/batches",
            params={"branch_id": branch_id or self.branch["id"], "variant_id": variant_id},
        )
        return {row["number"]: row["quantity"] for row in rows}

    def balances(self) -> dict[str, Decimal]:
        """Debits minus credits of every system account with a balance."""
        keys = {account["id"]: account["system_key"] for account in self.get("/accounts")}
        totals: dict[str, Decimal] = {}
        cursor = None
        while True:
            page = self.get("/journal", params={"limit": 200, "cursor": cursor} if cursor else {})
            for line in (line for entry in page["items"] for line in entry["lines"]):
                key = keys[line["account_id"]] or line["account_id"]
                change = Decimal(line["debit"]) - Decimal(line["credit"])
                totals[key] = totals.get(key, Decimal(0)) + change
            cursor = page["next_cursor"]
            if not cursor:
                return {key: value for key, value in totals.items() if value}


class Item:
    def __init__(self, product: dict[str, Any]) -> None:
        self.product = product
        self.id: str = product["id"]
        self.variant: dict[str, Any] = product["variants"][0]
        self.variant_id: str = self.variant["id"]
        self.packs = {pack["name"]: pack["id"] for pack in self.variant["packs"]}
        self.pack_id: str = self.variant["packs"][0]["id"]


def last_email_token(recipient: str) -> str:
    from sqlalchemy import select

    from app.core.db import session_scope
    from app.modules.platform.models import EmailMessage

    with session_scope() as db:
        body = db.scalars(
            select(EmailMessage.body)
            .where(EmailMessage.recipient == recipient)
            .order_by(EmailMessage.id.desc())
        ).first()
    assert body, f"no email for {recipient}"
    return body.split("#token=", 1)[1].split()[0]
