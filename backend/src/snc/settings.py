"""Runtime configuration, read from the environment (prefix ``SNC_``) or ``.env``."""

from __future__ import annotations

from functools import lru_cache
from typing import Final, Literal

from pydantic import DirectoryPath, Field, PostgresDsn, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

SESSION_COOKIE: Final = "__Host-snc_session"
IMPERSONATOR_COOKIE: Final = "__Host-snc_impersonator"  # SPEC §4 Impersonation
SESSION_TTL_SECONDS: Final = 30 * 24 * 3600  # SPEC §3 A3: 30-day sliding
INVITE_TTL_SECONDS: Final = 7 * 24 * 3600  # SPEC §3 A1
API_PREFIX: Final = "/api"
# SPEC v0.11 §4 Per-IP limit: one budget shared by the sign-in endpoints.
IP_LIMIT: Final = 60
IP_WINDOW_SECONDS: Final = 15 * 60


class Settings(BaseSettings):
    """Application settings. Secrets are ``SecretStr`` so they never appear in reprs/logs."""

    model_config = SettingsConfigDict(env_prefix="SNC_", env_file=".env", extra="ignore")

    database_url: PostgresDsn = Field(
        description="SQLAlchemy URL, driver must be psycopg (postgresql+psycopg://...).",
    )
    public_base_url: str = Field(
        default="http://localhost:5173",
        description="Absolute origin of the SPA; used to build invite links and OIDC redirects.",
    )
    google_client_id: str = Field(
        default="", description="Empty disables Google sign-in (SPEC §4: its routes answer 404)."
    )
    google_client_secret: SecretStr = SecretStr("")
    smtp_url: SecretStr = Field(
        description=(
            "smtp(s)://user:pass@host[:port][?tls=off]; TLS policy in snc.mail.smtp. "
            "Required: there is no log-the-code fallback, so OTPs can never leak into logs."
        ),
    )
    mail_from: str = Field(description="From header, e.g. 'SNC <no-reply@example.com>'.")
    smtp_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    smtp_attempts: int = Field(default=2, ge=1, le=5)
    client_ip_header: Literal["", "fly-client-ip"] = Field(
        default="",
        description="Header holding the client IP (SPEC §4 Per-IP limit); empty = TCP peer.",
    )
    spa_dir: DirectoryPath | None = Field(
        default=None,
        description="SvelteKit adapter-static build to serve at / (SPEC §7); unset = API only.",
    )
    debug: bool = False


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Process-wide settings singleton (override via FastAPI dependency_overrides in tests)."""
    return Settings()  # pyright: ignore[reportCallIssue]  # fields are populated from env
