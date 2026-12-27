"""Application settings (12-factor, read from environment / backend/.env).

Secrets are server-side only. Nothing here is ever exposed to the Vite bundle.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_DIR = BACKEND_DIR.parent
_ALLOWED_JWT_ALGS = {"HS256", "HS384", "HS512"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    app_name: str = "Twiggy Genie"
    app_env: str = "development"  # development | test | production
    debug: bool = False

    # Database: PostgreSQL (psycopg 3) for production, SQLite for isolated dev/test.
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'twiggy_dev.db').as_posix()}"

    jwt_secret: str = Field(default="", repr=False)
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24
    jwt_issuer: str = "twiggy-genie"

    gemini_api_key: str = Field(default="", repr=False)
    gemini_model: str = "gemini-2.5-flash"
    gemini_timeout_seconds: float = 20.0
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dimensions: int = 384

    frontend_url: str = "http://127.0.0.1:8000"
    api_url: str = "http://127.0.0.1:8000"
    extra_cors_origins: str = ""

    dataset_dir: str = str(REPO_DIR / "dataset")
    frontend_dist: str = str(REPO_DIR / "frontend" / "dist")

    # Commerce knobs
    default_delivery_speed_kmph: float = 20.0
    delivery_fee_inr: int = 30
    confirmation_ttl_minutes: int = 5
    high_value_threshold_inr: int = 2000
    max_item_quantity: int = 10
    max_cart_units: int = 50

    # Simulator (seconds spent in each state before moving on)
    simulator_enabled: bool = True
    simulator_tick_seconds: float = 2.0
    stage_seconds_placed: float = 20
    stage_seconds_accepted: float = 30
    stage_seconds_preparing: float = 60
    stage_seconds_out_for_delivery: float = 60
    cancel_window_statuses: str = "PLACED,ACCEPTED"

    # Agent
    agent_max_tool_calls: int = 8
    agent_tool_timeout_seconds: float = 20.0

    # Abuse protection
    rate_limit_enabled: bool = True
    rate_limit_per_minute: int = 240
    rate_limit_auth_per_minute: int = 30
    rate_limit_eval_token_per_minute: int = 120

    @field_validator("jwt_algorithm")
    @classmethod
    def _alg(cls, v: str) -> str:
        if v not in _ALLOWED_JWT_ALGS:
            raise ValueError(f"JWT_ALGORITHM must be one of {sorted(_ALLOWED_JWT_ALGS)}")
        return v

    @model_validator(mode="after")
    def _secret(self) -> "Settings":
        if self.app_env == "production" and len(self.jwt_secret) < 32:
            raise ValueError("JWT_SECRET must be set (>=32 chars) in production")
        if not self.jwt_secret:
            # Development-only fallback: ephemeral secret, tokens die on restart.
            import secrets

            object.__setattr__(self, "jwt_secret", secrets.token_urlsafe(48))
        elif len(self.jwt_secret) < 16:
            raise ValueError("JWT_SECRET is too short")
        return self

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def sqlalchemy_url(self) -> str:
        """Normalise postgres URLs to the psycopg 3 driver."""
        url = self.database_url
        for prefix in ("postgresql://", "postgres://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix):]
        return url

    @property
    def cors_origins(self) -> list[str]:
        out = {self.frontend_url.rstrip("/"), self.api_url.rstrip("/")}
        out.update(o.strip().rstrip("/") for o in self.extra_cors_origins.split(",") if o.strip())
        if self.app_env != "production":
            out.update({"http://localhost:5173", "http://127.0.0.1:5173"})
        return sorted(o for o in out if o)

    @property
    def cancel_statuses(self) -> set[str]:
        return {s.strip() for s in self.cancel_window_statuses.split(",") if s.strip()}


@lru_cache
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()
