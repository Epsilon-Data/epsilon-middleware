"""Custom exceptions module."""

from src.exceptions.custom_exceptions import (
    EpsilonMiddlewareError,
    ApiClientError,
    ApiAuthenticationError,
    ApiResourceNotFoundError,
    ApiRateLimitError,
    DatabaseConnectionError,
    DatabaseQueryError,
    QueryBuildError,
    CsvGenerationError,
    ValidationError,
    EncryptionError,
    VaultError,
)

__all__ = [
    "EpsilonMiddlewareError",
    "ApiClientError",
    "ApiAuthenticationError",
    "ApiResourceNotFoundError",
    "ApiRateLimitError",
    "DatabaseConnectionError",
    "DatabaseQueryError",
    "QueryBuildError",
    "CsvGenerationError",
    "ValidationError",
    "EncryptionError",
    "VaultError",
]
