"""Runtime configuration read from environment variables.

Production is the default so that a deployment that forgets to set
``ENVIRONMENT`` fails closed: it needs a real ``JWT_SECRET``, never seeds the
public demo accounts and does not allow self-registration unless asked to.
"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass

DEV_ENVIRONMENTS = {"development", "dev", "local"}
MIN_SECRET_LENGTH = 32


class ConfigError(RuntimeError):
    """Raised when the configuration is unsafe or invalid."""


def _bool(value: str | None, default: bool) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int, minimum: int = 1) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer") from exc
    if value < minimum:
        raise ConfigError(f"{name} must be >= {minimum}")
    return value


@dataclass(frozen=True)
class Settings:
    environment: str = "production"
    database_url: str = "postgresql+psycopg://financial:financial@db:5432/financial_ops"
    jwt_secret: str = ""
    token_ttl_hours: int = 8
    cors_origins: tuple[str, ...] = ("http://localhost:3000",)
    seed_demo_data: bool = False
    allow_registration: bool = False
    bootstrap_admin_email: str | None = None
    bootstrap_admin_password: str | None = None
    login_max_attempts: int = 5
    login_window_seconds: int = 900
    password_hash_iterations: int = 600_000
    auto_migrate: bool = False
    enable_docs: bool = False

    @property
    def is_production(self) -> bool:
        return self.environment not in DEV_ENVIRONMENTS

    @classmethod
    def from_env(cls) -> Settings:
        environment = os.getenv("ENVIRONMENT", "production").strip().lower() or "production"
        is_dev = environment in DEV_ENVIRONMENTS

        jwt_secret = os.getenv("JWT_SECRET", "").strip()
        if not jwt_secret:
            if not is_dev:
                raise ConfigError("JWT_SECRET is required when ENVIRONMENT is not development")
            # Random per process: sessions end on restart, but no shared secret lives in the repo.
            jwt_secret = secrets.token_urlsafe(48)
        if not is_dev and len(jwt_secret) < MIN_SECRET_LENGTH:
            raise ConfigError(f"JWT_SECRET must be a random string of at least {MIN_SECRET_LENGTH} characters")

        seed_demo = _bool(os.getenv("SEED_DEMO_DATA"), default=is_dev)
        if seed_demo and not is_dev:
            raise ConfigError(
                "SEED_DEMO_DATA creates accounts with public passwords and is only allowed in development"
            )

        origins = tuple(
            o.strip().rstrip("/") for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",") if o.strip()
        )
        if not is_dev and "*" in origins:
            raise ConfigError("CORS_ORIGINS cannot be '*' in production")

        admin_email = (os.getenv("BOOTSTRAP_ADMIN_EMAIL") or "").strip().lower() or None
        admin_password = os.getenv("BOOTSTRAP_ADMIN_PASSWORD") or None
        if bool(admin_email) != bool(admin_password):
            raise ConfigError("Set both BOOTSTRAP_ADMIN_EMAIL and BOOTSTRAP_ADMIN_PASSWORD, or neither")
        if admin_password and len(admin_password) < 12:
            raise ConfigError("BOOTSTRAP_ADMIN_PASSWORD must be at least 12 characters")

        return cls(
            environment=environment,
            database_url=os.getenv("DATABASE_URL", cls.database_url),
            jwt_secret=jwt_secret,
            token_ttl_hours=_int("TOKEN_TTL_HOURS", 8),
            cors_origins=origins,
            seed_demo_data=seed_demo,
            allow_registration=_bool(os.getenv("ALLOW_REGISTRATION"), default=is_dev),
            bootstrap_admin_email=admin_email,
            bootstrap_admin_password=admin_password,
            login_max_attempts=_int("LOGIN_MAX_ATTEMPTS", 5),
            login_window_seconds=_int("LOGIN_WINDOW_SECONDS", 900),
            password_hash_iterations=_int("PASSWORD_HASH_ITERATIONS", 600_000, minimum=1_000),
            auto_migrate=_bool(os.getenv("AUTO_MIGRATE"), default=is_dev),
            enable_docs=_bool(os.getenv("ENABLE_DOCS"), default=is_dev),
        )
