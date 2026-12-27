"""Password hashing, random tokens and encryption of small secrets."""

import base64
import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.fernet import Fernet

from app.core.config import get_settings

_hasher = PasswordHasher()
# Used when an account does not exist, so response time does not reveal which emails are registered.
_DUMMY_HASH = _hasher.hash("no-such-account")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    """Only this hash is stored, so a leaked database cannot be used to sign in."""
    return hashlib.sha256(token.encode()).hexdigest()


def _derived_key(purpose: str) -> bytes:
    secret = get_settings().secret_key.get_secret_value().encode()
    return hmac.new(secret, purpose.encode(), hashlib.sha256).digest()


def csrf_token(session_token: str) -> str:
    return hmac.new(_derived_key("csrf"), session_token.encode(), hashlib.sha256).hexdigest()


def csrf_matches(session_token: str, provided: str | None) -> bool:
    return provided is not None and hmac.compare_digest(csrf_token(session_token), provided)


def encrypt(value: str) -> str:
    return (
        Fernet(base64.urlsafe_b64encode(_derived_key("encrypt"))).encrypt(value.encode()).decode()
    )


def decrypt(value: str) -> str:
    return (
        Fernet(base64.urlsafe_b64encode(_derived_key("encrypt"))).decrypt(value.encode()).decode()
    )
