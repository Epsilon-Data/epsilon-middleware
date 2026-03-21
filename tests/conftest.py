"""Pytest configuration and shared fixtures.

This module provides fixtures used across all test modules,
including mock data, settings, and common test utilities.
"""

import os
import pytest
from unittest.mock import MagicMock, patch

from src.config.settings import Settings
from src.models import (
    LambdaRequest,
    ArchetypeResponse,
    DatabaseCredentials,
    TableReference,
    DataObject,
    ForeignKey,
)


@pytest.fixture(autouse=True)
def mock_environment_variables(monkeypatch):
    """Set required environment variables for all tests."""
    monkeypatch.setenv("EPSILON_API_BASE_URL", "https://api.epsilon.test.com")
    monkeypatch.setenv("EPSILON_CLIENT_ID", "test_client_id")
    monkeypatch.setenv("EPSILON_CLIENT_SECRET", "test_client_secret")


@pytest.fixture
def settings() -> Settings:
    """Create test settings instance."""
    return Settings(
        epsilon_api_base_url="https://api.epsilon.test.com",
        epsilon_client_id="test_client_id",
        epsilon_client_secret="test_client_secret",
        api_timeout=30,
        api_max_retries=3,
        db_connection_timeout=10,
        db_query_timeout=120,
        vault_addr="http://localhost:8200",
        vault_token="test-vault-token",
        vault_kv_mount_path="connector",
        vault_transit_key="connector-db",
        log_level="DEBUG"
    )


TEST_PUBLIC_KEY = """-----BEGIN PUBLIC KEY-----
MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAorstrsK7TDfjxveUy5wG
H9yHRRR98hW9ZX807Uq24R7vwhQFzPgDiTilrZrvA18aCPXu+IpM8Fcp1yAhucw+
Z8cH/goB6HgqQ2RgwBfhU4GqgU8iFU+nlSLKRTzzRfST3+wb/JopzRdkg8+iGhUX
V2PZrImtb6ZfLYwCqjfIEUgIIpgwDX0r+vNQ4g5YM2RXPao4TPFihauM6n1LY96l
vucFascalRLJxq9sS+CsuQhLw2xy+WEG7nH4d0v6RYO31bMXqeciFQZeGJPnK/hB
h6/UyFoReAZ7p/CL5vQ6z4lrGabz0nXeSvAl2WygsHaQZVYS/4GQcIjK0N85E1WB
YQIDAQAB
-----END PUBLIC KEY-----"""


@pytest.fixture
def sample_lambda_request() -> LambdaRequest:
    """Create a sample Lambda request."""
    return LambdaRequest(
        dataset_id="ds_12345",
        archetype_id="arch_67890",
        public_key=TEST_PUBLIC_KEY
    )


@pytest.fixture
def sample_archetype_dict() -> dict:
    """Create a sample archetype response as dictionary (API format)."""
    return {
        "tableReferences": {
            "public.patient": {
                "db": "public",
                "foreignKeys": []
            },
            "public.vitals": {
                "db": "public",
                "foreignKeys": [
                    {
                        "referenceTable": "public.patient",
                        "refColumns": ["id"],
                        "keyColumns": ["patient_id"]
                    }
                ]
            }
        },
        "dataObjects": {
            "age": {
                "label": "Age",
                "table": "public.patient",
                "column": "age"
            },
            "bloodpressure": {
                "label": "BloodPressure",
                "table": "public.vitals",
                "column": "blood_pressure"
            }
        }
    }


@pytest.fixture
def sample_archetype_response(sample_archetype_dict) -> ArchetypeResponse:
    """Create a sample archetype response model."""
    return ArchetypeResponse.model_validate(sample_archetype_dict)


@pytest.fixture
def sample_credentials_dict() -> dict:
    """Create sample database credentials as dictionary."""
    return {
        "name": "testdb",
        "type": "postgres",
        "url": "pg://testuser:testpassword123@db.test.example.com:5432/testdb",
        "username": "testuser",
        "password": "testpassword123"
    }


@pytest.fixture
def sample_credentials(sample_credentials_dict) -> DatabaseCredentials:
    """Create sample database credentials model."""
    return DatabaseCredentials.model_validate(sample_credentials_dict)


@pytest.fixture
def complex_archetype_dict() -> dict:
    """Create a complex archetype with multiple tables and joins."""
    return {
        "tableReferences": {
            "public.patient": {
                "db": "public",
                "foreignKeys": []
            },
            "public.vitals": {
                "db": "public",
                "foreignKeys": [
                    {
                        "referenceTable": "public.patient",
                        "refColumns": ["id"],
                        "keyColumns": ["patient_id"]
                    }
                ]
            },
            "public.medications": {
                "db": "public",
                "foreignKeys": [
                    {
                        "referenceTable": "public.patient",
                        "refColumns": ["id"],
                        "keyColumns": ["patient_id"]
                    }
                ]
            },
            "public.lab_results": {
                "db": "public",
                "foreignKeys": [
                    {
                        "referenceTable": "public.vitals",
                        "refColumns": ["id"],
                        "keyColumns": ["vitals_id"]
                    }
                ]
            }
        },
        "dataObjects": {
            "patient_name": {
                "label": "PatientName",
                "table": "public.patient",
                "column": "name"
            },
            "blood_pressure": {
                "label": "BloodPressure",
                "table": "public.vitals",
                "column": "bp"
            },
            "medication_name": {
                "label": "Medication",
                "table": "public.medications",
                "column": "name"
            },
            "lab_value": {
                "label": "LabValue",
                "table": "public.lab_results",
                "column": "value"
            }
        }
    }


@pytest.fixture
def complex_archetype_response(complex_archetype_dict) -> ArchetypeResponse:
    """Create a complex archetype response model."""
    return ArchetypeResponse.model_validate(complex_archetype_dict)


@pytest.fixture
def single_table_archetype_dict() -> dict:
    """Create an archetype with only one table (no joins needed)."""
    return {
        "tableReferences": {
            "public.users": {
                "db": "public",
                "foreignKeys": []
            }
        },
        "dataObjects": {
            "user_id": {
                "label": "UserID",
                "table": "public.users",
                "column": "id"
            },
            "user_email": {
                "label": "Email",
                "table": "public.users",
                "column": "email"
            }
        }
    }


@pytest.fixture
def single_table_archetype_response(single_table_archetype_dict) -> ArchetypeResponse:
    """Create a single-table archetype response model."""
    return ArchetypeResponse.model_validate(single_table_archetype_dict)


@pytest.fixture
def sample_query_results() -> tuple:
    """Create sample database query results."""
    columns = ["Age", "BloodPressure"]
    rows = [
        (25, "120/80"),
        (35, "130/85"),
        (45, "140/90"),
        (None, "125/82"),
        (55, None),
    ]
    return rows, columns


@pytest.fixture
def mock_db_connection():
    """Create a mock database connection."""
    mock_conn = MagicMock()
    mock_cursor = MagicMock()

    mock_cursor.description = [
        ("Age", None, None, None, None, None, None),
        ("BloodPressure", None, None, None, None, None, None)
    ]
    mock_cursor.fetchall.return_value = [
        (25, "120/80"),
        (35, "130/85"),
    ]

    mock_conn.cursor.return_value.__enter__ = MagicMock(return_value=mock_cursor)
    mock_conn.cursor.return_value.__exit__ = MagicMock(return_value=False)

    return mock_conn, mock_cursor


@pytest.fixture
def mock_requests_session():
    """Create a mock requests session."""
    with patch("requests.Session") as mock_session_class:
        mock_session = MagicMock()
        mock_session_class.return_value = mock_session
        yield mock_session


@pytest.fixture
def lambda_event_direct() -> dict:
    """Create a direct Lambda invocation event."""
    return {
        "dataset_id": "ds_12345",
        "archetype_id": "arch_67890",
        "public_key": TEST_PUBLIC_KEY
    }


@pytest.fixture
def lambda_event_api_gateway() -> dict:
    """Create an API Gateway formatted Lambda event."""
    import json
    return {
        "body": json.dumps({
            "dataset_id": "ds_12345",
            "archetype_id": "arch_67890",
            "public_key": TEST_PUBLIC_KEY
        }),
        "httpMethod": "POST",
        "path": "/extract"
    }
