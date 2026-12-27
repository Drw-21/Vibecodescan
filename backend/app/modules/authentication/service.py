import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pyotp
from sqlalchemy.orm import Session

from app.core import security
from app.core.config import get_settings
from app.core.db import session_scope
from app.core.errors import AppError, Conflict, NotAuthenticated, TooManyRequests
from app.modules.authentication import repository
from app.modules.authentication.models import LoginAttempt, PasswordReset, User, UserSession
from app.modules.authentication.schemas import (
    LoginInput,
    PasswordChange,
    PasswordResetConfirm,
    RegisterInput,
    TwoStepSetup,
)
from app.modules.platform.service import queue_email

SEEN_UPDATE_INTERVAL = timedelta(minutes=5)


@dataclass(frozen=True)
class Client:
    ip_address: str
    user_agent: str | None


def register(db: Session, data: RegisterInput, client: Client) -> tuple[User, str]:
    if repository.user_by_email(db, data.email):
        raise Conflict("An account with this email already exists.", code="email_taken")
    user = User(
        email=data.email,
        full_name=data.full_name,
        password_hash=security.hash_password(data.password.get_secret_value()),
        totp_enabled=False,
    )
    db.add(user)
    db.flush()
    return user, start_session(db, user, client)


def start_session(db: Session, user: User, client: Client) -> str:
    token = security.new_token()
    now = datetime.now(UTC)
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=security.token_hash(token),
            expires_at=now + timedelta(hours=get_settings().session_idle_hours),
            last_seen_at=now,
            ip_address=client.ip_address,
            user_agent=(client.user_agent or "")[:300] or None,
        )
    )
    return token


def log_in(db: Session, data: LoginInput, client: Client) -> tuple[User, str]:
    settings = get_settings()
    email_hash = security.token_hash(data.email)
    since = datetime.now(UTC) - timedelta(minutes=settings.login_window_minutes)
    if (
        repository.recent_failures(db, email_hash, since, client.ip_address)
        >= settings.login_max_failures_per_client
        or repository.recent_failures(db, email_hash, since)
        >= settings.login_max_failures_per_account
    ):
        raise TooManyRequests(
            f"Too many failed attempts. Wait {settings.login_window_minutes} minutes and try again."
        )

    user = repository.user_by_email(db, data.email)
    password_ok = security.verify_password(
        data.password.get_secret_value(), user.password_hash if user else None
    )
    if not user or not password_ok or not user.is_active:
        _record_failure(email_hash, client)
        raise NotAuthenticated("The email or password is not correct.", code="wrong_credentials")
    if user.totp_enabled:
        if data.one_time_code is None:
            raise NotAuthenticated(
                "Enter the 6-digit code from your authenticator app.", code="one_time_code_required"
            )
        if not _accept_one_time_code(user, data.one_time_code):
            _record_failure(email_hash, client)
            raise NotAuthenticated("That code is not correct.", code="wrong_one_time_code")
    db.add(LoginAttempt(email_hash=email_hash, ip_address=client.ip_address, succeeded=True))
    return user, start_session(db, user, client)


def _record_failure(email_hash: str, client: Client) -> None:
    # Saved separately, because the sign-in transaction is about to be rolled back.
    with session_scope() as db:
        db.add(LoginAttempt(email_hash=email_hash, ip_address=client.ip_address, succeeded=False))


def _accept_one_time_code(user: User, code: str) -> bool:
    """Accept the current or previous code, and never the same code twice."""
    if not user.totp_secret_encrypted:
        return False
    generator = pyotp.TOTP(security.decrypt(user.totp_secret_encrypted))
    current_step = int(datetime.now(UTC).timestamp()) // 30
    for step in (current_step, current_step - 1):
        is_match = pyotp.utils.strings_equal(generator.at(step * 30), code)
        if is_match and step > (user.totp_last_used_step or 0):
            user.totp_last_used_step = step
            return True
    return False


def resolve_session(db: Session, token: str) -> tuple[UserSession, User] | None:
    now = datetime.now(UTC)
    found = repository.session_with_user(db, security.token_hash(token), now)
    if not found:
        return None
    session, user = found
    settings = get_settings()
    if session.created_at < now - timedelta(days=settings.session_absolute_days):
        return None
    if now - session.last_seen_at > SEEN_UPDATE_INTERVAL:
        session.last_seen_at = now
        session.expires_at = now + timedelta(hours=settings.session_idle_hours)
    return session, user


def request_password_reset(db: Session, email: str) -> None:
    """Always looks the same to the caller, so it does not reveal who has an account."""
    user = repository.user_by_email(db, email)
    if not user or not user.is_active:
        return
    settings = get_settings()
    token = security.new_token()
    db.add(
        PasswordReset(
            user_id=user.id,
            token_hash=security.token_hash(token),
            expires_at=datetime.now(UTC) + timedelta(minutes=settings.password_reset_minutes),
        )
    )
    link = f"{settings.public_app_url}/reset-password#token={token}"
    queue_email(
        db,
        user.email,
        "Reset your BusinessOS password",
        f"Hello {user.full_name},\n\nUse this link within {settings.password_reset_minutes} "
        f"minutes to choose a new password:\n{link}\n\n"
        "If you did not ask for this, you can ignore this email.",
    )


def confirm_password_reset(db: Session, data: PasswordResetConfirm) -> None:
    now = datetime.now(UTC)
    reset = repository.open_password_reset(db, security.token_hash(data.token), now)
    user = db.get(User, reset.user_id) if reset else None
    if not reset or not user:
        raise AppError("This link has expired or was already used.", code="invalid_reset_link")
    reset.used_at = now
    user.password_hash = security.hash_password(data.password.get_secret_value())
    repository.delete_sessions(db, user.id)


def change_password(db: Session, user: User, session_id: uuid.UUID, data: PasswordChange) -> None:
    if not security.verify_password(data.current_password.get_secret_value(), user.password_hash):
        raise AppError("Your current password is not correct.", code="wrong_password")
    user.password_hash = security.hash_password(data.new_password.get_secret_value())
    repository.delete_sessions(db, user.id, keep=session_id)


def begin_two_step(user: User) -> TwoStepSetup:
    if user.totp_enabled:
        raise Conflict("Two-step sign-in is already on.", code="already_enabled")
    secret = pyotp.random_base32()
    user.totp_secret_encrypted = security.encrypt(secret)
    uri = pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name="BusinessOS")
    return TwoStepSetup(secret=secret, uri=uri)


def enable_two_step(user: User, code: str) -> None:
    if not _accept_one_time_code(user, code):
        raise AppError("That code is not correct. Check your phone's clock.", code="wrong_code")
    user.totp_enabled = True


def disable_two_step(user: User, password: str) -> None:
    if not security.verify_password(password, user.password_hash):
        raise AppError("Your password is not correct.", code="wrong_password")
    user.totp_enabled = False
    user.totp_secret_encrypted = None
