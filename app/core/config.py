"""Environment-based application configuration.

Only infrastructure/runtime settings live here. Per-user preferences (match score,
limits, approval mode, resume mode, ...) are stored in the database, never here.
"""

from functools import lru_cache

from cryptography.fernet import Fernet
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_NAME: str = "AI Job Searcher"
    APP_ENV: str = "development"
    LOG_FORMAT: str = Field(default="text", pattern="^(text|json)$")
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"

    DATABASE_URL: str = "postgresql+asyncpg://jobsearcher:jobsearcher@localhost:5432/jobsearcher"
    DATABASE_ECHO: bool = False
    REDIS_URL: str = "redis://localhost:6379/0"

    JWT_SECRET_KEY: str = Field(min_length=32)
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=30, ge=1)
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(default=7, ge=1)

    FIELD_ENCRYPTION_KEY: str

    CORS_ORIGINS: list[str] = ["http://localhost:4200"]

    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_STORAGE_URI: str = "memory://"
    AUTH_RATE_LIMIT: str = "10/minute"

    STORAGE_BACKEND: str = Field(default="local", pattern="^(local|s3)$")
    STORAGE_DIR: str = "./storage"
    # S3 (production): files are encrypted with FIELD_ENCRYPTION_KEY *before* upload; credentials come from the
    # usual AWS chain (IAM role on ECS/EC2, or AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY).
    S3_BUCKET: str | None = None
    S3_PREFIX: str = "joblo/"
    S3_REGION: str | None = None
    S3_ENDPOINT_URL: str | None = None
    MAX_RESUME_SIZE_MB: int = Field(default=5, ge=1, le=50)

    # AI provider (optional). Without a key, resume parsing falls back to local rule-based extraction.
    OPENAI_API_KEY: str | None = None
    OPENAI_MODEL: str = "gpt-4o-mini"
    OPENAI_TIMEOUT_SECONDS: float = Field(default=60, gt=0)
    AI_MAX_RESUME_CHARS: int = Field(default=30_000, ge=1000)
    OPENAI_EMBEDDING_MODEL: str = "text-embedding-3-small"
    AI_JD_ANALYSIS_MAX_PER_RUN: int = Field(default=50, ge=0, description="LLM job-description analyses per run")
    AI_EMBEDDINGS_MAX_PER_RUN: int = Field(default=2000, ge=0)

    # Job sources. Aggregator APIs are skipped (NOT_CONFIGURED) until their free keys are set.
    ADZUNA_APP_ID: str | None = None
    ADZUNA_APP_KEY: str | None = None
    ADZUNA_COUNTRY: str = "in"
    JOOBLE_API_KEY: str | None = None
    CONNECTOR_USER_AGENT: str = "JobSearcherBot/0.1 (personal job search tool; respects robots.txt)"
    CONNECTOR_TIMEOUT_SECONDS: float = Field(default=20, gt=0)
    CONNECTOR_RUN_TIMEOUT_SECONDS: float = Field(default=300, gt=0)
    CONNECTOR_MAX_RETRIES: int = Field(default=3, ge=0, le=6)
    CONNECTOR_BACKOFF_SECONDS: float = Field(default=1.0, ge=0)
    CONNECTOR_MIN_REQUEST_INTERVAL_SECONDS: float = Field(default=0.5, ge=0)
    CONNECTOR_MAX_DETAIL_FETCHES: int = Field(default=40, ge=0)
    DISCOVERY_MAX_JOB_AGE_DAYS: int = Field(default=45, ge=1)
    # Responsible-use ceiling that applies even when a user turns their daily limit off.
    HARD_DAILY_APPLICATION_CAP: int = Field(default=100, ge=1)

    # Auto-apply browser
    APPLY_HEADLESS: bool = True
    APPLY_PAGE_TIMEOUT_SECONDS: float = Field(default=45, gt=0)
    APPLY_CONFIRMATION_TIMEOUT_SECONDS: float = Field(default=20, gt=0)
    APPLY_MAX_PER_RUN: int = Field(default=10, ge=1, le=100)
    # Assisted mode opens a visible browser on this machine (works when the API runs on your desktop).
    APPLY_ALLOW_ASSISTED_BROWSER: bool = True
    APPLY_ASSIST_WAIT_MINUTES: float = Field(default=15, gt=0, le=120)

    # Notifications by email: a system SMTP account if set; otherwise your own email integration (if sending is on).
    NOTIFY_SMTP_HOST: str | None = None
    NOTIFY_SMTP_PORT: int = 465
    NOTIFY_SMTP_SECURITY: str = "SSL"
    NOTIFY_SMTP_USERNAME: str | None = None
    NOTIFY_SMTP_PASSWORD: str | None = None
    NOTIFY_FROM_ADDRESS: str | None = None

    # Background automation. "inprocess": the API runs the scheduler itself (desktop); "celery": Celery beat +
    # worker do it (Docker/production); "off": nothing runs automatically.
    SCHEDULER_MODE: str = Field(default="inprocess", pattern="^(inprocess|celery|off)$")
    SCHEDULER_TICK_SECONDS: float = Field(default=60, ge=5)
    APPLY_RUN_INTERVAL_MINUTES: int = Field(default=60, ge=5)
    INBOX_SCAN_INTERVAL_MINUTES: int = Field(default=360, ge=15)
    DAILY_SUMMARY_HOUR: int = Field(default=8, ge=0, le=23)

    # The built Angular dashboard, served by the API at "/" when present.
    FRONTEND_DIST: str = "frontend/dist/frontend/browser"

    @field_validator("FIELD_ENCRYPTION_KEY")
    @classmethod
    def _valid_fernet_key(cls, value: str) -> str:
        try:
            Fernet(value.encode())
        except Exception as exc:  # noqa: BLE001
            raise ValueError(
                "FIELD_ENCRYPTION_KEY must be a Fernet key "
                "(python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\")"
            ) from exc
        return value

    @property
    def max_resume_size_bytes(self) -> int:
        return self.MAX_RESUME_SIZE_MB * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
