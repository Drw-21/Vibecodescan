"""Request handling shared by every endpoint: IDs, limits, headers, logs and timings."""

import asyncio
import re
import time
import uuid
from collections.abc import Callable, MutableMapping
from typing import Any

import structlog
from prometheus_client import Counter, Histogram
from redis.asyncio import Redis
from redis.exceptions import RedisError
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import get_settings
from app.core.security import token_hash

log = structlog.get_logger("http")

REQUESTS = Histogram(
    "businessos_request_seconds",
    "Time to answer a request",
    ["method", "route", "status"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)
RATE_LIMITER_ERRORS = Counter(
    "businessos_rate_limiter_errors_total", "Requests let through because Redis was unavailable"
)
TURNED_AWAY = Counter("businessos_turned_away_total", "Requests refused after waiting in line")
SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")
SECURITY_HEADERS = {
    b"x-content-type-options": b"nosniff",
    b"x-frame-options": b"DENY",
    b"referrer-policy": b"no-referrer",
    b"content-security-policy": b"default-src 'none'; frame-ancestors 'none'",
    b"cache-control": b"no-store",
}


def _refusal(status: int, code: str, title: str, request_id: str) -> JSONResponse:
    return JSONResponse(
        {
            "type": f"urn:businessos:error:{code}",
            "title": title,
            "status": status,
            "code": code,
            "request_id": request_id,
        },
        status,
        {"Retry-After": "30"} if status in (429, 503) else None,
        media_type="application/problem+json",
    )


class RequestMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = dict(scope["headers"])
        provided = headers.get(b"x-request-id", b"").decode("latin-1")
        request_id = provided if SAFE_REQUEST_ID.match(provided) else uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)
        started = time.perf_counter()
        status = 500

        async def send_with_headers(message: MutableMapping[str, Any]) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                present = {name.lower() for name, _ in message["headers"]}
                extra = [item for item in SECURITY_HEADERS.items() if item[0] not in present]
                message["headers"] = [
                    *message["headers"],
                    *extra,
                    (b"x-request-id", request_id.encode()),
                ]
            await send(message)

        try:
            await self.app(scope, receive, send_with_headers)
        finally:
            seconds = time.perf_counter() - started
            route = getattr(scope.get("route"), "path", "unmatched")
            REQUESTS.labels(scope["method"], route, str(status)).observe(seconds)
            if not scope["path"].startswith("/health"):
                log.info(
                    "request",
                    method=scope["method"],
                    route=route,
                    status=status,
                    milliseconds=round(seconds * 1000, 1),
                )


class BodyLimitMiddleware:
    """Refuses oversized requests, including ones that do not declare their size."""

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        declared = dict(scope["headers"]).get(b"content-length", b"0")
        too_large = _refusal(
            413, "too_large", "This request is too large.", scope["state"]["request_id"]
        )
        if not declared.isdigit() or int(declared) > self.max_bytes:
            await too_large(scope, receive, send)
            return
        received = 0
        chunks: list[Message] = []
        while True:
            message = await receive()
            received += len(message.get("body", b""))
            if received > self.max_bytes:
                await too_large(scope, receive, send)
                return
            chunks.append(message)
            if message["type"] != "http.request" or not message.get("more_body", False):
                break

        async def replay() -> Message:
            return chunks.pop(0) if chunks else await receive()

        await self.app(scope, replay, send)


class AdmissionMiddleware:
    """Lets in only as many requests as there are database connections. The others wait in line.

    Without this a rush can jam a server that has time to spare: every thread waits for a
    connection, while the requests that hold the connections wait for a thread.
    """

    def __init__(self, app: ASGIApp, places: int, max_wait_seconds: float) -> None:
        self.app = app
        self.places = asyncio.Semaphore(places)
        self.max_wait_seconds = max_wait_seconds

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            await self.app(scope, receive, send)
            return
        try:
            async with asyncio.timeout(self.max_wait_seconds):
                await self.places.acquire()
        except TimeoutError:
            TURNED_AWAY.inc()
            title = "The system is very busy. Please try again in a moment."
            busy = _refusal(503, "busy", title, scope["state"]["request_id"])
            await busy(scope, receive, send)
            return
        try:
            await self.app(scope, receive, send)
        finally:
            self.places.release()


class RateLimitMiddleware:
    """Counts requests per minute in Redis. If Redis is down, requests are let through.

    Sign-in has a second limit in PostgreSQL, so an outage never removes that protection.
    """

    def __init__(self, app: ASGIApp, redis_factory: Callable[[], Redis] | None = None) -> None:
        self.app = app
        self._factory = redis_factory or self._default_redis
        self._redis: Redis | None = None

    @staticmethod
    def _default_redis() -> Redis:
        return Redis.from_url(
            get_settings().redis_url, socket_timeout=0.25, socket_connect_timeout=0.25
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            await self.app(scope, receive, send)
            return
        limited = await self._over_limit(scope)
        if limited:
            response = _refusal(
                429,
                "too_many_requests",
                "Too many requests. Wait a moment and try again.",
                scope["state"]["request_id"],
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)

    async def _over_limit(self, scope: Scope) -> bool:
        settings = get_settings()
        is_sign_in = scope["path"].startswith("/api/v1/auth/") and scope["method"] != "GET"
        client = scope["client"][0] if scope.get("client") else "unknown"
        cookie = dict(scope["headers"]).get(b"cookie", b"").decode("latin-1")
        marker = f"{settings.session_cookie_name}="
        if is_sign_in or marker not in cookie:
            who = f"ip:{client}"
        else:
            token = cookie.split(marker, 1)[1].split(";", 1)[0]
            who = f"session:{token_hash(token)[:32]}"
        limit = (
            settings.rate_limit_auth_per_minute if is_sign_in else settings.rate_limit_per_minute
        )
        if limit == 0:
            return False
        kind = "auth" if is_sign_in else "all"
        key = f"rate:{kind}:{who}:{int(time.time() // 60)}"
        try:
            if self._redis is None:
                self._redis = self._factory()
            pipeline = self._redis.pipeline()
            pipeline.incr(key)
            pipeline.expire(key, 90)
            count, _ = await pipeline.execute()
        except (RedisError, OSError):
            RATE_LIMITER_ERRORS.inc()
            return False
        return int(count) > limit
