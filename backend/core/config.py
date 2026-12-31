"""Application configuration using Pydantic Settings."""

import ipaddress
import json
from pathlib import Path, PurePosixPath
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Global configuration settings for Patient360."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application Metadata
    PROJECT_NAME: str = "Patient360 Healthcare Intelligence Platform"
    VERSION: str = "0.1.0"
    API_V1_STR: str = "/api/v1"
    ENVIRONMENT: Literal["development", "testing", "production"] = "development"
    DEBUG: bool = True
    DEMO_MODE: bool = True
    # Explicit opt-in for the fixed demo personas on a hosted deployment. Kept separate from
    # DEMO_MODE because a production-configured demo must still reject dev OTP/demo seeding
    # while allowing the five predefined synthetic demo identities to sign in.
    DEMO_ACCOUNTS_ENABLED: bool = False
    EXPOSE_DEV_OTP: bool = False
    ALLOW_DEV_FALLBACKS: bool = False

    # Server Bind Configuration
    BACKEND_HOST: str = "127.0.0.1"
    BACKEND_PORT: int = 8000
    CORS_ORIGINS: Annotated[list[str], NoDecode] = Field(
        default=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:3000"]
    )
    CORS_ORIGIN_REGEX: str = ""

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: Any) -> list[str]:
        """Accepts JSON arrays, comma-separated origin lists, or single origin strings."""
        if value is None:
            return []
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                parsed = json.loads(stripped)
                if not isinstance(parsed, list):
                    raise ValueError("CORS_ORIGINS JSON value must be a list of origin URLs.")
                return [str(item).strip() for item in parsed if str(item).strip()]
            return [item.strip() for item in stripped.split(",") if item.strip()]
        if isinstance(value, (list, tuple, set)):
            return [str(item).strip() for item in value if str(item).strip()]
        raise ValueError("CORS_ORIGINS must be a list or comma-separated string of origins.")
    GIT_COMMIT_SHA: str = ""
    METRICS_AUTH_TOKEN: str = ""

    # Security & Authentication
    SECRET_KEY: str = "patient360_development_insecure_secret_key_change_in_production_32chars"
    JWT_SECRET_KEY: str = ""
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # Database Configuration (PostgreSQL)
    POSTGRES_SERVER: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_USER: str = "patient360_user"
    POSTGRES_PASSWORD: str = "patient360_local_password"
    POSTGRES_DB: str = "patient360_db"
    DATABASE_URL: str = "postgresql+psycopg2://patient360_user:patient360_local_password@localhost:5432/patient360_db"

    # Weaviate Vector Database (sole vector backend)
    WEAVIATE_HOST: str = "localhost"
    WEAVIATE_PORT: int = 8080
    WEAVIATE_GRPC_PORT: int = 50051
    WEAVIATE_COLLECTION_NAME: str = "Patient360Chunks"
    WEAVIATE_URL: str = ""
    WEAVIATE_API_KEY: str = ""

    # Embedding Configuration (FastEmbed CPU-optimized)
    EMBEDDING_MODEL_NAME: str = "BAAI/bge-small-en-v1.5"
    EMBEDDING_DIMENSIONS: int = 384

    # LLM Provider Configuration (Multi-Provider Gateway: Mock, Gemini, Ollama)
    LLM_PROVIDER: Literal["mock", "gemini", "ollama", "openai", "claude"] = "mock"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "qwen3:4b"
    OLLAMA_TIMEOUT_SECONDS: int = 60
    LLM_FALLBACK_TO_MOCK: bool = False
    ALLOW_MOCK_IN_PRODUCTION: bool = False
    STRICT_PRODUCTION_LLM: bool = True
    OPENAI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""

    # Document Storage Configuration
    STORAGE_MODE: Literal["persistent", "ephemeral", "object_storage"] = "ephemeral"
    STORAGE_LOCAL_PATH: str = "/tmp/patient360_documents"
    # S3-compatible object storage (Cloudflare R2 free tier, AWS S3, Backblaze B2, MinIO).
    # When STORAGE_MODE="object_storage", all credentials below are required and the backend
    # never falls back silently to local/ephemeral disk.
    OBJECT_STORAGE_PROVIDER: Literal["r2", "s3", "b2", "minio", "custom"] = "r2"
    OBJECT_STORAGE_ENDPOINT: str = ""
    OBJECT_STORAGE_BUCKET: str = ""
    OBJECT_STORAGE_REGION: str = "auto"
    OBJECT_STORAGE_ACCESS_KEY_ID: str = ""
    OBJECT_STORAGE_SECRET_ACCESS_KEY: str = ""
    OBJECT_STORAGE_PREFIX: str = "documents"
    OBJECT_STORAGE_TIMEOUT_SECONDS: float = Field(default=30.0, ge=1.0, le=120.0)
    # Ephemeral storage is never durable. A zero-cost demo may explicitly acknowledge that
    # (Render Free has no persistent disk) so readiness stays honest but does not fail the
    # service; curated demo documents are restored from the repository at startup.
    EPHEMERAL_STORAGE_ACKNOWLEDGED: bool = True
    MAX_UPLOAD_SIZE_MB: int = 25
    MAX_CONTEXT_TOKENS: int = 2000

    # OCR Configuration
    TESSERACT_CMD: str = ""
    OCR_TIMEOUT_SECONDS: int = Field(default=30, ge=1, le=300)

    # Database Startup Retry (bounded exponential backoff for Neon/Render cold starts)
    DB_CONNECT_MAX_RETRIES: int = Field(default=3, ge=1, le=10)
    DB_CONNECT_RETRY_BASE_SECONDS: float = Field(default=0.5, ge=0.05, le=10.0)

    # Document Ingestion Timeout
    INGESTION_TIMEOUT_SECONDS: int = Field(default=120, ge=5, le=1800)

    # Application-level abuse controls (in-memory, per process)
    RATE_LIMIT_ENABLED: bool = True
    LOGIN_RATE_LIMIT_MAX_REQUESTS: int = Field(default=10, ge=1, le=100_000)
    LOGIN_RATE_LIMIT_WINDOW_SECONDS: int = Field(default=60, ge=1, le=86_400)
    RAG_RATE_LIMIT_MAX_REQUESTS: int = Field(default=30, ge=1, le=100_000)
    RAG_RATE_LIMIT_WINDOW_SECONDS: int = Field(default=60, ge=1, le=86_400)
    # Comma-separated IPs/CIDRs whose X-Forwarded-For header is trusted.
    # Leave empty to ignore X-Forwarded-For entirely and use the socket peer address.
    TRUSTED_PROXY_IPS: str = ""

    # Interrupted background ingestion jobs older than this threshold are marked failed on recovery.
    INGESTION_JOB_STALE_SECONDS: int = Field(default=900, ge=30, le=86_400)
    # A claimed job owns a renewable lease. Other workers must not steal a job while its lease is
    # valid, and a crashed worker's job becomes recoverable once the lease expires.
    INGESTION_JOB_LEASE_SECONDS: int = Field(default=300, ge=30, le=86_400)
    INGESTION_JOB_HEARTBEAT_SECONDS: int = Field(default=60, ge=1, le=3_600)

    # Clinical Safety & Emergency Advisory Configuration
    EMERGENCY_CONTACT_INFO: str = "emergency medical services (e.g., 911 in North America, 112 in the European Union, 999 in the UK / hospital rapid response team)"

    # Retrieval & Cross-Encoder Reranking Configuration
    ENABLE_CROSS_ENCODER_RERANKING: bool = False
    RERANKER_MODEL: str = "BAAI/bge-reranker-base"
    RERANKER_TOP_N: int = 15

    @model_validator(mode="after")
    def validate_production_safety(self) -> "Settings":
        if self.ENVIRONMENT == "production":
            key_to_check = self.JWT_SECRET_KEY or self.SECRET_KEY
            if len(key_to_check) < 32:
                raise ValueError("JWT SECRET_KEY must be at least 32 characters in production mode.")
            insecure_markers = ["insecure", "development", "change_in_production", "patient360_development"]
            if any(marker in key_to_check.lower() for marker in insecure_markers):
                raise ValueError(
                    "Default development SECRET_KEY is strictly prohibited in production mode. "
                    "Configure a cryptographically random secret with at least 32 characters."
                )

            if self.DEBUG:
                raise ValueError("DEBUG must be false in production mode.")
            if self.DEMO_MODE:
                raise ValueError("DEMO_MODE must be false in production mode.")
            if self.EXPOSE_DEV_OTP:
                raise ValueError("EXPOSE_DEV_OTP must be false in production mode.")
            if self.ALLOW_DEV_FALLBACKS:
                raise ValueError("ALLOW_DEV_FALLBACKS must be false in production mode.")
            if not self.DATABASE_URL.lower().startswith(("postgres://", "postgresql://", "postgresql+")):
                raise ValueError("DATABASE_URL must use the existing managed PostgreSQL provider in production.")
            if "sslmode=require" not in self.DATABASE_URL.lower():
                raise ValueError(
                    "DATABASE_URL must include sslmode=require in production mode. "
                    "Managed PostgreSQL providers (e.g. Neon) require TLS for all connections."
                )
            if not self.WEAVIATE_URL or not self.WEAVIATE_API_KEY:
                raise ValueError("WEAVIATE_URL and WEAVIATE_API_KEY must be configured in production.")
            if not self.CORS_ORIGINS:
                raise ValueError("CORS_ORIGINS must contain the approved production frontend origins.")
            for origin in self.CORS_ORIGINS:
                parsed_origin = urlsplit(origin)
                try:
                    is_loopback = bool(parsed_origin.hostname and ipaddress.ip_address(parsed_origin.hostname).is_loopback)
                except ValueError:
                    is_loopback = parsed_origin.hostname in {"localhost", "localhost.localdomain"}
                if (
                    parsed_origin.scheme != "https"
                    or not parsed_origin.hostname
                    or parsed_origin.path
                    or parsed_origin.query
                    or parsed_origin.fragment
                    or parsed_origin.username
                    or parsed_origin.password
                    or "*" in origin
                    or is_loopback
                ):
                    raise ValueError("CORS_ORIGINS must contain explicit HTTPS production frontend origins only.")
            if self.CORS_ORIGIN_REGEX:
                if not self.CORS_ORIGIN_REGEX.startswith("^https://") or self.CORS_ORIGIN_REGEX in {"^https://.*$", "^https://.*"}:
                    raise ValueError(
                        "CORS_ORIGIN_REGEX must be an anchored HTTPS origin pattern (e.g. ^https://patient360-.*\\.vercel\\.app$)."
                    )
            normalized_storage_path = self.STORAGE_LOCAL_PATH.replace("\\", "/")
            storage_parts = PurePosixPath(normalized_storage_path).parts
            if self.STORAGE_MODE == "object_storage":
                if not self.OBJECT_STORAGE_ENDPOINT.strip():
                    raise ValueError(
                        "OBJECT_STORAGE_ENDPOINT must be configured when STORAGE_MODE=object_storage."
                    )
                parsed_ep = urlsplit(self.OBJECT_STORAGE_ENDPOINT.strip())
                if parsed_ep.scheme != "https" or not parsed_ep.hostname:
                    raise ValueError(
                        "OBJECT_STORAGE_ENDPOINT must be a valid HTTPS URL in production mode."
                    )
                if not self.OBJECT_STORAGE_BUCKET.strip():
                    raise ValueError(
                        "OBJECT_STORAGE_BUCKET must be configured when STORAGE_MODE=object_storage."
                    )
                if not self.OBJECT_STORAGE_ACCESS_KEY_ID.strip() or not self.OBJECT_STORAGE_SECRET_ACCESS_KEY.strip():
                    raise ValueError(
                        "OBJECT_STORAGE_ACCESS_KEY_ID and OBJECT_STORAGE_SECRET_ACCESS_KEY must be "
                        "configured when STORAGE_MODE=object_storage."
                    )
            elif self.STORAGE_MODE == "persistent":
                if (
                    not PurePosixPath(normalized_storage_path).is_absolute()
                    or storage_parts[:3] != ("/", "var", "data")
                    or len(storage_parts) < 4
                    or ".." in storage_parts
                ):
                    raise ValueError("STORAGE_LOCAL_PATH must point to the attached Render persistent disk under /var/data/.")
            else:
                if (
                    not PurePosixPath(normalized_storage_path).is_absolute()
                    or len(storage_parts) < 2
                    or ".." in storage_parts
                ):
                    raise ValueError("Ephemeral production STORAGE_LOCAL_PATH must be a safe non-root absolute directory.")
                if not self.EPHEMERAL_STORAGE_ACKNOWLEDGED:
                    raise ValueError(
                        "STORAGE_MODE=ephemeral requires EPHEMERAL_STORAGE_ACKNOWLEDGED=True."
                    )

            if self.LLM_PROVIDER == "mock":
                raise ValueError("Mock LLM provider is strictly prohibited in production mode.")
            if self.LLM_PROVIDER == "gemini" and not self.GEMINI_API_KEY:
                raise ValueError("GEMINI_API_KEY must be configured when LLM_PROVIDER=gemini in production.")
            if self.LLM_PROVIDER == "openai" and not self.OPENAI_API_KEY:
                raise ValueError("OPENAI_API_KEY must be configured when LLM_PROVIDER=openai in production.")
            if self.LLM_PROVIDER == "claude" and not self.ANTHROPIC_API_KEY:
                raise ValueError("ANTHROPIC_API_KEY must be configured when LLM_PROVIDER=claude in production.")
            self.LLM_FALLBACK_TO_MOCK = False
            self.ALLOW_MOCK_IN_PRODUCTION = False
        return self

    @property
    def jwt_signing_secret(self) -> str:
        """Returns the single canonical secret used for JWT signing and verification."""
        return self.JWT_SECRET_KEY or self.SECRET_KEY

    @property
    def is_testing(self) -> bool:
        return self.ENVIRONMENT == "testing"

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    @property
    def storage_path(self) -> Path:
        path = Path(self.STORAGE_LOCAL_PATH).resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path


# Singleton settings instance
settings = Settings()
