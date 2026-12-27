"""All adjustable settings, read from environment variables. No secrets live in code."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

INSECURE_DEVELOPMENT_SECRET = "development-only-secret-change-me-please"  # noqa: S105


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="BUSINESSOS_", env_file=".env", env_ignore_empty=True, extra="ignore"
    )

    environment: Literal["development", "test", "staging", "production"] = "development"
    log_level: str = "INFO"

    # The application connects with a restricted account; migrations use the owner account.
    database_url: SecretStr = SecretStr(
        "postgresql+psycopg://businessos_app:app@localhost:5432/businessos"
    )
    migration_database_url: SecretStr | None = None
    # Also how many requests each API process works on at once. The extra connections are for
    # requests that briefly need a second one, such as failed sign-ins.
    database_pool_size: int = Field(default=15, ge=1)
    database_max_overflow: int = Field(default=5, ge=0)
    # How long a request may wait for its turn before the answer is "busy".
    busy_wait_seconds: float = 8
    database_pool_timeout_seconds: int = 5
    database_statement_timeout_ms: int = 15_000
    database_lock_timeout_ms: int = 5_000

    redis_url: str = "redis://localhost:6379/0"

    secret_key: SecretStr = SecretStr(INSECURE_DEVELOPMENT_SECRET)
    session_idle_hours: int = 12
    session_absolute_days: int = 30
    session_cookie_name: str = "businessos_session"
    session_cookie_secure: bool = True
    password_reset_minutes: int = 30
    invitation_days: int = 7
    login_window_minutes: int = 15
    login_max_failures_per_client: int = 5
    login_max_failures_per_account: int = 20

    # Requests per minute for one session or address. Zero switches a limit off.
    rate_limit_per_minute: int = Field(default=600, ge=0)
    rate_limit_auth_per_minute: int = Field(default=30, ge=0)
    max_request_bytes: int = 5 * 1024 * 1024

    public_app_url: str = "http://localhost:3000"

    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    email_from: str = "BusinessOS <no-reply@localhost>"

    # The AI business analyst. It stays off until both are set.
    anthropic_api_key: SecretStr | None = None
    analyst_model: str | None = None
    # Questions a business may ask in 24 hours, as each one costs money.
    analyst_daily_questions: int = Field(default=50, ge=0)

    @model_validator(mode="after")
    def refuse_unsafe_production_settings(self) -> "Settings":
        if self.environment in {"staging", "production"}:
            secret = self.secret_key.get_secret_value()
            if secret == INSECURE_DEVELOPMENT_SECRET or len(secret) < 32:
                raise ValueError("BUSINESSOS_SECRET_KEY must be a private value of 32+ characters")
            if not self.session_cookie_secure:
                raise ValueError("BUSINESSOS_SESSION_COOKIE_SECURE must stay true")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
