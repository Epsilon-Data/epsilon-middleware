"""Pydantic models for request/response validation.

This module defines all data models used throughout the application,
providing type safety and automatic validation.
"""

from typing import Dict, List, Optional, Any
from pydantic import BaseModel, Field, field_validator


class LambdaRequest(BaseModel):
    """Request model for Lambda invocation.

    Attributes:
        dataset_id: Unique identifier for the dataset.
        archetype_id: Unique identifier for the archetype.
        public_key: RSA public key for encrypting the response.

    Example:
        >>> request = LambdaRequest(
        ...     dataset_id="ds_123",
        ...     archetype_id="arch_456",
        ...     public_key="-----BEGIN PUBLIC KEY-----..."
        ... )
    """

    dataset_id: str = Field(
        ...,
        min_length=1,
        max_length=255,
        description="Unique identifier for the dataset"
    )
    archetype_id: str = Field(
        ...,
        min_length=1,
        max_length=255,
        description="Unique identifier for the archetype"
    )
    public_key: str = Field(
        ...,
        min_length=1,
        description="RSA public key for encrypting the CSV response"
    )

    @field_validator("dataset_id", "archetype_id")
    @classmethod
    def validate_not_empty(cls, v: str, info) -> str:
        """Ensure IDs are not just whitespace."""
        stripped = v.strip()
        if not stripped:
            raise ValueError(f"{info.field_name} cannot be empty or whitespace")
        return stripped

    @field_validator("public_key")
    @classmethod
    def validate_public_key(cls, v: str) -> str:
        """Ensure public key is not empty."""
        stripped = v.strip()
        if not stripped:
            raise ValueError("public_key cannot be empty or whitespace")
        return stripped


class ForeignKey(BaseModel):
    """Foreign key relationship definition.

    Attributes:
        referenceTable: The table being referenced (parent table).
        refColumns: Columns in the referenced table (typically primary key).
        keyColumns: Columns in the current table (foreign key columns).

    Example:
        >>> fk = ForeignKey(
        ...     referenceTable="public.patient",
        ...     refColumns=["id"],
        ...     keyColumns=["patient_id"]
        ... )
    """

    referenceTable: str = Field(
        ...,
        alias="referenceTable",
        description="The table being referenced"
    )
    refColumns: List[str] = Field(
        ...,
        alias="refColumns",
        min_length=1,
        description="Columns in the referenced table"
    )
    keyColumns: List[str] = Field(
        ...,
        alias="keyColumns",
        min_length=1,
        description="Foreign key columns in the current table"
    )

    @field_validator("refColumns", "keyColumns")
    @classmethod
    def validate_columns_not_empty(cls, v: List[str]) -> List[str]:
        """Ensure column lists contain non-empty strings."""
        if not all(col.strip() for col in v):
            raise ValueError("Column names cannot be empty")
        return [col.strip() for col in v]

    model_config = {"populate_by_name": True}


class TableReference(BaseModel):
    """Table reference with schema and foreign key information.

    Attributes:
        db: Database/schema name.
        foreignKeys: List of foreign key relationships.

    Example:
        >>> table_ref = TableReference(
        ...     db="public",
        ...     foreignKeys=[
        ...         ForeignKey(
        ...             referenceTable="public.patient",
        ...             refColumns=["id"],
        ...             keyColumns=["patient_id"]
        ...         )
        ...     ]
        ... )
    """

    db: str = Field(..., description="Database/schema name")
    foreignKeys: List[ForeignKey] = Field(
        default_factory=list,
        alias="foreignKeys",
        description="List of foreign key relationships"
    )

    model_config = {"populate_by_name": True}


class DataObject(BaseModel):
    """Data object definition mapping a column to a label.

    Attributes:
        label: Human-readable label for the column.
        table: Fully qualified table name (schema.table).
        column: Column name in the table.

    Example:
        >>> data_obj = DataObject(
        ...     label="Age",
        ...     table="public.patient",
        ...     column="age"
        ... )
    """

    label: str = Field(..., min_length=1, description="Human-readable label")
    table: str = Field(..., min_length=1, description="Fully qualified table name")
    column: str = Field(..., min_length=1, description="Column name")

    @field_validator("label", "table", "column")
    @classmethod
    def validate_not_empty(cls, v: str) -> str:
        """Ensure values are not just whitespace."""
        stripped = v.strip()
        if not stripped:
            raise ValueError("Value cannot be empty or whitespace")
        return stripped


class ArchetypeResponse(BaseModel):
    """Response model for archetype details from Epsilon API.

    Attributes:
        tableReferences: Dictionary mapping table names to their references.
        dataObjects: Dictionary mapping object names to their definitions.
        properties: JSON Schema properties defining the nested group structure.

    Example:
        >>> response = ArchetypeResponse(
        ...     tableReferences={"public.patient": TableReference(db="public", foreignKeys=[])},
        ...     dataObjects={"age": DataObject(label="Age", table="public.patient", column="age")}
        ... )
    """

    tableReferences: Dict[str, TableReference] = Field(
        ...,
        alias="tableReferences",
        description="Table reference definitions"
    )
    dataObjects: Dict[str, DataObject] = Field(
        ...,
        alias="dataObjects",
        description="Data object definitions"
    )
    properties: Optional[Dict[str, Any]] = Field(
        default=None,
        description="JSON Schema properties defining nested group structure"
    )
    connectionType: Optional[str] = Field(
        default=None,
        description="Project connection type: CLOUD_CONNECT, DIRECT_DB, or PROXY"
    )
    proxyInfo: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Proxy connection info (only for PROXY projects)"
    )

    @field_validator("tableReferences")
    @classmethod
    def validate_table_references_not_empty(
        cls, v: Dict[str, TableReference]
    ) -> Dict[str, TableReference]:
        """Ensure at least one table reference exists."""
        if not v:
            raise ValueError("tableReferences cannot be empty")
        return v

    @field_validator("dataObjects")
    @classmethod
    def validate_data_objects_not_empty(
        cls, v: Dict[str, DataObject]
    ) -> Dict[str, DataObject]:
        """Ensure at least one data object exists."""
        if not v:
            raise ValueError("dataObjects cannot be empty")
        return v

    model_config = {"populate_by_name": True}


class DatabaseCredentials(BaseModel):
    """Database credentials from Epsilon API.

    Attributes:
        name: Database name identifier.
        type: Database type (e.g., 'postgres').
        url: Database connection URL.
        username: Database username.
        password: Database password.

    Example:
        >>> creds = DatabaseCredentials(
        ...     name="epsilon",
        ...     type="postgres",
        ...     url="pg://postgres:postgres@localhost:5432/epsilon",
        ...     username="postgres",
        ...     password="secret"
        ... )
    """

    name: str = Field(..., min_length=1, description="Database name identifier")
    type: str = Field(..., min_length=1, description="Database type")
    url: str = Field(..., min_length=1, description="Database connection URL")
    username: str = Field(..., min_length=1, description="Database username")
    password: str = Field(..., min_length=1, description="Database password")
    ssl: bool = Field(default=False, description="Whether SSL is required")

    @property
    def host(self) -> str:
        """Extract host from URL."""
        return self._parse_url().get("host", "localhost")

    @property
    def port(self) -> int:
        """Extract port from URL."""
        return int(self._parse_url().get("port", 5432))

    @property
    def database(self) -> str:
        """Extract database name from URL."""
        return self._parse_url().get("database", self.name)

    def _parse_url(self) -> Dict[str, str]:
        """Parse the database URL to extract components.

        Handles URLs like: pg://user:pass@host:port/database
        Uses urllib.parse for robust parsing (handles special chars, IPv6, etc.)

        Returns:
            Dictionary with host, port, and database.
        """
        from urllib.parse import urlparse

        try:
            parsed = urlparse(self.url)

            # Extract database name from path (remove leading slash)
            database = parsed.path.lstrip('/') if parsed.path else self.name

            return {
                "host": parsed.hostname or "localhost",
                "port": str(parsed.port or 5432),
                "database": database or self.name
            }
        except Exception:
            # Fallback to defaults if parsing fails
            return {
                "host": "localhost",
                "port": "5432",
                "database": self.name
            }

    def get_connection_string(self) -> str:
        """Generate PostgreSQL connection string (masked for logging).

        Returns:
            PostgreSQL connection string with password masked.
        """
        return (
            f"postgresql://{self.username}:****@"
            f"{self.host}:{self.port}/{self.database}"
        )

    model_config = {"populate_by_name": True}


class ProxyInfo(BaseModel):
    """Proxy connection info returned for proxy mode.

    Attributes:
        proxyId: Unique identifier for the proxy instance.
        proxyToken: Authentication token for the proxy connection.
        assignedPort: Network port assigned to this proxy.
        status: Current status of the proxy (e.g., 'ready', 'pending').
    """

    proxyId: str = Field(..., min_length=1, description="Unique identifier for the proxy instance")
    proxyToken: str = Field(..., min_length=1, description="Authentication token for the proxy connection")
    assignedPort: int = Field(..., ge=1, le=65535, description="Network port assigned to this proxy")
    status: str = Field(..., min_length=1, description="Current status of the proxy")


class LambdaResponse(BaseModel):
    """Response model for Lambda function.

    Attributes:
        statusCode: HTTP status code.
        body: Response body (CSV content or error message).
        headers: Response headers.
        isBase64Encoded: Whether body is base64 encoded.

    Example:
        >>> response = LambdaResponse(
        ...     statusCode=200,
        ...     body="col1,col2\\nval1,val2",
        ...     headers={"Content-Type": "text/csv"}
        ... )
    """

    statusCode: int = Field(..., ge=100, le=599, description="HTTP status code")
    body: str = Field(..., description="Response body")
    headers: Dict[str, str] = Field(
        default_factory=lambda: {
            "Content-Type": "text/csv",
            "Content-Disposition": "attachment; filename=data.csv"
        },
        description="Response headers"
    )
    isBase64Encoded: bool = Field(
        default=False,
        description="Whether body is base64 encoded"
    )

    @classmethod
    def success(cls, csv_content: str) -> "LambdaResponse":
        """Create a successful response with CSV content.

        Args:
            csv_content: The CSV data to return.

        Returns:
            LambdaResponse configured for CSV download.
        """
        return cls(
            statusCode=200,
            body=csv_content,
            headers={
                "Content-Type": "text/csv; charset=utf-8",
                "Content-Disposition": "attachment; filename=data.csv"
            }
        )

    @classmethod
    def error(
        cls,
        status_code: int,
        message: str,
        details: Optional[Dict[str, Any]] = None
    ) -> "LambdaResponse":
        """Create an error response.

        Args:
            status_code: HTTP status code.
            message: Error message.
            details: Optional error details.

        Returns:
            LambdaResponse configured for JSON error.
        """
        import json
        error_body = {"error": message}
        if details:
            error_body["details"] = details

        return cls(
            statusCode=status_code,
            body=json.dumps(error_body),
            headers={"Content-Type": "application/json"}
        )

    model_config = {"populate_by_name": True}
