"""Application configuration loaded from environment variables via pydantic-settings."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime settings for DocOps-Agent."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    app_name: str = "docops-agent"
    app_env: str = "local"
    log_level: str = "INFO"
    api_host: str = "0.0.0.0"
    api_port: int = 8000

    # PostgreSQL
    database_url: str = (
        "postgresql+asyncpg://docops_admin:docops_dev_pass@localhost:5433/docops"
    )
    database_readonly_url: str = (
        "postgresql+asyncpg://docops_readonly:docops_ro_pass@localhost:5433/docops"
    )

    # Redis
    redis_url: str = "redis://localhost:6380/0"
    cache_ttl_seconds: int = 600
    rate_limit_per_minute: int = 20

    # Qdrant
    qdrant_url: str = "http://localhost:6335"
    qdrant_api_key: str = ""
    qdrant_collection: str = "enterprise_docs"

    # Object Storage (MinIO / S3)
    s3_endpoint_url: str = "http://localhost:9000"
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin123"
    s3_bucket: str = "docops-documents"
    s3_region: str = "us-east-1"

    # Cloud LLM APIs (Free Tier)
    gemini_api_key: str = ""
    gemini_model_light: str = "gemini-flash-lite-latest"
    gemini_model_strong: str = "gemini-flash-latest"

    groq_api_key: str = ""
    groq_model_light: str = "openai/gpt-oss-20b"
    groq_model_strong: str = "openai/gpt-oss-120b"

    # Embeddings
    embedding_provider: Literal["gemini", "local_hash"] = "local_hash"
    embedding_model: str = "text-embedding-004"
    embedding_dim: int = 384

    # Langfuse Cloud
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"

    # Agent safety
    agent_max_retries: int = Field(default=2, ge=0, le=5)
    llm_timeout_seconds: float = Field(default=15.0, gt=0)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
