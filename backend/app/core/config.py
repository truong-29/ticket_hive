"""
TicketHive - Application Configuration

Loads configuration from environment variables using Pydantic Settings.
"""

from functools import lru_cache
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


def find_env_file() -> str:
    """Find .env file in current directory or parent directories."""
    from pathlib import Path

    # Try current directory first
    current = Path.cwd()
    env_file = current / ".env"
    if env_file.exists():
        return str(env_file)

    # Try parent directory (for when running from backend/)
    parent_env = current.parent / ".env"
    if parent_env.exists():
        return str(parent_env)

    # Try project root (relative to this file - config.py is in backend/app/core/)
    # Go up 4 levels: config.py -> core -> app -> backend -> project_root
    config_file = Path(__file__).resolve()
    project_root = config_file.parent.parent.parent.parent / ".env"
    if project_root.exists():
        return str(project_root)
    
    # Also try 3 levels up (in case structure is different)
    alt_root = config_file.parent.parent.parent / ".env"
    if alt_root.exists():
        return str(alt_root)

    return ".env"  # Default fallback


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=find_env_file(), env_file_encoding="utf-8", case_sensitive=False, extra="ignore"
    )

    # Application
    APP_NAME: str = "TicketHive"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"

    # Database (CockroachDB)
    DATABASE_URL: str = "cockroachdb://localhost:26257/tickethive"
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 10

    # Redis - Hỗ trợ cả REDIS_URL hoặc từng biến riêng
    REDIS_URL: str | None = None  # redis://user:password@host:port/db
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_USERNAME: str | None = None
    REDIS_PASSWORD: str | None = None
    REDIS_DB: int = 0
    REDIS_SSL: bool = True  # Enable SSL for Redis Cloud
    REDIS_LOCK_TIMEOUT: int = 10
    CACHE_TTL: int = 300  # 5 minutes

    @property
    def redis_url(self) -> str:
        """Build Redis URL from individual settings or use REDIS_URL if provided."""
        if self.REDIS_URL:
            return self.REDIS_URL

        # Build URL from individual components
        if self.REDIS_USERNAME and self.REDIS_PASSWORD:
            return f"redis://{self.REDIS_USERNAME}:{self.REDIS_PASSWORD}@{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"
        elif self.REDIS_PASSWORD:
            return f"redis://default:{self.REDIS_PASSWORD}@{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"
        else:
            return f"redis://{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"

    # JWT Authentication
    JWT_SECRET_KEY: str = "change-this-secret-key-in-production"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # Rate Limiting
    RATE_LIMIT_PER_MINUTE: int = 100
    LOGIN_RATE_LIMIT_PER_MINUTE: int = 5

    # Celery / RabbitMQ
    CELERY_BROKER_URL: str = "amqp://guest:guest@rabbitmq:5672//"

    # CORS
    CORS_ORIGINS: str = "http://localhost,http://localhost:80"

    # Monitoring
    PROMETHEUS_ENABLED: bool = True

    @property
    def cors_origins_list(self) -> List[str]:
        """Parse CORS_ORIGINS string into list."""
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",")]

    @property
    def database_url_sync(self) -> str:
        """Get synchronous database URL for SQLAlchemy."""
        # CockroachDB sử dụng dialect cockroachdb+psycopg2
        url = self.DATABASE_URL
        if url.startswith("cockroachdb://"):
            url = url.replace("cockroachdb://", "cockroachdb+psycopg2://", 1)
        return url


@lru_cache()
def get_settings() -> Settings:
    """
    Get cached settings instance.

    Uses lru_cache to ensure settings are only loaded once.
    """
    return Settings()


# Export settings instance for convenience
settings = get_settings()
