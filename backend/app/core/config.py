"""Environment-based configuration for PDFMaster API."""

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]


def _parse_str_list(value: str | list[str]) -> list[str]:
    """Parse either a comma-separated string or JSON/Python list of strings."""
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return []
        if raw.startswith("["):
            parsed = json.loads(raw)
            if not isinstance(parsed, list):
                raise ValueError("Expected a list of strings.")
            return [str(item).strip() for item in parsed if str(item).strip()]
        return [item.strip() for item in raw.split(",") if item.strip()]
    return [item.strip() for item in value if item.strip()]


def _normalize_and_validate_origin(origin: str) -> str:
    """Validate an origin string and strip any trailing slash."""
    normalized = origin.strip().rstrip("/")
    if normalized == "*":
        return normalized
    parts = urlsplit(normalized)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ValueError(
            f"Invalid CORS origin '{origin}'. Expected 'http(s)://host[:port]'."
        )
    if parts.path or parts.query or parts.fragment:
        raise ValueError(
            f"Invalid CORS origin '{origin}'. Origins must not include paths, queries, or fragments."
        )
    return normalized


class Settings(BaseSettings):
    """Application settings loaded from environment variables and optional .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "PDFMaster API"
    app_version: str = "1.0.0"
    environment: Literal["development", "staging", "production", "test"] = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"

    host: str = "127.0.0.1"
    port: int = 8000
    log_level: str = "INFO"

    # Centralized CORS settings (SEC-011: never use wildcard '*' with credentials)
    cors_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]
    cors_allow_credentials: bool = True
    cors_allow_methods: Annotated[list[str], NoDecode] = [
        "GET",
        "POST",
        "PUT",
        "PATCH",
        "DELETE",
        "OPTIONS",
    ]
    cors_allow_headers: Annotated[list[str], NoDecode] = [
        "Authorization",
        "Content-Type",
        "X-Request-ID",
        "Idempotency-Key",
    ]
    cors_expose_headers: Annotated[list[str], NoDecode] = [
        "X-Request-ID",
        "Content-Disposition",
    ]

    # Local PDF upload storage settings (FR-005, FR-006, SEC-006)
    # Default limit matches SRS FR-005 / PRD §9 (50 MB). Stored outside app/static dirs.
    upload_storage_dir: Path = BACKEND_ROOT / "storage" / "uploads"
    upload_metadata_dir: Path | None = None
    max_upload_size_mb: int = Field(default=50, ge=1, le=500)
    upload_chunk_size_bytes: int = Field(default=1024 * 1024, ge=1024, le=8 * 1024 * 1024)

    # Celery / Redis background job settings (ADR-002, ARCHITECTURE.md §4.5).
    celery_broker_url: str = "redis://127.0.0.1:6379/0"
    celery_result_backend: str = "redis://127.0.0.1:6379/1"
    celery_queue_pdf_ops: str = "pdf_ops"
    celery_queue_ocr: str = "ocr"
    celery_visibility_timeout_seconds: int = Field(default=1800, ge=60)
    celery_pdf_soft_time_limit_seconds: int = Field(default=120, ge=1)
    celery_pdf_time_limit_seconds: int = Field(default=150, ge=1)
    celery_ocr_soft_time_limit_seconds: int = Field(default=600, ge=1)
    celery_ocr_time_limit_seconds: int = Field(default=660, ge=1)
    celery_worker_prefetch_multiplier: int = Field(default=1, ge=1)
    celery_worker_max_tasks_per_child: int = Field(default=20, ge=1)
    celery_task_acks_late: bool = True
    celery_task_reject_on_worker_lost: bool = True
    celery_task_default_retry_delay_seconds: int = Field(default=5, ge=1)
    celery_task_max_retries: int = Field(default=3, ge=0)
    celery_result_expires_seconds: int = Field(default=86_400, ge=60)
    job_stale_timeout_seconds: int = Field(default=300, ge=30, le=86_400)
    job_cancel_grace_seconds: int = Field(default=60, ge=5, le=600)
    max_job_pages: int = Field(default=1000, ge=1, le=10_000)

    # Immutable page-op versions live beside uploads but never overwrite the source PDF.
    version_storage_dir: Path | None = None
    version_metadata_dir: Path | None = None
    job_storage_dir: Path | None = None

    @property
    def resolved_version_storage_dir(self) -> Path:
        """Directory holding immutable version binaries produced by background jobs."""
        if self.version_storage_dir is not None:
            return self.version_storage_dir
        return self.upload_storage_dir.parent / "versions"

    @property
    def resolved_version_metadata_dir(self) -> Path:
        """Directory holding immutable version metadata JSON files."""
        if self.version_metadata_dir is not None:
            return self.version_metadata_dir
        return self.upload_storage_dir.parent / "version-metadata"

    @property
    def resolved_job_storage_dir(self) -> Path:
        """Directory holding background job state JSON files (pre-PostgreSQL R1 dev)."""
        if self.job_storage_dir is not None:
            return self.job_storage_dir
        return self.upload_storage_dir.parent / "jobs"

    @property
    def resolved_upload_metadata_dir(self) -> Path:
        """Directory holding server-side document metadata JSON (separate from uploads)."""
        if self.upload_metadata_dir is not None:
            return self.upload_metadata_dir
        return self.upload_storage_dir.parent / "metadata"

    @property
    def max_upload_size_bytes(self) -> int:
        """Maximum allowed upload size in bytes derived from MAX_UPLOAD_SIZE_MB."""
        return self.max_upload_size_mb * 1024 * 1024

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        """Support comma-separated or JSON array CORS origins and validate format."""
        return [_normalize_and_validate_origin(origin) for origin in _parse_str_list(value)]

    @field_validator(
        "cors_allow_methods",
        "cors_allow_headers",
        "cors_expose_headers",
        mode="before",
    )
    @classmethod
    def parse_cors_lists(cls, value: str | list[str]) -> list[str]:
        """Support comma-separated or JSON array values for CORS method/header lists."""
        return _parse_str_list(value)

    @model_validator(mode="after")
    def validate_cors_security(self) -> "Settings":
        """Block insecure wildcard CORS configurations."""
        if self.cors_allow_credentials and "*" in self.cors_origins:
            raise ValueError(
                "CORS_ORIGINS cannot contain '*' when CORS_ALLOW_CREDENTIALS is enabled."
            )
        if self.environment == "production" and "*" in self.cors_origins:
            raise ValueError("CORS_ORIGINS cannot contain '*' in production.")

        if self.celery_pdf_time_limit_seconds <= self.celery_pdf_soft_time_limit_seconds:
            raise ValueError("Celery PDF hard time limit must exceed its soft time limit.")
        if self.celery_ocr_time_limit_seconds <= self.celery_ocr_soft_time_limit_seconds:
            raise ValueError("Celery OCR hard time limit must exceed its soft time limit.")
        if self.celery_visibility_timeout_seconds <= self.celery_ocr_time_limit_seconds:
            raise ValueError(
                "Redis visibility timeout must exceed the longest Celery hard time limit."
            )
        return self


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
