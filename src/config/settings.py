"""Application settings and configuration management.

This module provides centralized configuration using Pydantic for validation
and environment variable loading. All sensitive credentials are loaded from
environment variables, never hardcoded.
"""

import logging
from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings

# Project root directory (middleware/)
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
ENV_FILE_PATH = PROJECT_ROOT / ".env"


class Settings(BaseSettings):
    """Application settings loaded from environment variables.

    Attributes:
        epsilon_api_base_url: Base URL for the Epsilon API.
        epsilon_client_id: Client ID for API authentication.
        epsilon_client_secret: Client secret for API authentication.
        api_timeout: Timeout in seconds for API requests.
        api_max_retries: Maximum number of retry attempts for API calls.
        db_connection_timeout: Database connection timeout in seconds.
        db_query_timeout: Database query execution timeout in seconds.
        log_level: Logging level (DEBUG, INFO, WARNING, ERROR).

    Example:
        >>> settings = get_settings()
        >>> print(settings.epsilon_api_base_url)
        'https://api.epsilon.example.com'
    """

    # Epsilon API Configuration
    epsilon_api_base_url: str = Field(
        ...,
        description="Base URL for the Epsilon API",
        json_schema_extra={"env": "EPSILON_API_BASE_URL"}
    )
    epsilon_client_id: str = Field(
        ...,
        description="Client ID for Epsilon API authentication",
        json_schema_extra={"env": "EPSILON_CLIENT_ID"}
    )
    epsilon_client_secret: str = Field(
        ...,
        description="Client secret for Epsilon API authentication",
        json_schema_extra={"env": "EPSILON_CLIENT_SECRET"}
    )

    # API Client Configuration
    api_timeout: int = Field(
        default=30,
        ge=1,
        le=300,
        description="API request timeout in seconds"
    )
    api_max_retries: int = Field(
        default=3,
        ge=0,
        le=10,
        description="Maximum retry attempts for API calls"
    )

    # Database Configuration
    db_connection_timeout: int = Field(
        default=10,
        ge=1,
        le=60,
        description="Database connection timeout in seconds"
    )
    db_query_timeout: int = Field(
        default=120,
        ge=1,
        le=600,
        description="Database query execution timeout in seconds"
    )
    query_row_limit: Optional[int] = Field(
        default=100000,
        ge=1,
        description="Maximum number of rows to return from queries (None for unlimited)"
    )

    # Vault Configuration
    vault_addr: str = Field(
        default="http://localhost:8200",
        description="HashiCorp Vault server address"
    )
    vault_token: Optional[str] = Field(
        default=None,
        description="Vault token for authentication (local dev)"
    )
    vault_token_path: Optional[str] = Field(
        default=None,
        description="Path to file containing Vault token (for Vault agent)"
    )
    vault_aws_iam_role: Optional[str] = Field(
        default=None,
        description="AWS IAM role name for Vault auth (Lambda)"
    )
    vault_namespace: Optional[str] = Field(
        default=None,
        description="Vault namespace (Enterprise feature)"
    )
    vault_kv_mount_path: str = Field(
        default="connector",
        description="Vault KV v2 secrets engine mount path"
    )
    vault_transit_key: str = Field(
        default="connector-db",
        description="Vault Transit engine key name for decryption"
    )

    # EC2 Auto-Start Configuration (for EventBridge scheduled checks)
    ec2_instance_id: Optional[str] = Field(
        default=None,
        description="Nitro EC2 instance ID to auto-start when jobs are pending"
    )
    coordinator_database_url: Optional[str] = Field(
        default=None,
        description="Coordinator PostgreSQL URL for checking pending jobs"
    )
    ec2_region: str = Field(
        default="ap-southeast-2",
        description="AWS region for EC2 instance"
    )

    # Logging Configuration
    log_level: str = Field(
        default="INFO",
        description="Logging level"
    )

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, v: str) -> str:
        """Validate log level is a valid logging level."""
        valid_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        upper_v = v.upper()
        if upper_v not in valid_levels:
            raise ValueError(f"Invalid log level: {v}. Must be one of {valid_levels}")
        return upper_v

    @field_validator("epsilon_api_base_url")
    @classmethod
    def validate_base_url(cls, v: str) -> str:
        """Ensure base URL doesn't have trailing slash."""
        return v.rstrip("/")

    model_config = {
        "env_file": str(ENV_FILE_PATH),
        "env_file_encoding": "utf-8",
        "case_sensitive": False,
        "extra": "ignore"
    }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Get cached application settings.

    Uses LRU cache to avoid repeated environment variable reads.
    Cache is automatically invalidated on Lambda cold starts.

    Returns:
        Settings: Application settings instance.

    Raises:
        ValidationError: If required environment variables are missing.

    Example:
        >>> settings = get_settings()
        >>> settings.api_timeout
        30
    """
    return Settings()


def configure_logging(settings: Optional[Settings] = None) -> logging.Logger:
    """Configure and return the application logger.

    Args:
        settings: Optional settings instance. If not provided, uses get_settings().

    Returns:
        logging.Logger: Configured logger instance.
    """
    if settings is None:
        settings = get_settings()

    log_level = getattr(logging, settings.log_level)

    # Lambda pre-configures the root logger, so basicConfig() has no effect.
    # Explicitly set the root logger level to ensure our INFO logs appear.
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)

    # Also set level on all existing handlers (Lambda adds its own handler)
    for handler in root_logger.handlers:
        handler.setLevel(log_level)

    # Set our app loggers
    for name in ("src", "epsilon_middleware"):
        logging.getLogger(name).setLevel(log_level)

    return logging.getLogger("epsilon_middleware")
