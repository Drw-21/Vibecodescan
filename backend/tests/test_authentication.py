import uuid
from datetime import UTC, datetime

import pyotp
import pytest

from tests.client import PASSWORD, last_email_token


def email() -> str:
    return f"person-{uuid.uuid4().hex[:12]}@example.com"


def test_register_sign_out_and_sign_in(new_api):
    api, address = new_api(), email()
    me = api.register(address, "Amina Okello")
    assert me["user"]["email"] == address
    assert me["organizations"] == []
    api.request("POST", "/auth/logout", expect=204)
    api.get("/auth/me", expect=401)
    api.log_in(address.upper())
    assert api.get("/auth/me")["user"]["full_name"] == "Amina Okello"


def test_the_same_email_cannot_register_twice(new_api):
    address = email()
    new_api().register(address, "First")
    body = {"email": address.upper(), "full_name": "Second", "password": PASSWORD}
    assert new_api().post("/auth/register", body, expect=409)["code"] == "email_taken"


@pytest.mark.parametrize("password", ["short", "1234567890123", "aaaaaaaaaaaa"])
def test_weak_passwords_are_refused(new_api, password):
    body = {"email": email(), "full_name": "A", "password": password}
    problem = new_api().post("/auth/register", body, expect=422)
    assert problem["details"][0]["field"] == "password"
    assert password not in str(problem)


def test_passwords_and_tokens_are_never_stored_readable(new_api, owner_db):
    api, address = new_api(), email()
    api.register(address, "A")
    stored = owner_db.execute(
        "SELECT u.password_hash, s.token_hash FROM users u JOIN sessions s ON s.user_id = u.id"
        " WHERE u.email = %s",
        [address],
    ).fetchone()
    assert stored[0].startswith("$argon2id$")
    assert stored[1] != api.client.cookies["businessos_session"]


def test_wrong_password_and_unknown_email_look_the_same(new_api):
    address = email()
    new_api().register(address, "A")
    problems = [
        new_api().post("/auth/login", {"email": who, "password": "wrong-password"}, expect=401)
        for who in (address, email())
    ]
    assert problems[0]["title"] == problems[1]["title"]


def test_repeated_wrong_passwords_are_blocked(new_api):
    address = email()
    new_api().register(address, "A")
    api = new_api()
    for _ in range(5):
        api.post("/auth/login", {"email": address, "password": "wrong-password"}, expect=401)
    api.post("/auth/login", {"email": address, "password": PASSWORD}, expect=429)


def test_changes_need_the_csrf_token(new_api):
    api = new_api()
    api.register(email(), "A")
    api.csrf = None
    assert api.post("/organizations", {"name": "X"}, expect=403)["code"] == "csrf_failed"
    api.csrf = "0" * 64
    api.post("/organizations", {"name": "X"}, expect=403)


def test_password_reset_signs_out_every_device_and_works_once(new_api):
    api, address = new_api(), email()
    api.register(address, "A")
    visitor = new_api()
    visitor.post("/auth/password-reset", {"email": address}, expect=202)
    body = {"token": last_email_token(address), "password": "A-brand-new-secret-7"}
    visitor.post("/auth/password-reset/confirm", body, expect=204)
    visitor.post("/auth/password-reset/confirm", body, expect=400)
    api.get("/auth/me", expect=401)
    new_api().log_in(address, "A-brand-new-secret-7")


def test_password_reset_does_not_reveal_unknown_emails(new_api, owner_db):
    address = email()
    new_api().post("/auth/password-reset", {"email": address}, expect=202)
    count = owner_db.execute(
        "SELECT count(*) FROM email_messages WHERE recipient = %s", [address]
    ).fetchone()
    assert count[0] == 0


def test_two_step_sign_in(new_api, owner_db):
    api, address = new_api(), email()
    api.register(address, "A")
    secret = api.post("/auth/two-step/setup", expect=200)["secret"]
    code = pyotp.TOTP(secret).at(datetime.now(UTC))
    api.post("/auth/two-step/enable", {"one_time_code": code}, expect=204)
    stored = owner_db.execute(
        "SELECT totp_secret_encrypted FROM users WHERE email = %s", [address]
    ).fetchone()
    assert secret not in stored[0]

    login = {"email": address, "password": PASSWORD}
    visitor = new_api()
    assert visitor.post("/auth/login", login, expect=401)["code"] == "one_time_code_required"
    # A code works once. The one used to switch this on cannot be replayed to sign in.
    replay = visitor.post("/auth/login", {**login, "one_time_code": code}, expect=401)
    assert replay["code"] == "wrong_one_time_code"
    owner_db.execute("UPDATE users SET totp_last_used_step = 0 WHERE email = %s", [address])
    fresh = pyotp.TOTP(secret).at(datetime.now(UTC))
    visitor.post("/auth/login", {**login, "one_time_code": fresh}, expect=200)


def test_expired_sessions_stop_working(new_api, owner_db):
    api, address = new_api(), email()
    api.register(address, "A")
    owner_db.execute(
        "UPDATE sessions SET expires_at = now() - interval '1 second'"
        " WHERE user_id = (SELECT id FROM users WHERE email = %s)",
        [address],
    )
    api.get("/auth/me", expect=401)
