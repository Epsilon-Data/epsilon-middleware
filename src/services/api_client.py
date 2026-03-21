"""Epsilon API client with retry logic and proper error handling.

This module provides a robust HTTP client for interacting with the Epsilon API,
including authentication, retry logic with exponential backoff, and
comprehensive error handling.
"""

import logging
import time
from typing import Dict, Any, Optional

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from src.config.settings import Settings
from src.exceptions import (
    ApiClientError,
    ApiAuthenticationError,
    ApiResourceNotFoundError,
    ApiRateLimitError,
)
from src.models import ArchetypeResponse


logger = logging.getLogger(__name__)


class EpsilonApiClient:
    """Client for interacting with the Epsilon API.

    Provides methods to fetch archetype details with built-in retry logic
    and error handling. Uses OAuth2 client credentials flow for authentication.

    Attributes:
        base_url: The Epsilon API base URL.
        client_id: Client ID for authentication.
        client_secret: Client secret for authentication.
        timeout: Request timeout in seconds.
        max_retries: Maximum number of retry attempts.

    Example:
        >>> client = EpsilonApiClient(settings)
        >>> archetype = client.get_archetype("ds_123", "arch_456")
    """

    AUTH_ENDPOINT = "/hub/coordinator/auth"

    def __init__(self, settings: Settings) -> None:
        """Initialize the API client.

        Args:
            settings: Application settings instance.
        """
        self.base_url = settings.epsilon_api_base_url
        self.client_id = settings.epsilon_client_id
        self.client_secret = settings.epsilon_client_secret
        self.timeout = settings.api_timeout
        self.max_retries = settings.api_max_retries

        self._session = self._create_session()
        self._access_token: Optional[str] = None

    def _create_session(self) -> requests.Session:
        """Create a requests session with retry configuration.

        Returns:
            Configured requests Session.
        """
        session = requests.Session()

        # Configure retry strategy
        retry_strategy = Retry(
            total=self.max_retries,
            backoff_factor=0.5,
            status_forcelist=[500, 502, 503, 504],
            allowed_methods=["GET", "POST"],
            raise_on_status=False
        )

        adapter = HTTPAdapter(max_retries=retry_strategy)
        session.mount("http://", adapter)
        session.mount("https://", adapter)

        return session

    def authenticate(self) -> str:
        """Obtain access token from the auth endpoint.

        Makes a POST request to the auth endpoint with client credentials
        to obtain a Bearer token for subsequent API calls.

        Returns:
            The access token string.

        Raises:
            ApiAuthenticationError: If authentication fails.
            ApiClientError: For other request errors.

        Example:
            >>> client = EpsilonApiClient(settings)
            >>> token = client.authenticate()
        """
        if self._access_token:
            logger.debug("Using cached access token")
            return self._access_token

        auth_url = f"{self.base_url}{self.AUTH_ENDPOINT}"
        logger.info(f"Authenticating with Epsilon API at {auth_url}")

        payload = {
            "clientId": self.client_id,
            "clientSecret": self.client_secret
        }

        try:
            response = self._session.post(
                auth_url,
                json=payload,
                headers={
                    "Accept": "application/json",
                    "Content-Type": "application/json"
                },
                timeout=self.timeout
            )

            if response.status_code == 200:
                try:
                    data = response.json()
                    self._access_token = data.get("access_token") or data.get("token")
                    if not self._access_token:
                        raise ApiAuthenticationError(
                            "No access_token in auth response",
                            details={"response_keys": list(data.keys())}
                        )
                    logger.info("Successfully obtained access token")
                    return self._access_token
                except ValueError as e:
                    raise ApiClientError(
                        "Invalid JSON in auth response",
                        status_code=response.status_code
                    ) from e

            elif response.status_code == 401:
                error_detail = self._extract_error_detail(response)
                logger.error(f"Authentication failed: {error_detail}")
                raise ApiAuthenticationError(
                    "Invalid client credentials",
                    details={"error": error_detail}
                )

            else:
                error_detail = self._extract_error_detail(response)
                logger.error(f"Auth request failed with status {response.status_code}: {error_detail}")
                raise ApiClientError(
                    f"Authentication request failed: {error_detail}",
                    status_code=response.status_code
                )

        except requests.exceptions.Timeout as e:
            logger.error(f"Auth request timeout: {e}")
            raise ApiClientError(
                f"Auth request timed out after {self.timeout} seconds"
            ) from e

        except requests.exceptions.ConnectionError as e:
            logger.error(f"Auth connection error: {e}")
            raise ApiClientError(
                f"Failed to connect to auth endpoint: {self.AUTH_ENDPOINT}"
            ) from e

        except requests.exceptions.RequestException as e:
            logger.error(f"Auth request error: {e}")
            raise ApiClientError(f"Auth request failed: {str(e)}") from e

    def _get_auth_headers(self) -> Dict[str, str]:
        """Get authentication headers with Bearer token for API requests.

        Automatically authenticates if no token is cached.

        Returns:
            Dictionary with Bearer token and content type headers.

        Raises:
            ApiAuthenticationError: If authentication fails.
        """
        if not self._access_token:
            self.authenticate()

        return {
            "Authorization": f"Bearer {self._access_token}",
            "Accept": "application/json",
            "Content-Type": "application/json"
        }

    def _make_request(
        self,
        method: str,
        endpoint: str,
        params: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Make an HTTP request to the API with error handling.

        Args:
            method: HTTP method (GET, POST, etc.).
            endpoint: API endpoint path.
            params: Optional query parameters.

        Returns:
            Parsed JSON response as dictionary.

        Raises:
            ApiAuthenticationError: If authentication fails.
            ApiResourceNotFoundError: If resource is not found.
            ApiRateLimitError: If rate limit is exceeded.
            ApiClientError: For other API errors.
        """
        url = f"{self.base_url}{endpoint}"
        headers = self._get_auth_headers()

        logger.debug(f"Making {method} request to {endpoint}")

        try:
            response = self._session.request(
                method=method,
                url=url,
                headers=headers,
                params=params,
                timeout=self.timeout
            )

            return self._handle_response(response, endpoint)

        except requests.exceptions.Timeout as e:
            logger.error(f"Request timeout for {endpoint}: {e}")
            raise ApiClientError(
                f"Request timed out after {self.timeout} seconds",
                details={"endpoint": endpoint}
            ) from e

        except requests.exceptions.ConnectionError as e:
            logger.error(f"Connection error for {endpoint}: {e}")
            raise ApiClientError(
                "Failed to connect to Epsilon API",
                details={"endpoint": endpoint}
            ) from e

        except requests.exceptions.RequestException as e:
            logger.error(f"Request error for {endpoint}: {e}")
            raise ApiClientError(
                f"API request failed: {str(e)}",
                details={"endpoint": endpoint}
            ) from e

    def _handle_response(
        self,
        response: requests.Response,
        endpoint: str
    ) -> Dict[str, Any]:
        """Handle API response and raise appropriate exceptions.

        Args:
            response: The HTTP response object.
            endpoint: The endpoint that was called (for error context).

        Returns:
            Parsed JSON response.

        Raises:
            ApiAuthenticationError: For 401 responses.
            ApiResourceNotFoundError: For 404 responses.
            ApiRateLimitError: For 429 responses.
            ApiClientError: For other error responses.
        """
        status_code = response.status_code

        if status_code == 200:
            try:
                return response.json()
            except ValueError as e:
                raise ApiClientError(
                    "Invalid JSON response from API",
                    status_code=status_code
                ) from e

        # Handle error responses
        error_detail = self._extract_error_detail(response)

        if status_code == 401:
            logger.warning(f"Authentication failed for {endpoint}")
            raise ApiAuthenticationError(
                "Invalid client credentials",
                details={"endpoint": endpoint, "api_error": error_detail}
            )

        if status_code == 404:
            logger.warning(f"Resource not found: {endpoint}")
            raise ApiResourceNotFoundError(
                resource_type="resource",
                resource_id=endpoint,
                details={"api_error": error_detail}
            )

        if status_code == 429:
            retry_after = response.headers.get("Retry-After")
            retry_seconds = int(retry_after) if retry_after else None
            logger.warning(f"Rate limit exceeded for {endpoint}")
            raise ApiRateLimitError(
                retry_after=retry_seconds,
                details={"endpoint": endpoint}
            )

        # Generic error for other status codes
        logger.error(f"API error {status_code} for {endpoint}: {error_detail}")
        raise ApiClientError(
            f"API returned error: {error_detail}",
            status_code=status_code,
            details={"endpoint": endpoint}
        )

    def _extract_error_detail(self, response: requests.Response) -> str:
        """Extract error detail from response.

        Args:
            response: The HTTP response object.

        Returns:
            Error message string.
        """
        try:
            error_json = response.json()
            return error_json.get("message") or error_json.get("error") or str(error_json)
        except (ValueError, KeyError):
            return response.text[:500] if response.text else "Unknown error"

    def get_archetype(
        self,
        dataset_id: str,
        archetype_id: str
    ) -> ArchetypeResponse:
        """Fetch archetype details from the Epsilon API.

        Fetches from two endpoints:
        1. /hub/coordinator/{dataset_id}/{archetype_id} - for tableReferences and dataObjects
        2. /hub/analysis/datasets/{dataset_id} - for properties (JSON Schema with group structure)

        Args:
            dataset_id: The dataset identifier.
            archetype_id: The archetype identifier.

        Returns:
            ArchetypeResponse containing table references, data objects, and properties.

        Raises:
            ApiAuthenticationError: If authentication fails.
            ApiResourceNotFoundError: If dataset or archetype not found.
            ApiClientError: For other API errors.
        """
        logger.info(f"Fetching archetype: dataset={dataset_id}, archetype={archetype_id}")

        # Fetch tableReferences, dataObjects, and properties from coordinator endpoint
        coordinator_endpoint = f"/hub/coordinator/{dataset_id}/{archetype_id}"

        try:
            response_data = self._make_request("GET", coordinator_endpoint)
            logger.info(f"Coordinator API response keys: {list(response_data.keys())}")

            archetype = ArchetypeResponse.model_validate(response_data)

            logger.info(
                f"Retrieved archetype with {len(archetype.tableReferences)} tables, "
                f"{len(archetype.dataObjects)} data objects, "
                f"and {len(archetype.properties) if archetype.properties else 0} property groups"
            )

            return archetype

        except ApiResourceNotFoundError:
            raise ApiResourceNotFoundError(
                resource_type="archetype",
                resource_id=f"{dataset_id}/{archetype_id}"
            )

    def get_proxy_info(self, dataset_id: str) -> Dict[str, Any]:
        """Fetch proxy connection info from the Epsilon API.

        Args:
            dataset_id: The dataset identifier.

        Returns:
            Dictionary with proxy info (proxyId, proxyToken, assignedPort, status).

        Raises:
            ApiAuthenticationError: If authentication fails.
            ApiResourceNotFoundError: If dataset proxy not found.
            ApiClientError: For other API errors.
        """
        endpoint = f"/hub/proxy/{dataset_id}/info"
        logger.info(f"Fetching proxy info for dataset={dataset_id}")

        response_data = self._make_request("GET", endpoint)
        logger.info(f"Proxy info response keys: {list(response_data.keys())}")

        return response_data

    def clear_token(self) -> None:
        """Clear the cached access token.

        Use this to force re-authentication on the next API call,
        for example when the token has expired.
        """
        self._access_token = None
        logger.debug("Access token cleared")

    def close(self) -> None:
        """Close the underlying HTTP session.

        Should be called when the client is no longer needed
        to release resources.
        """
        self._access_token = None
        if self._session:
            self._session.close()
            logger.debug("API client session closed")

    def __enter__(self) -> "EpsilonApiClient":
        """Context manager entry."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """Context manager exit."""
        self.close()
