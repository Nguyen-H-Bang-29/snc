"""Runtime configuration, read from the environment (prefix ``SNC_``) or ``.env``."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Final, Literal, Self

from pydantic import DirectoryPath, Field, PostgresDsn, SecretStr, model_validator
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
    reminder_daily_cap: int = Field(
        default=50,
        ge=0,
        description=(
            "Bill reminder emails per rolling 24 h for the whole deployment (SPEC v0.20 §4); "
            "keeps the relay quota for login codes. 0 turns reminders off."
        ),
    )
    client_ip_header: Literal["", "fly-client-ip"] = Field(
        default="",
        description="Header holding the client IP (SPEC §4 Per-IP limit); empty = TCP peer.",
    )
    spa_dir: DirectoryPath | None = Field(
        default=None,
        description="SvelteKit adapter-static build to serve at / (SPEC §7); unset = API only.",
    )
    # Media storage (SPEC v0.16 §4 Media storage). "s3" = S3-compatible bucket (R2); "local" = a
    # directory the API serves at /media (dev). Unset: "s3" if a bucket is configured, "local" only
    # with SNC_DEBUG, otherwise startup fails, so a lost secret can't silently put prod images on
    # the container's ephemeral disk.
    media_backend: Literal["local", "s3"] | None = None
    media_bucket: str = ""
    media_s3_endpoint: str = Field(
        default="", description="https://<account>.r2.cloudflarestorage.com"
    )
    media_s3_key_id: str = ""
    media_s3_secret: SecretStr = SecretStr("")
    media_public_url: str = Field(
        default="",
        description="Public origin of the media, e.g. https://img.snc.sarl (S3: required).",
    )
    media_dir: Path = Field(default=Path("var/media"), description="Local store (no bucket).")
    cf_zone_id: str = Field(default="", description="Set → purge replaced media from Cloudflare.")
    cf_purge_token: SecretStr = SecretStr("")
    debug: bool = False

    @model_validator(mode="after")
    def _media_complete(self) -> Self:
        s3_fields = {
            "SNC_MEDIA_BUCKET": self.media_bucket,
            "SNC_MEDIA_S3_ENDPOINT": self.media_s3_endpoint,
            "SNC_MEDIA_S3_KEY_ID": self.media_s3_key_id,
            "SNC_MEDIA_S3_SECRET": self.media_s3_secret.get_secret_value(),
        }
        if self.media_backend is None:
            if self.media_bucket:
                self.media_backend = "s3"
            elif self.debug:
                self.media_backend = "local"
            else:
                raise ValueError("set SNC_MEDIA_BACKEND (s3 in production; local needs intent)")
        if self.media_backend == "s3":
            missing = [k for k, v in s3_fields.items() if not v]
            if not self.media_public_url:
                missing.append("SNC_MEDIA_PUBLIC_URL")
            if missing:
                raise ValueError(f"SNC_MEDIA_BACKEND=s3 needs {missing}")
        elif any(s3_fields.values()):
            raise ValueError("S3 media settings are set but SNC_MEDIA_BACKEND=local")
        if self.media_public_url and not self.media_public_url.startswith(("https://", "http://")):
            raise ValueError("SNC_MEDIA_PUBLIC_URL must be an absolute http(s) URL")
        if bool(self.cf_zone_id) != bool(self.cf_purge_token.get_secret_value()):
            raise ValueError("SNC_CF_ZONE_ID and SNC_CF_PURGE_TOKEN go together")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Process-wide settings singleton (override via FastAPI dependency_overrides in tests)."""
    return Settings()  # pyright: ignore[reportCallIssue]  # fields are populated from env
