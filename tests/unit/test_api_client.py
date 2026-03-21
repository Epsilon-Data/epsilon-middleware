"""Unit tests for EpsilonApiClient.

Tests cover authentication, API calls, error handling, and retry logic.
"""

import pytest
from unittest.mock import MagicMock, patch, PropertyMock
import requests

from src.services.api_client import EpsilonApiClient
from src.exceptions import (
    ApiClientError,
    ApiAuthenticationError,
    ApiResourceNotFoundError,
    ApiRateLimitError,
)


class TestEpsilonApiClientInit:
    """Tests for EpsilonApiClient initialization."""

    def test_init_with_settings(self, settings):
        """Test client initializes correctly with settings."""
        client = EpsilonApiClient(settings)

        assert client.base_url == settings.epsilon_api_base_url
        assert client.AUTH_ENDPOINT == "/hub/coordinator/auth"
        assert client.client_id == settings.epsilon_client_id
        assert client.client_secret == settings.epsilon_client_secret
        assert client.timeout == settings.api_timeout
        assert client.max_retries == settings.api_max_retries

    def test_init_creates_session(self, settings):
        """Test client creates a requests session."""
        client = EpsilonApiClient(settings)

        assert client._session is not None
        assert client._access_token is None

    def test_auth_headers_includes_bearer_token(self, settings):
        """Test authentication headers contain Bearer token."""
        client = EpsilonApiClient(settings)
        client._access_token = "test_token_123"
        headers = client._get_auth_headers()

        assert headers["Authorization"] == "Bearer test_token_123"
        assert headers["Accept"] == "application/json"

    def test_auth_headers_calls_authenticate_if_no_token(self, settings):
        """Test _get_auth_headers authenticates if no token cached."""
        client = EpsilonApiClient(settings)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"access_token": "new_token"}

        with patch.object(client._session, "post", return_value=mock_response):
            headers = client._get_auth_headers()

        assert headers["Authorization"] == "Bearer new_token"


class TestEpsilonApiClientAuthenticate:
    """Tests for authenticate method."""

    def test_authenticate_success(self, settings):
        """Test successful authentication returns token."""
        client = EpsilonApiClient(settings)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"access_token": "test_token_abc"}

        with patch.object(client._session, "post", return_value=mock_response) as mock_post:
            token = client.authenticate()

        assert token == "test_token_abc"
        assert client._access_token == "test_token_abc"
        mock_post.assert_called_once()
        call_args = mock_post.call_args
        assert call_args.kwargs["json"]["clientId"] == settings.epsilon_client_id
        assert call_args.kwargs["json"]["clientSecret"] == settings.epsilon_client_secret

    def test_authenticate_uses_cached_token(self, settings):
        """Test authenticate returns cached token if available."""
        client = EpsilonApiClient(settings)
        client._access_token = "cached_token"

        with patch.object(client._session, "post") as mock_post:
            token = client.authenticate()

        assert token == "cached_token"
        mock_post.assert_not_called()

    def test_authenticate_handles_token_key_variation(self, settings):
        """Test authenticate handles 'token' key as alternative."""
        client = EpsilonApiClient(settings)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"token": "alt_token_xyz"}

        with patch.object(client._session, "post", return_value=mock_response):
            token = client.authenticate()

        assert token == "alt_token_xyz"

    def test_authenticate_invalid_credentials_raises_error(self, settings):
        """Test 401 response raises ApiAuthenticationError."""
        client = EpsilonApiClient(settings)

        mock_response = MagicMock()
        mock_response.status_code = 401
        mock_response.json.return_value = {"error": "Invalid credentials"}

        with patch.object(client._session, "post", return_value=mock_response):
            with pytest.raises(ApiAuthenticationError) as exc_info:
                client.authenticate()

        assert "invalid client credentials" in exc_info.value.message.lower()

    def test_authenticate_missing_token_in_response_raises_error(self, settings):
        """Test missing token in response raises ApiAuthenticationError."""
        client = EpsilonApiClient(settings)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"other_field": "value"}

        with patch.object(client._session, "post", return_value=mock_response):
            with pytest.raises(ApiAuthenticationError) as exc_info:
                client.authenticate()

        assert "no access_token" in exc_info.value.message.lower()

    def test_authenticate_timeout_raises_error(self, settings):
        """Test auth timeout raises ApiClientError."""
        client = EpsilonApiClient(settings)

        with patch.object(
            client._session,
            "post",
            side_effect=requests.exceptions.Timeout("Connection timed out")
        ):
            with pytest.raises(ApiClientError) as exc_info:
                client.authenticate()

        assert "timed out" in exc_info.value.message.lower()

    def test_authenticate_connection_error_raises_error(self, settings):
        """Test auth connection error raises ApiClientError."""
        client = EpsilonApiClient(settings)

        with patch.object(
            client._session,
            "post",
            side_effect=requests.exceptions.ConnectionError("Failed to connect")
        ):
            with pytest.raises(ApiClientError) as exc_info:
                client.authenticate()

        assert "connect" in exc_info.value.message.lower()

    def test_clear_token_clears_cached_token(self, settings):
        """Test clear_token removes cached access token."""
        client = EpsilonApiClient(settings)
        client._access_token = "some_token"

        client.clear_token()

        assert client._access_token is None


class TestEpsilonApiClientGetArchetype:
    """Tests for get_archetype method."""

    def test_get_archetype_success(self, settings, sample_archetype_dict):
        """Test successful archetype retrieval."""
        client = EpsilonApiClient(settings)
        client._access_token = "test_token"  # Pre-set token to skip auth

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = sample_archetype_dict

        with patch.object(client._session, "request", return_value=mock_response):
            archetype = client.get_archetype("ds_123", "arch_456")

        assert archetype is not None
        assert "public.patient" in archetype.tableReferences
        assert "age" in archetype.dataObjects

    def test_get_archetype_calls_correct_endpoint(self, settings, sample_archetype_dict):
        """Test get_archetype calls the correct API endpoint."""
        client = EpsilonApiClient(settings)
        client._access_token = "test_token"  # Pre-set token to skip auth

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = sample_archetype_dict

        with patch.object(client._session, "request", return_value=mock_response) as mock_request:
            client.get_archetype("ds_123", "arch_456")

        mock_request.assert_called_once()
        call_args = mock_request.call_args
        assert "/hub/coordinator/ds_123/arch_456" in call_args.kwargs["url"]
        assert call_args.kwargs["method"] == "GET"
        assert "Bearer test_token" in call_args.kwargs["headers"]["Authorization"]

    def test_get_archetype_not_found_raises_error(self, settings):
        """Test 404 response raises ApiResourceNotFoundError."""
        client = EpsilonApiClient(settings)
        client._access_token = "test_token"  # Pre-set token to skip auth

        mock_response = MagicMock()
        mock_response.status_code = 404
        mock_response.json.return_value = {"message": "Archetype not found"}

        with patch.object(client._session, "request", return_value=mock_response):
            with pytest.raises(ApiResourceNotFoundError) as exc_info:
                client.get_archetype("ds_123", "arch_invalid")

        assert "archetype" in exc_info.value.message.lower()

    def test_get_archetype_auth_error_raises_error(self, settings):
        """Test 401 response raises ApiAuthenticationError."""
        client = EpsilonApiClient(settings)
        client._access_token = "test_token"  # Pre-set token to skip auth

        mock_response = MagicMock()
        mock_response.status_code = 401
        mock_response.json.return_value = {"message": "Invalid credentials"}

        with patch.object(client._session, "request", return_value=mock_response):
            with pytest.raises(ApiAuthenticationError):
                client.get_archetype("ds_123", "arch_456")


class TestEpsilonApiClientErrorHandling:
    """Tests for error handling in API client."""

    def test_timeout_raises_api_client_error(self, settings):
        """Test request timeout raises ApiClientError."""
        client = EpsilonApiClient(settings)
        client._access_token = "test_token"  # Pre-set token to skip auth

        with patch.object(
            client._session,
            "request",
            side_effect=requests.exceptions.Timeout("Connection timed out")
        ):
            with pytest.raises(ApiClientError) as exc_info:
                client.get_archetype("ds_123", "arch_456")

        assert "timed out" in exc_info.value.message.lower()

    def test_connection_error_raises_api_client_error(self, settings):
        """Test connection error raises ApiClientError."""
        client = EpsilonApiClient(settings)
        client._access_token = "test_token"  # Pre-set token to skip auth

        with patch.object(
            client._session,
            "request",
            side_effect=requests.exceptions.ConnectionError("Failed to connect")
        ):
            with pytest.raises(ApiClientError) as exc_info:
                client.get_archetype("ds_123", "arch_456")

        assert "connect" in exc_info.value.message.lower()

    def test_rate_limit_raises_rate_limit_error(self, settings):
        """Test 429 response raises ApiRateLimitError."""
        client = EpsilonApiClient(settings)
        client._access_token = "test_token"  # Pre-set token to skip auth

        mock_response = MagicMock()
        mock_response.status_code = 429
        mock_response.headers = {"Retry-After": "60"}
        mock_response.json.return_value = {"message": "Rate limit exceeded"}

        with patch.object(client._session, "request", return_value=mock_response):
            with pytest.raises(ApiRateLimitError) as exc_info:
                client.get_archetype("ds_123", "arch_456")

        assert exc_info.value.retry_after == 60

    def test_invalid_json_response_raises_error(self, settings):
        """Test invalid JSON response raises ApiClientError."""
        client = EpsilonApiClient(settings)
        client._access_token = "test_token"  # Pre-set token to skip auth

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.side_effect = ValueError("Invalid JSON")

        with patch.object(client._session, "request", return_value=mock_response):
            with pytest.raises(ApiClientError) as exc_info:
                client.get_archetype("ds_123", "arch_456")

        assert "json" in exc_info.value.message.lower()

    def test_server_error_raises_api_client_error(self, settings):
        """Test 500 response raises ApiClientError."""
        client = EpsilonApiClient(settings)
        client._access_token = "test_token"  # Pre-set token to skip auth

        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_response.text = "Internal Server Error"
        mock_response.json.return_value = {"message": "Internal error"}

        with patch.object(client._session, "request", return_value=mock_response):
            with pytest.raises(ApiClientError) as exc_info:
                client.get_archetype("ds_123", "arch_456")

        assert exc_info.value.status_code == 500


class TestEpsilonApiClientContextManager:
    """Tests for context manager functionality."""

    def test_context_manager_enters_and_exits(self, settings):
        """Test client works as context manager."""
        with EpsilonApiClient(settings) as client:
            assert client is not None
            assert client._session is not None

    def test_context_manager_closes_session(self, settings):
        """Test context manager closes session on exit."""
        with patch.object(EpsilonApiClient, "close") as mock_close:
            with EpsilonApiClient(settings):
                pass
            mock_close.assert_called_once()

    def test_close_is_safe_to_call_multiple_times(self, settings):
        """Test close can be called multiple times safely."""
        client = EpsilonApiClient(settings)
        client.close()
        client.close()  # Should not raise
