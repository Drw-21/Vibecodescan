import uuid
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.modules.authentication.models import LoginAttempt, PasswordReset, User, UserSession


def user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email))


def session_with_user(
    db: Session, token_hash: str, now: datetime
) -> tuple[UserSession, User] | None:
    row = db.execute(
        select(UserSession, User)
        .join(User, User.id == UserSession.user_id)
        .where(UserSession.token_hash == token_hash, UserSession.expires_at > now, User.is_active)
    ).first()
    return (row[0], row[1]) if row else None


def delete_sessions(db: Session, user_id: uuid.UUID, *, keep: uuid.UUID | None = None) -> None:
    statement = delete(UserSession).where(UserSession.user_id == user_id)
    if keep:
        statement = statement.where(UserSession.id != keep)
    db.execute(statement)


def recent_failures(
    db: Session, email_hash: str, since: datetime, ip_address: str | None = None
) -> int:
    query = select(func.count()).where(
        LoginAttempt.email_hash == email_hash,
        LoginAttempt.created_at >= since,
        LoginAttempt.succeeded.is_(False),
    )
    if ip_address:
        query = query.where(LoginAttempt.ip_address == ip_address)
    return db.scalar(query) or 0


def open_password_reset(db: Session, token_hash: str, now: datetime) -> PasswordReset | None:
    return db.scalar(
        select(PasswordReset)
        .where(
            PasswordReset.token_hash == token_hash,
            PasswordReset.used_at.is_(None),
            PasswordReset.expires_at > now,
        )
        .with_for_update()
    )


def delete_expired(db: Session, now: datetime) -> None:
    db.execute(delete(UserSession).where(UserSession.expires_at <= now))
    db.execute(delete(PasswordReset).where(PasswordReset.expires_at <= now))
    db.execute(delete(LoginAttempt).where(LoginAttempt.created_at < now - timedelta(days=30)))
