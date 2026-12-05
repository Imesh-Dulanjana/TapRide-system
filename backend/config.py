"""Application settings loaded from environment variables (Issue #18).

Credentials are read from the environment (or a git-ignored ``backend/.env``)
and are never hard-coded. ``DATABASE_URL`` takes precedence over the individual
``DB_*`` variables so the same code works with managed PostgreSQL providers.

Secrets (JWT, QR signing, PII encryption, Stripe, Brevo) have no usable
defaults: the API refuses to start in ``production`` without them and, in
``development``, generates throw-away values with a loud warning so a fresh
checkout can still be explored locally.
"""

from __future__ import annotations

import base64
import logging
import secrets
from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url

ENV_FILE = Path(__file__).with_name(".env")

logger = logging.getLogger("tapride.config")


class DatabaseConfigError(RuntimeError):
    """Raised when the PostgreSQL connection is not configured."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "TapRide API"
    # "development" | "test" | "production"
    app_env: str = "development"

    # Either a full SQLAlchemy URL, or the individual connection parts below.
    database_url: SecretStr | None = None
    db_host: str | None = None
    db_port: int = 5432
    db_name: str | None = None
    db_user: str | None = None
    db_password: SecretStr | None = None
    db_sslmode: str | None = None

    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_pool_timeout: int = 30
    db_pool_recycle: int = 1800
    db_connect_timeout: int = 5
    db_echo: bool = False

    # --- Security -----------------------------------------------------------
    jwt_secret: SecretStr | None = None
    jwt_algorithm: str = "HS256"
    # FR-2 / SRS 4.1.4: 24 h for passengers, 8 h for crew, owners and admins.
    jwt_passenger_hours: int = 24
    jwt_staff_hours: int = 8
    # HMAC key for bus Entry/Exit QR codes and passenger wallet QR codes.
    qr_secret: SecretStr | None = None
    # 32-byte key, base64 encoded, for AES-256-GCM encryption of NIC / mobile.
    pii_encryption_key: SecretStr | None = None
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # --- OTP (FR-1) ---------------------------------------------------------
    otp_ttl_seconds: int = 300
    otp_max_attempts: int = 5
    # The SRS does not name an SMS provider. In development the OTP is written
    # to the server log and, when this flag is true, echoed in the API
    # response so the flow can be demonstrated. Never enable in production.
    otp_dev_echo: bool = False

    # --- Stripe (FR-4, sandbox/test mode only) ------------------------------
    stripe_secret_key: SecretStr | None = None
    stripe_webhook_secret: SecretStr | None = None
    stripe_api_base: str = "https://api.stripe.com"
    stripe_currency: str = "lkr"
    # Stripe's minimum charge is about USD 0.50, so keep the floor above that.
    topup_min_amount: int = 200
    topup_max_amount: int = 50000
    # Where Stripe Checkout sends the passenger back to.
    frontend_base_url: str = "http://localhost:5173"

    # --- Brevo (FR-34, FR-35) -----------------------------------------------
    brevo_api_key: SecretStr | None = None
    brevo_api_base: str = "https://api.brevo.com"
    email_sender_address: str | None = None
    email_sender_name: str = "TapRide"

    # --- Settlement payouts (TAP-98) ----------------------------------------
    payout_webhook_secret: SecretStr | None = None

    # --- Background maintenance ---------------------------------------------
    maintenance_interval_seconds: int = 600

    @field_validator("db_pool_size", "db_pool_timeout", "db_pool_recycle", "db_connect_timeout")
    @classmethod
    def _positive(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("Pool settings must be greater than zero.")
        return value

    @field_validator("db_max_overflow")
    @classmethod
    def _non_negative(cls, value: int) -> int:
        if value < 0:
            raise ValueError("DB_MAX_OVERFLOW cannot be negative.")
        return value

    @field_validator("app_env")
    @classmethod
    def _env(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in {"development", "test", "production"}:
            raise ValueError("APP_ENV must be development, test or production.")
        return value

    # ------------------------------------------------------------------ helpers

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def is_configured(self) -> bool:
        if self.database_url is not None:
            return bool(self.database_url.get_secret_value().strip())
        return all((self.db_host, self.db_name, self.db_user))

    @property
    def stripe_configured(self) -> bool:
        return bool(self.stripe_secret_key and self.stripe_secret_key.get_secret_value().strip())

    @property
    def brevo_configured(self) -> bool:
        return bool(
            self.brevo_api_key
            and self.brevo_api_key.get_secret_value().strip()
            and self.email_sender_address
        )

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def sqlalchemy_url(self) -> URL:
        """Build the SQLAlchemy URL without exposing secrets in errors."""
        if self.database_url is not None:
            raw = self.database_url.get_secret_value().strip()
            if not raw:
                raise DatabaseConfigError("DATABASE_URL is set but empty.")
            return _parse_url(raw)

        if not self.is_configured:
            raise DatabaseConfigError(
                "PostgreSQL is not configured. Set DATABASE_URL or DB_HOST, "
                "DB_NAME and DB_USER in the environment (see backend/.env.example)."
            )

        query = {"sslmode": self.db_sslmode} if self.db_sslmode else {}
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.db_user,
            password=self.db_password.get_secret_value() if self.db_password else None,
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
            query=query,
        )

    def safe_target(self) -> str:
        """Human-readable connection target that never contains credentials."""
        if self.database_url is not None:
            try:
                url = _parse_url(self.database_url.get_secret_value())
            except DatabaseConfigError:
                return "DATABASE_URL (invalid)"
            return f"{url.host or '?'}:{url.port or 5432}/{url.database or '?'}"
        return f"{self.db_host or '?'}:{self.db_port}/{self.db_name or '?'}"

    # Secrets -----------------------------------------------------------------

    def _secret_or_dev(self, name: str, value: SecretStr | None, generator) -> str:
        if value is not None and value.get_secret_value().strip():
            return value.get_secret_value().strip()
        if self.is_production:
            raise RuntimeError(f"{name.upper()} must be set in production.")
        cached = _DEV_SECRETS.get(name)
        if cached is None:
            cached = generator()
            _DEV_SECRETS[name] = cached
            logger.warning(
                "%s is not set; using a random value for this process only. "
                "Sessions and QR codes will not survive a restart. Set it in backend/.env.",
                name.upper(),
            )
        return cached

    def jwt_key(self) -> str:
        return self._secret_or_dev("jwt_secret", self.jwt_secret, lambda: secrets.token_urlsafe(48))

    def qr_key(self) -> bytes:
        return self._secret_or_dev(
            "qr_secret", self.qr_secret, lambda: secrets.token_urlsafe(48)
        ).encode("utf-8")

    def pii_key(self) -> bytes:
        raw = self._secret_or_dev(
            "pii_encryption_key",
            self.pii_encryption_key,
            lambda: base64.b64encode(secrets.token_bytes(32)).decode("ascii"),
        )
        try:
            key = base64.b64decode(raw, validate=True)
        except ValueError as exc:
            raise RuntimeError("PII_ENCRYPTION_KEY must be base64 encoded.") from exc
        if len(key) != 32:
            raise RuntimeError("PII_ENCRYPTION_KEY must decode to exactly 32 bytes (AES-256).")
        return key


_DEV_SECRETS: dict[str, str] = {}


def _parse_url(raw: str) -> URL:
    try:
        url = make_url(raw)
    except Exception as exc:  # noqa: BLE001 - SQLAlchemy raises several types
        raise DatabaseConfigError("DATABASE_URL is not a valid database URL.") from exc

    if url.drivername in ("postgres", "postgresql"):
        url = url.set(drivername="postgresql+psycopg")
    elif url.drivername == "postgresql+psycopg2":
        url = url.set(drivername="postgresql+psycopg")
    elif url.drivername != "postgresql+psycopg":
        raise DatabaseConfigError(
            "DATABASE_URL must use PostgreSQL (postgresql:// or postgresql+psycopg://)."
        )
    return url


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
