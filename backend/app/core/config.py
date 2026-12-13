from functools import lru_cache
from pathlib import Path
from typing import Literal
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Application runtime configuration loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_prefix="THADAM_",
        env_file=str(BASE_DIR.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: Literal["development", "production", "test"] = "development"
    app_name: str = "THADAM"
    api_version: str = "2.0.0"

    database_url: str = f"sqlite:///{BASE_DIR / 'thadam.db'}"
    secret_key: str = "thadam-dev-only-secret-change-in-production-32bytes"
    report_signing_key: str = "thadam-dev-report-hmac-change-in-production-32bytes"
    access_token_expire_minutes: int = 60
    refresh_token_expire_days: int = 7

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174"
    cookie_secure: bool = False
    allow_public_registration: bool = True

    storage_backend: Literal["local", "s3"] = "local"
    upload_dir: str = str(BASE_DIR / "uploads")
    max_upload_bytes: int = 50 * 1024 * 1024
    max_url_fetch_bytes: int = 25 * 1024 * 1024
    max_image_pixels: int = 40_000_000
    retention_days: int = 365

    redis_url: str = ""
    s3_endpoint: str = ""
    s3_bucket: str = "thadam-media"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_region: str = "us-east-1"

    # Optional model & external integration settings
    visual_model_path: str = ""
    visual_hf_model: str = "Ateeqq/ai-vs-human-image-detector"
    audio_model_path: str = ""
    whisper_model: str = ""
    c2pa_trust_store: str = ""

    enable_external_search: bool = False
    google_factcheck_api_key: str = ""
    llm_api_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""

    rate_limit_per_minute: int = Field(default=600, ge=10)
    enable_rate_limit: bool = True
    agent_timeout_seconds: int = Field(default=30, ge=5, le=300)
    max_concurrent_investigations: int = Field(default=4, ge=1, le=16)
    worker_mode: Literal["inprocess", "redis"] = "inprocess"
    seed_demo_data: bool = True

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def upload_path(self) -> Path:
        p = Path(self.upload_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p


@lru_cache
def get_settings() -> Settings:
    return Settings()
