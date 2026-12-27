"""Breaks one part after another while sales are being made, and checks that no sale is lost.

cd backend && uv run python ../load-tests/drills.py URL DATABASE_URL DATA.json "docker compose ..."

A sale whose answer is lost is sent again with the same key until it is answered, as a till does.
"""

import json
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable
from typing import Any

import httpx
import psycopg

URL, DATABASE, DATA, COMPOSE = sys.argv[1:5]
data = json.load(open(DATA))  # noqa: SIM115
shop = data["shops"][0]
# People of the first business, each with their own sign-in and so their own request limit.
users = data["users"][:: len(data["shops"])]
BASE = f"{URL}/api/v1/organizations/{shop['id']}"
stop = threading.Event()
log: list[tuple[float, int, float]] = []
answered: list[str] = []


def seller(number: int) -> None:
    user = users[number]
    with httpx.Client(verify=False, timeout=10) as client:
        client.cookies.set("businessos_session", user["session"])
        item, price = shop["items"][number]
        body = {
            "shift_id": shop["tills"][number],
            "lines": [{"pack_id": item, "quantity": "1", "unit_price": price}],
            "payments": [{"method": "cash", "amount": price}],
        }
        while not stop.is_set():
            headers = {"X-CSRF-Token": user["csrf"], "Idempotency-Key": uuid.uuid4().hex}
            while True:
                started = time.monotonic()
                try:
                    response = client.post(f"{BASE}/sales", json=body, headers=headers)
                    status = response.status_code
                except httpx.HTTPError:
                    status = 0
                log.append((started, status, time.monotonic() - started))
                if status == 201:
                    answered.append(response.json()["id"])
                    break
                time.sleep(0.5)
            time.sleep(0.3)


def compose(*command: str) -> None:
    subprocess.run([*COMPOSE.split(), *command], check=True, capture_output=True)


def use_up_connections() -> None:
    opened = []
    try:
        for _ in range(200):
            opened.append(psycopg.connect(DATABASE, connect_timeout=2))
    except psycopg.OperationalError:
        pass
    print(f"   ({len(opened)} extra connections held)")
    time.sleep(8)
    for connection in opened:
        connection.close()


def outage(service: str, seconds: float) -> Callable[[], None]:
    def run() -> None:
        compose("stop", "-t", "3", service)
        time.sleep(seconds)
        compose("start", service)

    return run


DRILLS: dict[str, Callable[[], None]] = {
    "Nothing broken": lambda: time.sleep(5),
    "Redis stopped for 8 s": outage("redis", 8),
    "Worker stopped for 8 s": outage("worker", 8),
    "All database connections taken for 8 s": use_up_connections,
    "Database stopped for 8 s": outage("postgres", 8),
    "Database killed": lambda: (compose("kill", "postgres"), compose("start", "postgres"))[0],
    "API killed": lambda: (compose("kill", "api"), compose("start", "api"))[0],
    "API restarted, as in an update": lambda: compose("restart", "api"),
}


def main() -> None:
    threads = [threading.Thread(target=seller, args=(n,)) for n in range(8)]
    for thread in threads:
        thread.start()
    time.sleep(2)
    for name, drill in DRILLS.items():
        begin = time.monotonic()
        print(name, flush=True)
        drill()
        time.sleep(6)
        rows: list[Any] = [row for row in log if row[0] >= begin]
        bad = [row for row in rows if row[1] != 201]
        good = sorted(row[2] for row in rows if row[1] == 201)
        until = max((row[0] + row[2] for row in bad), default=begin) - begin
        slow = good[int(len(good) * 0.95)] * 1000 if good else 0
        codes = sorted({row[1] for row in bad})
        print(
            f"   sales {len(good)}, failed tries {len(bad)} {codes or ''},"
            f" last failure after {until:.0f} s, p95 {slow:.0f} ms",
            flush=True,
        )
    stop.set()
    for thread in threads:
        thread.join()
    with psycopg.connect(DATABASE) as db:
        found = db.execute(
            "SELECT count(*) FROM sales WHERE id = ANY(%s::uuid[])", (answered,)
        ).fetchone()
        assert found
        print(
            f"Sales answered: {len(answered)} ({len(set(answered))} different), stored: {found[0]}"
        )


main()
