import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from typing import Any

import httpx
import pytest
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select

from app.background import outbox
from app.core.config import Settings, get_settings
from app.core.db import session_scope
from app.core.ids import new_id
from app.core.money import Money, round_money
from app.modules.platform.models import EmailMessage, OutboxEvent


def test_ids_are_version_7_and_keep_their_order():
    before = time.time_ns() // 1_000_000
    ids = [new_id() for _ in range(20_000)]
    assert ids == sorted(ids)
    assert len(set(ids)) == len(ids)
    assert all((item.version, item.variant) == (7, uuid.RFC_4122) for item in ids)
    assert before <= ids[0].int >> 80 <= ids[-1].int >> 80 <= time.time_ns() // 1_000_000 + 1


def test_money_is_exact():
    assert round_money(Decimal("1000.5"), "UGX") == Decimal("1001")
    assert round_money(Decimal("10.005"), "USD") == Decimal("10.01")
    money = TypeAdapter(Money)
    assert money.validate_python("0.1") + money.validate_python("0.2") == Decimal("0.3")
    for wrong in (0.1, "NaN", "Infinity", "1.23456"):
        with pytest.raises(ValidationError):
            money.validate_python(wrong)


def test_production_refuses_unsafe_settings():
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(environment="production")
    with pytest.raises(ValidationError, match="COOKIE_SECURE"):
        Settings(environment="production", secret_key="x" * 40, session_cookie_secure=False)


def test_health_and_headers(new_api):
    client = new_api().client
    assert client.get("/health/live").json() == {"status": "ok"}
    assert client.get("/health/ready").json()["database"] == "ok"
    response = client.get("/api/v1/auth/me", headers={"X-Request-ID": "test-request-1"})
    assert response.headers["x-request-id"] == "test-request-1"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.json()["request_id"] == "test-request-1"
    assert "businessos_request_seconds" in client.get("/metrics").text


def test_oversized_requests_are_refused(new_api):
    api = new_api()
    response = api.client.post("/api/v1/auth/login", content=b"x" * (6 * 1024 * 1024))
    assert response.status_code == 413


def test_failed_background_work_is_retried_and_does_not_block_the_rest(business):
    organization_id = uuid.UUID(business.id)
    seen: list[str] = []

    @outbox.handles("test.topic")
    def handler(db, organization, payload):
        if payload["name"] == "bad":
            raise RuntimeError("boom")
        seen.append(payload["name"])

    with session_scope(organization_id) as db:
        db.add_all(
            OutboxEvent(organization_id=organization_id, topic="test.topic", payload={"name": name})
            for name in ("one", "bad", "two")
        )
    assert organization_id in outbox.pending_organizations()
    outbox.deliver_events(organization_id)
    assert seen == ["one", "two"]
    with session_scope(organization_id) as db:
        bad = db.scalars(select(OutboxEvent).where(OutboxEvent.status == "pending")).one()
        assert bad.attempts == 1
        assert "boom" in (bad.last_error or "")
        bad.attempts = outbox.MAX_ATTEMPTS - 1
        bad.next_attempt_at = bad.created_at
    outbox.deliver_events(organization_id)
    with session_scope(organization_id) as db:
        assert db.scalar(select(OutboxEvent.status).where(OutboxEvent.id == bad.id)) == "failed"


@pytest.mark.concurrency
def test_two_workers_never_deliver_the_same_event(business):
    organization_id = uuid.UUID(business.id)
    seen: list[int] = []

    @outbox.handles("test.parallel")
    def handler(db, organization, payload):
        seen.append(payload["n"])

    with session_scope(organization_id) as db:
        db.add_all(
            OutboxEvent(organization_id=organization_id, topic="test.parallel", payload={"n": n})
            for n in range(120)
        )
    with ThreadPoolExecutor(4) as pool:
        for _ in range(3):
            list(pool.map(outbox.deliver_events, [organization_id] * 4))
    assert sorted(seen) == list(range(120))


def test_email_bodies_are_erased_after_sending(new_api):
    recipient = f"mail-{uuid.uuid4().hex[:10]}@example.com"
    new_api().register(recipient, "A")
    new_api().post("/auth/password-reset", {"email": recipient}, expect=202)
    outbox.send_emails()
    with session_scope() as db:
        message = db.scalars(select(EmailMessage).where(EmailMessage.recipient == recipient)).one()
        assert (message.status, message.body) == ("sent", "")


def test_retry_delays_grow_but_stay_limited():
    assert outbox.next_delay(1).total_seconds() <= 2
    assert 1800 <= outbox.next_delay(30).total_seconds() <= 3600


def test_sign_in_attempts_are_rate_limited_and_redis_failure_lets_people_in(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from redis.asyncio import Redis

    from app.core.config import get_settings
    from app.middleware.http import RateLimitMiddleware, RequestMiddleware

    def build(factory=None) -> FastAPI:
        application = FastAPI()
        application.post("/api/v1/auth/login")(lambda: "ok")
        application.add_middleware(RateLimitMiddleware, redis_factory=factory)
        application.add_middleware(RequestMiddleware)
        return application

    monkeypatch.setattr(get_settings(), "rate_limit_auth_per_minute", 3)
    address = (uuid.uuid4().hex, 1)
    with TestClient(build(), client=address) as client:
        statuses = [client.post("/api/v1/auth/login").status_code for _ in range(8)]
    assert statuses[:3] == [200, 200, 200]
    assert 429 in statuses

    broken = build(lambda: Redis.from_url("redis://localhost:1/0", socket_connect_timeout=0.2))
    with TestClient(broken, client=address) as client:
        assert {client.post("/api/v1/auth/login").status_code for _ in range(5)} == {200}


def test_a_rush_does_not_jam_the_server(owner_db):
    """Found by a load test: threads and connections waited for each other for ever."""
    import asyncio

    from fastapi import Depends, FastAPI
    from sqlalchemy import text

    from app.core.db import request_session
    from app.middleware.http import AdmissionMiddleware, RequestMiddleware

    def busy(db: Any = Depends(request_session)) -> str:
        db.execute(text("SELECT pg_sleep(0.02)"))
        return "ok"

    def build(places: int, wait: float) -> FastAPI:
        application = FastAPI()
        application.get("/api/v1/busy")(busy)
        application.add_middleware(AdmissionMiddleware, places=places, max_wait_seconds=wait)
        application.add_middleware(RequestMiddleware)
        return application

    async def rush(application: FastAPI, people: int) -> list[int]:
        transport = httpx.ASGITransport(application)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            answers = await asyncio.gather(
                *(client.get("/api/v1/busy") for _ in range(people)), return_exceptions=True
            )
        return [getattr(answer, "status_code", 500) for answer in answers]

    places = get_settings().database_pool_size
    assert set(asyncio.run(rush(build(places, 20), 300))) == {200}
    # Nobody waits for ever: those who cannot be served soon are told so.
    assert set(asyncio.run(rush(build(1, 0.1), 30))) == {200, 503}
