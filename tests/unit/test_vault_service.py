"""Unit tests for VaultService."""

import base64
import json
from unittest.mock import MagicMock, patch

import pytest

from src.exceptions import VaultError
from src.services.vault_service import VaultService


class TestVaultServiceInit:
    """Tests for VaultService initialization."""

    def test_init_with_token(self):
        """Test initialization with token auth."""
        service = VaultService(
            vault_addr="http://localhost:8200",
            vault_token="test-token"
        )
        assert service.vault_addr == "http://localhost:8200"
        assert service.vault_token == "test-token"
        assert service.aws_iam_role is None

    def test_init_with_aws_iam_role(self):
        """Test initialization with AWS IAM role."""
        service = VaultService(
            vault_addr="http://localhost:8200",
            aws_iam_role="test-role"
        )
        assert service.aws_iam_role == "test-role"
        assert service.vault_token is None

    def test_init_strips_trailing_slash(self):
        """Test that trailing slash is stripped from vault_addr."""
        service = VaultService(
            vault_addr="http://localhost:8200/",
            vault_token="test-token"
        )
        assert service.vault_addr == "http://localhost:8200"

    def test_init_with_namespace(self):
        """Test initialization with namespace."""
        service = VaultService(
            vault_addr="http://localhost:8200",
            vault_token="test-token",
            vault_namespace="admin"
        )
        assert service.vault_namespace == "admin"


class TestVaultServiceAuthentication:
    """Tests for VaultService authentication."""

    def test_authenticate_with_token(self):
        """Test authentication with token (no-op, just sets client_token)."""
        service = VaultService(
            vault_addr="http://localhost:8200",
            vault_token="test-token"
        )
        service.authenticate()
        assert service._client_token == "test-token"

    def test_authenticate_no_method_raises_error(self):
        """Test authentication fails when no method is configured."""
        service = VaultService(vault_addr="http://localhost:8200")
        with pytest.raises(VaultError, match="No authentication method configured"):
            service.authenticate()


class TestVaultServiceGetSecret:
    """Tests for VaultService.get_secret."""

    @patch("requests.Session.get")
    def test_get_secret_success(self, mock_get):
        """Test successful secret retrieval."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "data": {
                "data": {
                    "name": "test-db",
                    "type": "postgres",
                    "url": "pg://localhost:5432/testdb",
                    "username": "testuser",
                    "password": "testpass"
                }
            }
        }
        mock_get.return_value = mock_response

        service = VaultService(
            vault_addr="http://localhost:8200",
            vault_token="test-token"
        )
        service.authenticate()

        secret = service.get_secret("projects/test-dataset/db")

        assert secret["name"] == "test-db"
        assert secret["username"] == "testuser"
        mock_get.assert_called_once()

    @patch("requests.Session.get")
    def test_get_secret_request_error(self, mock_get):
        """Test secret retrieval handles request errors."""
        import requests
        mock_get.side_effect = requests.RequestException("Connection failed")

        service = VaultService(
            vault_addr="http://localhost:8200",
            vault_token="test-token"
        )
        service.authenticate()

        with pytest.raises(VaultError, match="Failed to read secret"):
            service.get_secret("projects/test-dataset/db")


class TestVaultServiceDecryptTransit:
    """Tests for VaultService.decrypt_transit."""

    @patch("requests.Session.post")
    def test_decrypt_transit_success(self, mock_post):
        """Test successful Transit decryption."""
        plaintext = '{"username": "admin", "password": "secret"}'
        encoded_plaintext = base64.b64encode(plaintext.encode()).decode()

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "data": {
                "plaintext": encoded_plaintext
            }
        }
        mock_post.return_value = mock_response

        service = VaultService(
            vault_addr="http://localhost:8200",
            vault_token="test-token",
            transit_key_name="test-key"
        )
        service.authenticate()

        result = service.decrypt_transit("vault:v1:encrypteddata")

        assert result == plaintext
        mock_post.assert_called_once()
        call_args = mock_post.call_args
        assert "transit/decrypt/test-key" in call_args[0][0]

    @patch("requests.Session.post")
    def test_decrypt_transit_request_error(self, mock_post):
        """Test Transit decryption handles request errors."""
        import requests
        mock_post.side_effect = requests.RequestException("Connection failed")

        service = VaultService(
            vault_addr="http://localhost:8200",
            vault_token="test-token"
        )
        service.authenticate()

        with pytest.raises(VaultError, match="Transit decryption failed"):
            service.decrypt_transit("vault:v1:encrypteddata")


class TestVaultServiceGetDatabaseCredentials:
    """Tests for VaultService.get_database_credentials."""

    @patch("requests.Session.get")
    def test_get_database_credentials_unencrypted(self, mock_get):
        """Test retrieving unencrypted database credentials."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "data": {
                "data": {
                    "name": "test-db",
                    "type": "postgres",
                    "url": "pg://localhost:5432/testdb",
                    "username": "testuser",
                    "password": "testpass"
                }
            }
        }
        mock_get.return_value = mock_response

        service = VaultService(
            vault_addr="http://localhost:8200",
            vault_token="test-token"
        )
        service.authenticate()

        creds = service.get_database_credentials("test-dataset")

        assert creds["name"] == "test-db"
        assert creds["password"] == "testpass"
        mock_get.assert_called_once()
        assert "projects/test-dataset/db" in mock_get.call_args[0][0]

    @patch("requests.Session.post")
    @patch("requests.Session.get")
    def test_get_database_credentials_encrypted(self, mock_get, mock_post):
        """Test retrieving and decrypting encrypted database credentials."""
        creds_json = json.dumps({
            "name": "test-db",
            "type": "postgres",
            "url": "pg://localhost:5432/testdb",
            "username": "testuser",
            "password": "encrypted-secret"
        })
        encoded_creds = base64.b64encode(creds_json.encode()).decode()

        mock_get_response = MagicMock()
        mock_get_response.status_code = 200
        mock_get_response.json.return_value = {
            "data": {
                "data": {
                    "ciphertext": "vault:v1:encryptedcreds"
                }
            }
        }
        mock_get.return_value = mock_get_response

        mock_post_response = MagicMock()
        mock_post_response.status_code = 200
        mock_post_response.json.return_value = {
            "data": {
                "plaintext": encoded_creds
            }
        }
        mock_post.return_value = mock_post_response

        service = VaultService(
            vault_addr="http://localhost:8200",
            vault_token="test-token",
            transit_key_name="epsilon-key"
        )
        service.authenticate()

        creds = service.get_database_credentials("test-dataset")

        assert creds["name"] == "test-db"
        assert creds["password"] == "encrypted-secret"
        mock_get.assert_called_once()
        mock_post.assert_called_once()


class TestVaultServiceHeaders:
    """Tests for VaultService header generation."""

    def test_headers_include_token(self):
        """Test headers include X-Vault-Token."""
        service = VaultService(
            vault_addr="http://localhost:8200",
            vault_token="test-token"
        )
        service.authenticate()
        headers = service._get_headers()

        assert headers["X-Vault-Token"] == "test-token"
        assert headers["Content-Type"] == "application/json"

    def test_headers_include_namespace(self):
        """Test headers include X-Vault-Namespace when set."""
        service = VaultService(
            vault_addr="http://localhost:8200",
            vault_token="test-token",
            vault_namespace="admin/team1"
        )
        service.authenticate()
        headers = service._get_headers()

        assert headers["X-Vault-Namespace"] == "admin/team1"
