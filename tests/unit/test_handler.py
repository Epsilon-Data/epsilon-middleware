"""Unit tests for Lambda handler.

Tests cover request parsing, error handling, and response formatting.
"""

import json
import pytest
from unittest.mock import MagicMock, patch

from src.handler import handler, _extract_request_params, _build_error_response
from src.exceptions import (
    ValidationError,
    ApiAuthenticationError,
    ApiResourceNotFoundError,
    ApiClientError,
    DatabaseConnectionError,
    DatabaseQueryError,
    QueryBuildError,
    CsvGenerationError,
)


class TestExtractRequestParams:
    """Tests for request parameter extraction."""

    def test_extract_from_direct_invocation(self, lambda_event_direct):
        """Test extraction from direct Lambda invocation."""
        request = _extract_request_params(lambda_event_direct)

        assert request.dataset_id == "ds_12345"
        assert request.archetype_id == "arch_67890"

    def test_extract_from_api_gateway_event(self, lambda_event_api_gateway):
        """Test extraction from API Gateway event."""
        request = _extract_request_params(lambda_event_api_gateway)

        assert request.dataset_id == "ds_12345"
        assert request.archetype_id == "arch_67890"

    def test_extract_missing_dataset_id_raises_error(self):
        """Test missing dataset_id raises ValidationError."""
        event = {"archetype_id": "arch_123"}

        with pytest.raises(ValidationError) as exc_info:
            _extract_request_params(event)

        assert "dataset_id" in exc_info.value.message.lower()

    def test_extract_missing_archetype_id_raises_error(self):
        """Test missing archetype_id raises ValidationError."""
        event = {"dataset_id": "ds_123"}

        with pytest.raises(ValidationError) as exc_info:
            _extract_request_params(event)

        assert "archetype_id" in exc_info.value.message.lower()

    def test_extract_invalid_json_body_raises_error(self):
        """Test invalid JSON in body raises ValidationError."""
        event = {"body": "not valid json"}

        with pytest.raises(ValidationError) as exc_info:
            _extract_request_params(event)

        assert "json" in exc_info.value.message.lower()

    def test_extract_whitespace_dataset_id_raises_error(self):
        """Test whitespace-only dataset_id raises ValidationError."""
        event = {"dataset_id": "   ", "archetype_id": "arch_123", "public_key": "test-key"}

        with pytest.raises(ValidationError) as exc_info:
            _extract_request_params(event)

        assert "dataset_id" in str(exc_info.value.message).lower() or \
               "empty" in str(exc_info.value.message).lower()


class TestBuildErrorResponse:
    """Tests for error response building."""

    def test_validation_error_returns_400(self):
        """Test ValidationError returns 400 status."""
        error = ValidationError("Invalid input", field="test_field")

        response = _build_error_response(error)

        assert response["statusCode"] == 400
        body = json.loads(response["body"])
        assert "error" in body

    def test_auth_error_returns_401(self):
        """Test ApiAuthenticationError returns 401 status."""
        error = ApiAuthenticationError("Invalid credentials")

        response = _build_error_response(error)

        assert response["statusCode"] == 401

    def test_not_found_error_returns_404(self):
        """Test ApiResourceNotFoundError returns 404 status."""
        error = ApiResourceNotFoundError("dataset", "ds_123")

        response = _build_error_response(error)

        assert response["statusCode"] == 404

    def test_api_client_error_returns_502(self):
        """Test ApiClientError returns 502 status."""
        error = ApiClientError("Connection failed")

        response = _build_error_response(error)

        assert response["statusCode"] == 502

    def test_api_client_error_preserves_status_code(self):
        """Test ApiClientError preserves original status code."""
        error = ApiClientError("Server error", status_code=503)

        response = _build_error_response(error)

        assert response["statusCode"] == 503

    def test_db_connection_error_returns_503(self):
        """Test DatabaseConnectionError returns 503 status."""
        error = DatabaseConnectionError("Cannot connect")

        response = _build_error_response(error)

        assert response["statusCode"] == 503

    def test_db_query_error_returns_500(self):
        """Test DatabaseQueryError returns 500 status."""
        error = DatabaseQueryError("Query failed")

        response = _build_error_response(error)

        assert response["statusCode"] == 500

    def test_query_build_error_returns_400(self):
        """Test QueryBuildError returns 400 status."""
        error = QueryBuildError("Invalid schema")

        response = _build_error_response(error)

        assert response["statusCode"] == 400

    def test_csv_generation_error_returns_500(self):
        """Test CsvGenerationError returns 500 status."""
        error = CsvGenerationError("Generation failed")

        response = _build_error_response(error)

        assert response["statusCode"] == 500

    def test_unexpected_error_returns_500(self):
        """Test unexpected error returns 500 without details."""
        error = RuntimeError("Unexpected")

        response = _build_error_response(error)

        assert response["statusCode"] == 500
        body = json.loads(response["body"])
        assert "unexpected" in body["error"].lower()


class TestHandler:
    """Tests for the main handler function."""

    @patch("src.handler.get_settings")
    @patch("src.handler.process_request")
    def test_handler_success_returns_json(
        self, mock_process, mock_settings, settings, lambda_event_direct
    ):
        """Test successful handler returns JSON content (encrypted response)."""
        mock_settings.return_value = settings
        mock_process.return_value = "col1,col2\nval1,val2\n"

        response = handler(lambda_event_direct, None)

        assert response["statusCode"] == 200
        # Response body contains CSV content as JSON string
        assert "col1,col2" in response["body"]
        assert "application/json" in response["headers"]["Content-Type"]

    @patch("src.handler.get_settings")
    @patch("src.handler.process_request")
    def test_handler_sets_json_headers(
        self, mock_process, mock_settings, settings, lambda_event_direct
    ):
        """Test successful handler sets JSON headers for encrypted response."""
        mock_settings.return_value = settings
        mock_process.return_value = "data"

        response = handler(lambda_event_direct, None)

        assert response["headers"]["Content-Type"] == "application/json"

    @patch("src.handler.get_settings")
    def test_handler_validation_error_returns_400(
        self, mock_settings, settings
    ):
        """Test handler returns 400 for validation errors."""
        mock_settings.return_value = settings
        event = {}  # Missing required params

        response = handler(event, None)

        assert response["statusCode"] == 400

    @patch("src.handler.get_settings")
    @patch("src.handler.process_request")
    def test_handler_api_error_returns_error_response(
        self, mock_process, mock_settings, settings, lambda_event_direct
    ):
        """Test handler returns error response for API errors."""
        mock_settings.return_value = settings
        mock_process.side_effect = ApiResourceNotFoundError("dataset", "ds_123")

        response = handler(lambda_event_direct, None)

        assert response["statusCode"] == 404

    @patch("src.handler.get_settings")
    def test_handler_settings_error_returns_500(self, mock_settings):
        """Test handler returns 500 if settings fail to load."""
        mock_settings.side_effect = Exception("Config error")

        response = handler({}, None)

        assert response["statusCode"] == 500

    @patch("src.handler.get_settings")
    @patch("src.handler.process_request")
    def test_handler_unexpected_error_returns_500(
        self, mock_process, mock_settings, settings, lambda_event_direct
    ):
        """Test handler returns 500 for unexpected errors."""
        mock_settings.return_value = settings
        mock_process.side_effect = RuntimeError("Unexpected error")

        response = handler(lambda_event_direct, None)

        assert response["statusCode"] == 500


class TestHandlerIntegration:
    """Integration-style tests for handler flow."""

    @patch("src.handler.get_settings")
    @patch("src.handler.EpsilonApiClient")
    @patch("src.handler.VaultService")
    @patch("src.handler.DatabaseService")
    def test_handler_full_flow_mocked(
        self,
        mock_db_service_class,
        mock_vault_service_class,
        mock_api_client_class,
        mock_settings,
        settings,
        sample_archetype_dict,
        sample_credentials_dict,
        lambda_event_direct
    ):
        """Test handler with mocked services."""
        mock_settings.return_value = settings

        # Mock API client
        mock_api_client = MagicMock()
        mock_api_client.__enter__ = MagicMock(return_value=mock_api_client)
        mock_api_client.__exit__ = MagicMock(return_value=False)

        from src.models import ArchetypeResponse
        mock_api_client.get_archetype.return_value = ArchetypeResponse.model_validate(
            sample_archetype_dict
        )
        mock_api_client_class.return_value = mock_api_client

        # Mock Vault service
        mock_vault_service = MagicMock()
        mock_vault_service.__enter__ = MagicMock(return_value=mock_vault_service)
        mock_vault_service.__exit__ = MagicMock(return_value=False)
        mock_vault_service.get_database_credentials.return_value = sample_credentials_dict
        mock_vault_service_class.return_value = mock_vault_service

        # Mock database service
        mock_db_service = MagicMock()
        mock_db_service.__enter__ = MagicMock(return_value=mock_db_service)
        mock_db_service.__exit__ = MagicMock(return_value=False)
        mock_db_service.execute_query.return_value = (
            [(25, "120/80"), (30, "130/85")],
            ["Age", "BloodPressure"]
        )
        mock_db_service_class.return_value = mock_db_service

        response = handler(lambda_event_direct, None)

        assert response["statusCode"] == 200
        # Response should contain encrypted base64 data, not plaintext
        assert isinstance(response["body"], str)
        assert len(response["body"]) > 0

    @patch("src.handler.get_settings")
    @patch("src.handler.EpsilonApiClient")
    def test_handler_api_failure_propagates(
        self,
        mock_api_client_class,
        mock_settings,
        settings,
        lambda_event_direct
    ):
        """Test API failure is properly handled."""
        mock_settings.return_value = settings

        mock_api_client = MagicMock()
        mock_api_client.__enter__ = MagicMock(return_value=mock_api_client)
        mock_api_client.__exit__ = MagicMock(return_value=False)
        mock_api_client.get_archetype.side_effect = ApiAuthenticationError(
            "Invalid credentials"
        )
        mock_api_client_class.return_value = mock_api_client

        response = handler(lambda_event_direct, None)

        assert response["statusCode"] == 401


class TestHandlerResponseFormat:
    """Tests for response format compliance."""

    @patch("src.handler.get_settings")
    @patch("src.handler.process_request")
    def test_response_has_required_fields(
        self, mock_process, mock_settings, settings, lambda_event_direct
    ):
        """Test response has all required Lambda fields."""
        mock_settings.return_value = settings
        mock_process.return_value = "csv,data"

        response = handler(lambda_event_direct, None)

        assert "statusCode" in response
        assert "body" in response
        assert "headers" in response

    @patch("src.handler.get_settings")
    @patch("src.handler.process_request")
    def test_error_response_is_json(
        self, mock_process, mock_settings, settings, lambda_event_direct
    ):
        """Test error response body is valid JSON."""
        mock_settings.return_value = settings
        mock_process.side_effect = DatabaseQueryError("Query failed")

        response = handler(lambda_event_direct, None)

        # Should be valid JSON
        body = json.loads(response["body"])
        assert "error" in body
