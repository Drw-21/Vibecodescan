"""Small helpers that use the public API the way the real screens do."""

import uuid
from collections.abc import Callable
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
