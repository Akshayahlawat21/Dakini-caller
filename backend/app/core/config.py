"""Environment-driven application settings (never hardcodes production secrets)."""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


_BACKEND_ROOT = Path(__file__).resolve().parents[2]
_REPO_ROOT = _BACKEND_ROOT.parent


class Settings(BaseSettings):
    """Typed configuration loaded from environment variables, root .env, or backend/.env."""

    model_config = SettingsConfigDict(
        env_file=(_BACKEND_ROOT / ".env", _REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    dakini_env: str = Field(default="development")
    dakini_log_level: str = Field(default="INFO")
    dakini_api_base_url: str = Field(default="http://127.0.0.1:8000")
    dakini_cors_origins: str = Field(default="http://localhost:3000")
    dakini_master_encryption_key: str = Field(default="")

    # Supabase Auth & Storage configuration (secret key is backend-only)
    supabase_url: str = Field(default="https://aknvkjahehhbdgdlzlgx.supabase.co")
    supabase_publishable_key: str = Field(default="")
    supabase_secret_key: str = Field(default="")
    supabase_jwks_url: str = Field(
        default="https://aknvkjahehhbdgdlzlgx.supabase.co/auth/v1/.well-known/jwks.json"
    )
    supabase_jwt_issuer: str = Field(
        default="https://aknvkjahehhbdgdlzlgx.supabase.co/auth/v1"
    )
    supabase_jwt_audience: str = Field(default="authenticated")
    jwks_cache_ttl_seconds: int = Field(default=300)

    @model_validator(mode="after")
    def _align_supabase_auth_urls(self) -> "Settings":
        base = self.supabase_url.strip().rstrip("/")
        while base.startswith("https://https://"):
            base = "https://" + base.removeprefix("https://https://")
        while base.startswith("http://http://"):
            base = "http://" + base.removeprefix("http://http://")
        self.supabase_url = base
        if base:
            if "supabase_jwks_url" not in self.model_fields_set or "<YOUR_PROJECT_ID>" in self.supabase_jwks_url:
                self.supabase_jwks_url = f"{base}/auth/v1/.well-known/jwks.json"
            if "supabase_jwt_issuer" not in self.model_fields_set or "<YOUR_PROJECT_ID>" in self.supabase_jwt_issuer:
                self.supabase_jwt_issuer = f"{base}/auth/v1"
        return self

    # Configurable Database Provider
    database_provider: str = Field(default="postgresql")
    database_url: str = Field(default="")
    test_database_url: str = Field(default="")
    db_pool_size: int = Field(default=10)
    db_max_overflow: int = Field(default=20)
    db_connect_timeout_seconds: int = Field(default=5)

    # Configurable Storage Provider
    storage_provider: str = Field(default="local_private")
    storage_local_root: str = Field(default="local_storage/recordings")
    storage_bucket: str = Field(default="dakini-recordings")
    storage_endpoint: str = Field(default="")
    storage_region: str = Field(default="us-east-1")
    storage_access_key: str = Field(default="")
    storage_secret_key: str = Field(default="")

    # Configurable Transcription Provider
    transcription_provider: str = Field(default="disabled")
    transcription_api_key: str = Field(default="")
    transcription_base_url: str = Field(default="")

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.dakini_cors_origins.split(",") if origin.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings singleton."""
    return Settings()


def resolve_settings(request: object = None) -> Settings:
    """Prefer FastAPI app.state.settings (test/app-scoped) and fall back to get_settings()."""
    app = getattr(request, "app", None)
    state = getattr(app, "state", None)
    scoped = getattr(state, "settings", None)
    if isinstance(scoped, Settings):
        return scoped
    return get_settings()
