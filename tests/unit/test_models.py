"""Unit tests for Pydantic models.

Tests cover model validation, serialization, and edge cases.
"""

import json
import pytest
from pydantic import ValidationError as PydanticValidationError

from src.models import (
    LambdaRequest,
    ForeignKey,
    TableReference,
    DataObject,
    ArchetypeResponse,
    DatabaseCredentials,
    LambdaResponse,
)


class TestLambdaRequest:
    """Tests for LambdaRequest model."""

    def test_valid_request(self):
        """Test valid request creation."""
        request = LambdaRequest(
            dataset_id="ds_123",
            archetype_id="arch_456",
            public_key="-----BEGIN PUBLIC KEY-----\ntest\n-----END PUBLIC KEY-----"
        )

        assert request.dataset_id == "ds_123"
        assert request.archetype_id == "arch_456"
        assert request.public_key

    def test_request_strips_whitespace(self):
        """Test whitespace is stripped from IDs."""
        request = LambdaRequest(
            dataset_id="  ds_123  ",
            archetype_id="  arch_456  ",
            public_key="-----BEGIN PUBLIC KEY-----\ntest\n-----END PUBLIC KEY-----"
        )

        assert request.dataset_id == "ds_123"
        assert request.archetype_id == "arch_456"

    def test_empty_dataset_id_raises_error(self):
        """Test empty dataset_id raises validation error."""
        with pytest.raises(PydanticValidationError):
            LambdaRequest(dataset_id="", archetype_id="arch_123")

    def test_whitespace_only_dataset_id_raises_error(self):
        """Test whitespace-only dataset_id raises validation error."""
        with pytest.raises(PydanticValidationError):
            LambdaRequest(dataset_id="   ", archetype_id="arch_123")

    def test_missing_dataset_id_raises_error(self):
        """Test missing dataset_id raises validation error."""
        with pytest.raises(PydanticValidationError):
            LambdaRequest(archetype_id="arch_123")


class TestForeignKey:
    """Tests for ForeignKey model."""

    def test_valid_foreign_key(self):
        """Test valid foreign key creation."""
        fk = ForeignKey(
            referenceTable="public.users",
            refColumns=["id"],
            keyColumns=["user_id"]
        )

        assert fk.referenceTable == "public.users"
        assert fk.refColumns == ["id"]
        assert fk.keyColumns == ["user_id"]

    def test_multiple_columns(self):
        """Test foreign key with multiple columns."""
        fk = ForeignKey(
            referenceTable="public.composite",
            refColumns=["id1", "id2"],
            keyColumns=["fk1", "fk2"]
        )

        assert len(fk.refColumns) == 2
        assert len(fk.keyColumns) == 2

    def test_empty_columns_raises_error(self):
        """Test empty column lists raise validation error."""
        with pytest.raises(PydanticValidationError):
            ForeignKey(
                referenceTable="public.users",
                refColumns=[],
                keyColumns=["user_id"]
            )

    def test_columns_are_stripped(self):
        """Test column names are stripped of whitespace."""
        fk = ForeignKey(
            referenceTable="public.users",
            refColumns=["  id  "],
            keyColumns=["  user_id  "]
        )

        assert fk.refColumns == ["id"]
        assert fk.keyColumns == ["user_id"]


class TestTableReference:
    """Tests for TableReference model."""

    def test_valid_table_reference(self):
        """Test valid table reference creation."""
        ref = TableReference(
            db="public",
            foreignKeys=[]
        )

        assert ref.db == "public"
        assert ref.foreignKeys == []

    def test_table_reference_with_foreign_keys(self):
        """Test table reference with foreign keys."""
        fk = ForeignKey(
            referenceTable="public.users",
            refColumns=["id"],
            keyColumns=["user_id"]
        )
        ref = TableReference(
            db="public",
            foreignKeys=[fk]
        )

        assert len(ref.foreignKeys) == 1
        assert ref.foreignKeys[0].referenceTable == "public.users"


class TestDataObject:
    """Tests for DataObject model."""

    def test_valid_data_object(self):
        """Test valid data object creation."""
        obj = DataObject(
            label="UserName",
            table="public.users",
            column="name"
        )

        assert obj.label == "UserName"
        assert obj.table == "public.users"
        assert obj.column == "name"

    def test_empty_label_raises_error(self):
        """Test empty label raises validation error."""
        with pytest.raises(PydanticValidationError):
            DataObject(label="", table="public.users", column="name")

    def test_whitespace_values_are_stripped(self):
        """Test whitespace is stripped from values."""
        obj = DataObject(
            label="  UserName  ",
            table="  public.users  ",
            column="  name  "
        )

        assert obj.label == "UserName"
        assert obj.table == "public.users"
        assert obj.column == "name"


class TestArchetypeResponse:
    """Tests for ArchetypeResponse model."""

    def test_valid_archetype_response(self, sample_archetype_dict):
        """Test valid archetype response creation."""
        response = ArchetypeResponse.model_validate(sample_archetype_dict)

        assert "public.patient" in response.tableReferences
        assert "age" in response.dataObjects

    def test_empty_table_references_raises_error(self):
        """Test empty tableReferences raises validation error."""
        with pytest.raises(PydanticValidationError):
            ArchetypeResponse(
                tableReferences={},
                dataObjects={"age": DataObject(
                    label="Age",
                    table="public.users",
                    column="age"
                )}
            )

    def test_empty_data_objects_raises_error(self):
        """Test empty dataObjects raises validation error."""
        with pytest.raises(PydanticValidationError):
            ArchetypeResponse(
                tableReferences={"public.users": TableReference(
                    db="public",
                    foreignKeys=[]
                )},
                dataObjects={}
            )


class TestDatabaseCredentials:
    """Tests for DatabaseCredentials model."""

    def test_valid_credentials(self, sample_credentials_dict):
        """Test valid credentials creation."""
        creds = DatabaseCredentials.model_validate(sample_credentials_dict)

        assert creds.name == "testdb"
        assert creds.type == "postgres"
        assert creds.username == "testuser"
        assert creds.password == "testpassword123"
        # Properties parsed from URL
        assert creds.host == "db.test.example.com"
        assert creds.port == 5432
        assert creds.database == "testdb"

    def test_url_parsing(self):
        """Test URL parsing extracts host, port, database."""
        creds = DatabaseCredentials(
            name="mydb",
            type="postgres",
            url="pg://user:pass@myhost:5433/mydb",
            username="user",
            password="pass"
        )

        assert creds.host == "myhost"
        assert creds.port == 5433
        assert creds.database == "mydb"

    def test_url_parsing_default_port(self):
        """Test URL parsing uses default port when not specified."""
        creds = DatabaseCredentials(
            name="mydb",
            type="postgres",
            url="pg://user:pass@myhost/mydb",
            username="user",
            password="pass"
        )

        assert creds.host == "myhost"
        assert creds.port == 5432  # Default
        assert creds.database == "mydb"

    def test_connection_string_masks_password(self):
        """Test connection string masks password."""
        creds = DatabaseCredentials(
            name="test",
            type="postgres",
            url="pg://user:secret@localhost:5432/test",
            username="user",
            password="secret"
        )

        conn_str = creds.get_connection_string()

        assert "secret" not in conn_str
        assert "****" in conn_str


class TestLambdaResponse:
    """Tests for LambdaResponse model."""

    def test_success_response(self):
        """Test success response factory."""
        response = LambdaResponse.success("col1,col2\nval1,val2")

        assert response.statusCode == 200
        assert response.body == "col1,col2\nval1,val2"
        assert "text/csv" in response.headers["Content-Type"]

    def test_error_response(self):
        """Test error response factory."""
        response = LambdaResponse.error(
            status_code=404,
            message="Not found",
            details={"id": "123"}
        )

        assert response.statusCode == 404
        body = json.loads(response.body)
        assert body["error"] == "Not found"
        assert body["details"]["id"] == "123"

    def test_error_response_without_details(self):
        """Test error response without details."""
        response = LambdaResponse.error(
            status_code=500,
            message="Internal error"
        )

        assert response.statusCode == 500
        body = json.loads(response.body)
        assert "error" in body
        assert "details" not in body

    def test_response_model_dump(self):
        """Test response can be serialized."""
        response = LambdaResponse.success("data")
        result = response.model_dump()

        assert isinstance(result, dict)
        assert "statusCode" in result
        assert "body" in result
        assert "headers" in result

    def test_default_headers_for_csv(self):
        """Test default headers include CSV content type."""
        response = LambdaResponse(
            statusCode=200,
            body="csv,data"
        )

        assert "Content-Type" in response.headers
        assert "csv" in response.headers["Content-Type"].lower()
