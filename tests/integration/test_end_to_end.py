"""Integration tests for end-to-end flow.

These tests verify the complete flow from Lambda event to CSV response,
with mocked external dependencies (API and database).
"""

import json
import pytest
from unittest.mock import MagicMock, patch

from src.handler import handler
from src.models import ArchetypeResponse, DatabaseCredentials


class TestEndToEndFlow:
    """End-to-end integration tests."""

    @pytest.fixture
    def mock_external_services(
        self,
        settings,
        sample_archetype_dict,
        sample_credentials_dict
    ):
        """Set up mocked external services."""
        with patch("src.handler.get_settings") as mock_settings, \
             patch("src.handler.EpsilonApiClient") as mock_api_class, \
             patch("src.handler.VaultService") as mock_vault_class, \
             patch("src.handler.DatabaseService") as mock_db_class:

            mock_settings.return_value = settings

            # Set up API client mock
            mock_api = MagicMock()
            mock_api.__enter__ = MagicMock(return_value=mock_api)
            mock_api.__exit__ = MagicMock(return_value=False)
            mock_api.get_archetype.return_value = ArchetypeResponse.model_validate(
                sample_archetype_dict
            )
            mock_api_class.return_value = mock_api

            # Set up Vault service mock
            mock_vault = MagicMock()
            mock_vault.__enter__ = MagicMock(return_value=mock_vault)
            mock_vault.__exit__ = MagicMock(return_value=False)
            mock_vault.get_database_credentials.return_value = sample_credentials_dict
            mock_vault_class.return_value = mock_vault

            # Set up database mock
            mock_db = MagicMock()
            mock_db.__enter__ = MagicMock(return_value=mock_db)
            mock_db.__exit__ = MagicMock(return_value=False)
            mock_db.execute_query.return_value = (
                [(25, "120/80"), (35, "130/85"), (45, "140/90")],
                ["Age", "BloodPressure"]
            )
            mock_db_class.return_value = mock_db

            yield {
                "settings": mock_settings,
                "api_client": mock_api,
                "api_class": mock_api_class,
                "vault_service": mock_vault,
                "vault_class": mock_vault_class,
                "db_service": mock_db,
                "db_class": mock_db_class
            }

    def test_full_flow_returns_encrypted_csv(
        self, mock_external_services, lambda_event_direct
    ):
        """Test complete flow returns encrypted CSV data."""
        response = handler(lambda_event_direct, None)

        assert response["statusCode"] == 200
        # Response body should be base64-encoded encrypted data
        assert isinstance(response["body"], str)
        assert len(response["body"]) > 0  # Should have encrypted data

    def test_full_flow_api_gateway_event(
        self, mock_external_services, lambda_event_api_gateway
    ):
        """Test flow with API Gateway formatted event."""
        response = handler(lambda_event_api_gateway, None)

        assert response["statusCode"] == 200

    def test_api_called_with_correct_params(
        self, mock_external_services, lambda_event_direct
    ):
        """Test API client called with correct parameters."""
        handler(lambda_event_direct, None)

        mock_api = mock_external_services["api_client"]
        mock_api.get_archetype.assert_called_once_with("ds_12345", "arch_67890")

        # Verify Vault was called for credentials
        mock_vault = mock_external_services["vault_service"]
        mock_vault.get_database_credentials.assert_called_once_with("ds_12345")

    def test_db_service_receives_generated_query(
        self, mock_external_services, lambda_event_direct
    ):
        """Test database receives generated SQL query."""
        handler(lambda_event_direct, None)

        mock_db = mock_external_services["db_service"]
        mock_db.execute_query.assert_called_once()

        # Verify query structure
        call_args = mock_db.execute_query.call_args
        query = call_args[0][0]

        assert "SELECT" in query
        assert "FROM" in query
        assert "public.patient" in query

    def test_response_contains_encrypted_data(
        self, mock_external_services, lambda_event_direct
    ):
        """Test response body contains encrypted data."""
        response = handler(lambda_event_direct, None)

        body = response["body"]
        # Should be base64-encoded encrypted string
        assert isinstance(body, str)
        assert len(body) > 100  # Encrypted data should be substantial
        # Should not contain plaintext CSV data
        assert "25" not in body
        assert "120/80" not in body

    def test_response_headers_for_json(
        self, mock_external_services, lambda_event_direct
    ):
        """Test response has correct headers for JSON response."""
        response = handler(lambda_event_direct, None)

        headers = response["headers"]
        assert "application/json" in headers["Content-Type"]


class TestErrorScenarios:
    """Tests for various error scenarios in the full flow."""

    @pytest.fixture
    def base_mocks(self, settings):
        """Set up base mocks for error testing."""
        with patch("src.handler.get_settings") as mock_settings:
            mock_settings.return_value = settings
            yield mock_settings

    def test_api_auth_failure_returns_401(
        self, base_mocks, lambda_event_direct
    ):
        """Test API authentication failure returns 401."""
        from src.exceptions import ApiAuthenticationError

        with patch("src.handler.EpsilonApiClient") as mock_api_class:
            mock_api = MagicMock()
            mock_api.__enter__ = MagicMock(return_value=mock_api)
            mock_api.__exit__ = MagicMock(return_value=False)
            mock_api.get_archetype.side_effect = ApiAuthenticationError()
            mock_api_class.return_value = mock_api

            response = handler(lambda_event_direct, None)

            assert response["statusCode"] == 401

    def test_archetype_not_found_returns_404(
        self, base_mocks, lambda_event_direct
    ):
        """Test archetype not found returns 404."""
        from src.exceptions import ApiResourceNotFoundError

        with patch("src.handler.EpsilonApiClient") as mock_api_class:
            mock_api = MagicMock()
            mock_api.__enter__ = MagicMock(return_value=mock_api)
            mock_api.__exit__ = MagicMock(return_value=False)
            mock_api.get_archetype.side_effect = ApiResourceNotFoundError(
                "archetype", "arch_67890"
            )
            mock_api_class.return_value = mock_api

            response = handler(lambda_event_direct, None)

            assert response["statusCode"] == 404

    def test_db_connection_failure_returns_503(
        self, base_mocks, sample_archetype_dict, sample_credentials_dict,
        lambda_event_direct
    ):
        """Test database connection failure returns 503."""
        from src.exceptions import DatabaseConnectionError

        with patch("src.handler.EpsilonApiClient") as mock_api_class, \
             patch("src.handler.VaultService") as mock_vault_class, \
             patch("src.handler.DatabaseService") as mock_db_class:

            # API succeeds
            mock_api = MagicMock()
            mock_api.__enter__ = MagicMock(return_value=mock_api)
            mock_api.__exit__ = MagicMock(return_value=False)
            mock_api.get_archetype.return_value = ArchetypeResponse.model_validate(
                sample_archetype_dict
            )
            mock_api_class.return_value = mock_api

            # Vault succeeds
            mock_vault = MagicMock()
            mock_vault.__enter__ = MagicMock(return_value=mock_vault)
            mock_vault.__exit__ = MagicMock(return_value=False)
            mock_vault.get_database_credentials.return_value = sample_credentials_dict
            mock_vault_class.return_value = mock_vault

            # DB fails
            mock_db = MagicMock()
            mock_db.__enter__ = MagicMock(side_effect=DatabaseConnectionError())
            mock_db_class.return_value = mock_db

            response = handler(lambda_event_direct, None)

            assert response["statusCode"] == 503

    def test_query_execution_failure_returns_500(
        self, base_mocks, sample_archetype_dict, sample_credentials_dict,
        lambda_event_direct
    ):
        """Test query execution failure returns 500."""
        from src.exceptions import DatabaseQueryError

        with patch("src.handler.EpsilonApiClient") as mock_api_class, \
             patch("src.handler.VaultService") as mock_vault_class, \
             patch("src.handler.DatabaseService") as mock_db_class:

            # API succeeds
            mock_api = MagicMock()
            mock_api.__enter__ = MagicMock(return_value=mock_api)
            mock_api.__exit__ = MagicMock(return_value=False)
            mock_api.get_archetype.return_value = ArchetypeResponse.model_validate(
                sample_archetype_dict
            )
            mock_api_class.return_value = mock_api

            # Vault succeeds
            mock_vault = MagicMock()
            mock_vault.__enter__ = MagicMock(return_value=mock_vault)
            mock_vault.__exit__ = MagicMock(return_value=False)
            mock_vault.get_database_credentials.return_value = sample_credentials_dict
            mock_vault_class.return_value = mock_vault

            # DB connect succeeds but query fails
            mock_db = MagicMock()
            mock_db.__enter__ = MagicMock(return_value=mock_db)
            mock_db.__exit__ = MagicMock(return_value=False)
            mock_db.execute_query.side_effect = DatabaseQueryError("Table not found")
            mock_db_class.return_value = mock_db

            response = handler(lambda_event_direct, None)

            assert response["statusCode"] == 500


class TestComplexArchetypes:
    """Tests with complex archetype schemas."""

    def test_multi_table_join_query(
        self, settings, complex_archetype_dict, sample_credentials_dict,
        lambda_event_direct
    ):
        """Test handling of complex multi-table archetypes."""
        with patch("src.handler.get_settings") as mock_settings, \
             patch("src.handler.EpsilonApiClient") as mock_api_class, \
             patch("src.handler.VaultService") as mock_vault_class, \
             patch("src.handler.DatabaseService") as mock_db_class:

            mock_settings.return_value = settings

            mock_api = MagicMock()
            mock_api.__enter__ = MagicMock(return_value=mock_api)
            mock_api.__exit__ = MagicMock(return_value=False)
            mock_api.get_archetype.return_value = ArchetypeResponse.model_validate(
                complex_archetype_dict
            )
            mock_api_class.return_value = mock_api

            mock_vault = MagicMock()
            mock_vault.__enter__ = MagicMock(return_value=mock_vault)
            mock_vault.__exit__ = MagicMock(return_value=False)
            mock_vault.get_database_credentials.return_value = sample_credentials_dict
            mock_vault_class.return_value = mock_vault

            mock_db = MagicMock()
            mock_db.__enter__ = MagicMock(return_value=mock_db)
            mock_db.__exit__ = MagicMock(return_value=False)
            mock_db.execute_query.return_value = (
                [("John", "120/80", "Aspirin", 5.5)],
                ["PatientName", "BloodPressure", "Medication", "LabValue"]
            )
            mock_db_class.return_value = mock_db

            response = handler(lambda_event_direct, None)

            assert response["statusCode"] == 200

            # Verify complex query was generated
            call_args = mock_db.execute_query.call_args
            query = call_args[0][0]

            # Should have multiple JOINs
            assert query.upper().count("JOIN") >= 3
