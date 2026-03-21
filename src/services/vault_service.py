"""
HashiCorp Vault service for retrieving database credentials.

Supports two authentication methods:
- Token auth: For local development (via env var or file)
- AWS IAM auth: For Lambda production
"""

import json
import logging
import os
from pathlib import Path
from typing import Optional

import requests

from src.exceptions.custom_exceptions import VaultError

logger = logging.getLogger(__name__)


class VaultService:
    """Service for interacting with HashiCorp Vault."""

    def __init__(
        self,
        vault_addr: str,
        vault_token: Optional[str] = None,
        vault_token_path: Optional[str] = None,
        aws_iam_role: Optional[str] = None,
        vault_namespace: Optional[str] = None,
        kv_mount_path: str = "connector",
        transit_key_name: str = "connector-db",
    ):
        """
        Initialize Vault service.

        Args:
            vault_addr: Vault server address (e.g., http://localhost:8200)
            vault_token: Vault token for token auth (local dev)
            vault_token_path: Path to file containing Vault token (for Vault agent)
            aws_iam_role: AWS IAM role name for AWS auth (Lambda)
            vault_namespace: Vault namespace (for Enterprise)
            kv_mount_path: KV v2 secrets engine mount path (default: "connector")
            transit_key_name: Name of the Transit engine key for decryption
        """
        self.vault_addr = vault_addr.rstrip("/")
        self.vault_token = vault_token
        self.vault_token_path = vault_token_path
        self.aws_iam_role = aws_iam_role
        self.vault_namespace = vault_namespace
        self.kv_mount_path = kv_mount_path.strip("/")
        self.transit_key_name = transit_key_name
        self._client_token: Optional[str] = None
        self._session = requests.Session()

    def __enter__(self):
        """Context manager entry."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit - close session."""
        self._session.close()
        return False

    def close(self):
        """Explicitly close the session."""
        self._session.close()

    def _get_headers(self) -> dict:
        """Get request headers with auth token."""
        headers = {"Content-Type": "application/json"}

        token = self._client_token or self.vault_token
        if token:
            headers["X-Vault-Token"] = token

        if self.vault_namespace:
            headers["X-Vault-Namespace"] = self.vault_namespace

        return headers

    def _read_token_from_file(self) -> Optional[str]:
        """Read Vault token from file (for Vault agent)."""
        if not self.vault_token_path:
            return None

        token_path = Path(self.vault_token_path)
        if not token_path.exists():
            logger.warning(f"Token file not found: {self.vault_token_path}")
            return None

        try:
            token = token_path.read_text().strip()
            if not token:
                logger.warning(f"Empty token file: {self.vault_token_path}")
                return None
            return token
        except Exception as e:
            logger.warning(f"Failed to read token file: {e}")
            return None

    def authenticate(self) -> None:
        """
        Authenticate with Vault using available method.

        Priority:
        1. If vault_token is set, use token auth
        2. If vault_token_path is set, read token from file (Vault agent)
        3. If aws_iam_role is set, use AWS IAM auth
        """
        if self.vault_token:
            logger.info("Using token authentication (from env)")
            self._client_token = self.vault_token
            return

        file_token = self._read_token_from_file()
        if file_token:
            logger.info("Using token authentication (from file)")
            self._client_token = file_token
            return

        if self.aws_iam_role:
            logger.info("Using AWS IAM authentication")
            self._authenticate_aws_iam()
            return

        raise VaultError("No authentication method configured. Set VAULT_TOKEN, VAULT_TOKEN_PATH, or VAULT_AWS_IAM_ROLE")

    def _authenticate_aws_iam(self) -> None:
        """Authenticate using AWS IAM auth method."""
        try:
            import boto3
            from botocore.auth import SigV4Auth
            from botocore.awsrequest import AWSRequest

            logger.warning("=" * 50)
            logger.warning("AWS IAM AUTHENTICATION DEBUG")
            logger.warning("=" * 50)
            logger.warning(f"Vault Role: {self.aws_iam_role}")
            logger.warning(f"Vault Address: {self.vault_addr}")
            logger.warning(f"Vault Namespace: {self.vault_namespace}")

            session = boto3.Session()
            credentials = session.get_credentials()

            # For global STS endpoint, sign with us-east-1
            region = "ap-southeast-2"
            logger.warning(f"AWS_REGION env: {os.environ.get('AWS_REGION')}")
            logger.warning(f"AWS_DEFAULT_REGION env: {os.environ.get('AWS_DEFAULT_REGION')}")
            logger.warning(f"Using signing region: {region} (for global STS endpoint)")

            if credentials:
                frozen_creds = credentials.get_frozen_credentials()
                logger.info(f"AWS Access Key ID: {frozen_creds.access_key[:8]}...{frozen_creds.access_key[-4:]}")
                logger.info(f"AWS Session Token exists: {bool(frozen_creds.token)}")
            else:
                logger.error("No AWS credentials found!")
                raise VaultError("No AWS credentials available")

            # Use regional us-east-1 STS endpoint
            sts_url = "https://sts.ap-southeast-2.amazonaws.com"
            sts_body = "Action=GetCallerIdentity&Version=2011-06-15"

            logger.warning(f"STS URL: {sts_url}")
            logger.warning(f"STS Body: {sts_body}")

            request = AWSRequest(method="POST", url=sts_url, data=sts_body)
            request.headers["Content-Type"] = "application/x-www-form-urlencoded; charset=utf-8"

            SigV4Auth(credentials, "sts", region).add_auth(request)
            logger.warning("AWS request signed successfully")
            logger.warning(f"Signed headers keys: {list(request.headers.keys())}")

            iam_request_url = sts_url
            iam_request_body = sts_body
            iam_request_headers = json.dumps(dict(request.headers))

            auth_url = f"{self.vault_addr}/v1/auth/aws/login"

            logger.warning(f"Auth URL: {auth_url}")
            logger.warning(f"IAM Request URL (plain): {iam_request_url}")
            logger.warning(f"IAM Request URL (b64): {self._base64_encode(iam_request_url)}")

            payload = {
                "role": self.aws_iam_role,
                "iam_http_request_method": "POST",
                "iam_request_url": self._base64_encode(iam_request_url),
                "iam_request_body": self._base64_encode(iam_request_body),
                "iam_request_headers": self._base64_encode(iam_request_headers),
            }

            logger.warning(f"Payload role: {payload['role']}")
            logger.warning(f"Sending auth request to: {auth_url}")

            response = self._session.post(auth_url, json=payload, headers=self._get_headers())

            logger.info(f"Response status: {response.status_code}")
            if response.status_code != 200:
                logger.error(f"Vault auth failed with status {response.status_code}")
                logger.error(f"Response body: {response.text}")

            response.raise_for_status()

            data = response.json()
            logger.warning(f"Full Vault response: {json.dumps(data, indent=2)}")
            self._client_token = data["auth"]["client_token"]
            token_policies = data["auth"].get("policies", [])
            token_ttl = data["auth"].get("lease_duration", 0)

            logger.warning("=" * 50)
            logger.warning("AWS IAM AUTHENTICATION SUCCESSFUL!")
            logger.warning(f"  Policies: {token_policies}")
            logger.warning(f"  TTL: {token_ttl}s")
            logger.warning("=" * 50)

        except ImportError:
            raise VaultError("boto3 is required for AWS IAM authentication")
        except requests.RequestException as e:
            logger.error(f"AWS IAM auth request failed: {e}")
            raise VaultError(f"AWS IAM authentication failed: {e}")
        except KeyError as e:
            logger.error(f"Unexpected Vault response: {e}")
            raise VaultError(f"Unexpected Vault response format: {e}")

    @staticmethod
    def _base64_encode(data: str) -> str:
        """Base64 encode a string."""
        import base64

        return base64.b64encode(data.encode("utf-8")).decode("utf-8")

    def get_secret(self, path: str) -> dict:
        """
        Read a secret from Vault KV v2 engine.

        Args:
            path: Secret path (e.g., "projects/dataset123/db")

        Returns:
            Secret data dictionary
        """
        if not self._client_token and not self.vault_token:
            self.authenticate()

        # KV v2 uses /data/ prefix in the URL
        url = f"{self.vault_addr}/v1/{self.kv_mount_path}/data/{path}"

        try:
            response = self._session.get(url, headers=self._get_headers())
            response.raise_for_status()

            data = response.json()
            return data["data"]["data"]

        except requests.RequestException as e:
            raise VaultError(f"Failed to read secret from {path}: {e}")
        except KeyError as e:
            raise VaultError(f"Unexpected secret format at {path}: {e}")

    def decrypt_transit(self, ciphertext: str) -> str:
        """
        Decrypt data using Vault Transit engine.

        Args:
            ciphertext: Vault-encrypted ciphertext (vault:v1:...)

        Returns:
            Decrypted plaintext string
        """
        if not self._client_token and not self.vault_token:
            self.authenticate()

        url = f"{self.vault_addr}/v1/transit/decrypt/{self.transit_key_name}"

        try:
            payload = {"ciphertext": ciphertext}
            response = self._session.post(url, json=payload, headers=self._get_headers())
            response.raise_for_status()

            data = response.json()
            plaintext_b64 = data["data"]["plaintext"]

            import base64

            return base64.b64decode(plaintext_b64).decode("utf-8")

        except requests.RequestException as e:
            raise VaultError(f"Transit decryption failed: {e}")
        except KeyError as e:
            raise VaultError(f"Unexpected decrypt response format: {e}")

    def get_database_credentials(self, dataset_id: str) -> dict:
        """
        Get database credentials for a dataset.

        Reads from projects/{dataset_id}/db and decrypts if encrypted.

        Args:
            dataset_id: The dataset identifier

        Returns:
            Dictionary with database connection details
        """
        path = f"projects/{dataset_id}/db"
        logger.warning(f"Fetching database credentials from Vault: {path}")

        secret = self.get_secret(path)
        logger.warning(f"Raw secret keys: {list(secret.keys())}")

        if "ciphertext" in secret:
            logger.warning("Decrypting database credentials via Transit engine")
            decrypted = self.decrypt_transit(secret["ciphertext"])
            creds = json.loads(decrypted)
        else:
            creds = secret

        # Log credentials (mask password)
        safe_creds = {k: (v[:3] + "***" if k == "password" and v else v) for k, v in creds.items()}
        logger.warning(f"Database credentials: {json.dumps(safe_creds)}")
        return creds