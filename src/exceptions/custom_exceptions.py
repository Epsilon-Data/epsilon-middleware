"""Custom exception classes for the Epsilon Middleware.

This module defines a hierarchy of exceptions for different error scenarios,
enabling precise error handling and meaningful error messages.
"""

from typing import Optional, Dict, Any


class EpsilonMiddlewareError(Exception):
    """Base exception for all Epsilon Middleware errors.

    All custom exceptions inherit from this base class, allowing
    catch-all error handling when needed.

    Attributes:
        message: Human-readable error description.
        details: Optional dictionary with additional context.

    Example:
        >>> try:
        ...     raise EpsilonMiddlewareError("Something went wrong", {"key": "value"})
        ... except EpsilonMiddlewareError as e:
        ...     print(e.message, e.details)
    """

    def __init__(
        self,
        message: str,
        details: Optional[Dict[str, Any]] = None
    ) -> None:
        """Initialize the exception.

        Args:
            message: Human-readable error description.
            details: Optional dictionary with additional context.
        """
        self.message = message
        self.details = details or {}
        super().__init__(self.message)

    def to_dict(self) -> Dict[str, Any]:
        """Convert exception to dictionary for JSON serialization.

        Returns:
            Dict containing error type, message, and details.
        """
        return {
            "error_type": self.__class__.__name__,
            "message": self.message,
            "details": self.details
        }


class ApiClientError(EpsilonMiddlewareError):
    """Base exception for API client errors.

    Raised when API calls fail due to network issues, timeouts,
    or unexpected responses.

    Attributes:
        status_code: HTTP status code if available.
    """

    def __init__(
        self,
        message: str,
        status_code: Optional[int] = None,
        details: Optional[Dict[str, Any]] = None
    ) -> None:
        """Initialize API client error.

        Args:
            message: Human-readable error description.
            status_code: HTTP status code if available.
            details: Optional dictionary with additional context.
        """
        self.status_code = status_code
        details = details or {}
        if status_code:
            details["status_code"] = status_code
        super().__init__(message, details)


class ApiAuthenticationError(ApiClientError):
    """Raised when API authentication fails.

    This typically indicates invalid credentials or expired tokens.
    """

    def __init__(
        self,
        message: str = "API authentication failed",
        details: Optional[Dict[str, Any]] = None
    ) -> None:
        super().__init__(message, status_code=401, details=details)


class ApiResourceNotFoundError(ApiClientError):
    """Raised when a requested API resource is not found.

    This indicates the dataset_id or archetype_id doesn't exist.
    """

    def __init__(
        self,
        resource_type: str,
        resource_id: str,
        details: Optional[Dict[str, Any]] = None
    ) -> None:
        """Initialize resource not found error.

        Args:
            resource_type: Type of resource (e.g., 'dataset', 'archetype').
            resource_id: ID of the missing resource.
            details: Optional dictionary with additional context.
        """
        message = f"{resource_type} not found: {resource_id}"
        details = details or {}
        details["resource_type"] = resource_type
        details["resource_id"] = resource_id
        super().__init__(message, status_code=404, details=details)


class ApiRateLimitError(ApiClientError):
    """Raised when API rate limit is exceeded.

    Contains retry-after information when available.
    """

    def __init__(
        self,
        message: str = "API rate limit exceeded",
        retry_after: Optional[int] = None,
        details: Optional[Dict[str, Any]] = None
    ) -> None:
        """Initialize rate limit error.

        Args:
            message: Human-readable error description.
            retry_after: Seconds to wait before retrying.
            details: Optional dictionary with additional context.
        """
        self.retry_after = retry_after
        details = details or {}
        if retry_after:
            details["retry_after"] = retry_after
        super().__init__(message, status_code=429, details=details)


class DatabaseConnectionError(EpsilonMiddlewareError):
    """Raised when database connection fails.

    This can occur due to network issues, invalid credentials,
    or the database being unavailable.
    """

    def __init__(
        self,
        message: str = "Failed to connect to database",
        details: Optional[Dict[str, Any]] = None
    ) -> None:
        super().__init__(message, details)


class DatabaseQueryError(EpsilonMiddlewareError):
    """Raised when a database query fails.

    Contains the query that failed (with parameters masked for security).
    """

    def __init__(
        self,
        message: str,
        query: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None
    ) -> None:
        """Initialize query error.

        Args:
            message: Human-readable error description.
            query: The SQL query that failed (sanitized).
            details: Optional dictionary with additional context.
        """
        details = details or {}
        if query:
            # Truncate long queries for logging
            details["query_preview"] = query[:200] + "..." if len(query) > 200 else query
        super().__init__(message, details)


class QueryBuildError(EpsilonMiddlewareError):
    """Raised when SQL query generation fails.

    This indicates issues with the archetype schema or
    invalid table/column references.
    """

    def __init__(
        self,
        message: str,
        details: Optional[Dict[str, Any]] = None
    ) -> None:
        super().__init__(message, details)


class CsvGenerationError(EpsilonMiddlewareError):
    """Raised when CSV generation fails.

    This can occur due to encoding issues or invalid data.
    """

    def __init__(
        self,
        message: str = "Failed to generate CSV",
        details: Optional[Dict[str, Any]] = None
    ) -> None:
        super().__init__(message, details)


class ValidationError(EpsilonMiddlewareError):
    """Raised when request validation fails.

    Contains details about which fields failed validation.
    """

    def __init__(
        self,
        message: str,
        field: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None
    ) -> None:
        """Initialize validation error.

        Args:
            message: Human-readable error description.
            field: The field that failed validation.
            details: Optional dictionary with additional context.
        """
        details = details or {}
        if field:
            details["field"] = field
        super().__init__(message, details)


class EncryptionError(EpsilonMiddlewareError):
    """Raised when encryption or decryption fails.

    This can occur due to invalid keys or encryption failures.
    """

    def __init__(
        self,
        message: str = "Encryption failed",
        details: Optional[Dict[str, Any]] = None
    ) -> None:
        super().__init__(message, details)


class VaultError(EpsilonMiddlewareError):
    """Raised when Vault operations fail.

    This can occur due to authentication failures, network issues,
    or invalid secret paths.
    """

    def __init__(
        self,
        message: str = "Vault operation failed",
        details: Optional[Dict[str, Any]] = None
    ) -> None:
        super().__init__(message, details)
