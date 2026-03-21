"""AWS Lambda handler for the Epsilon Middleware.

This module provides the Lambda entry point that orchestrates the entire
data extraction flow: API calls, query generation, database execution,
and CSV generation. Supports both legacy (Lambda fetches data) and
direct_db (enclave fetches data) modes.
"""

import json
import logging
from typing import Dict, Any, Optional

from src.config.settings import Settings, get_settings, configure_logging
from src.exceptions import (
    EpsilonMiddlewareError,
    ApiClientError,
    ApiAuthenticationError,
    ApiResourceNotFoundError,
    DatabaseConnectionError,
    DatabaseQueryError,
    QueryBuildError,
    CsvGenerationError,
    ValidationError,
    EncryptionError,
    VaultError,
)
from src.models import LambdaRequest, LambdaResponse, DatabaseCredentials, ProxyInfo
from src.services import (
    EpsilonApiClient,
    DatabaseService,
    QueryBuilder,
    CsvGenerator,
    EncryptionService,
)
from src.services.vault_service import VaultService
from src.services.ec2_service import handle_ec2_autostart


# Configure logging at module level for Lambda
logger = logging.getLogger(__name__)


def _is_eventbridge_event(event: Dict[str, Any]) -> bool:
    """Check if this is an EventBridge scheduled event."""
    return event.get("source") == "aws.events" or "detail-type" in event


def _get_request_body(event: Dict[str, Any]) -> Dict[str, Any]:
    """Extract the request body from Lambda event (API Gateway or direct)."""
    body = None
    if "body" in event:
        body = event["body"]
        if isinstance(body, str):
            try:
                body = json.loads(body)
            except json.JSONDecodeError:
                body = event
    if body is None:
        body = event
    return body


def _extract_request_params(event: Dict[str, Any]) -> LambdaRequest:
    """Extract and validate request parameters from Lambda event.

    Supports both direct invocation and API Gateway event formats.

    Args:
        event: Lambda event dictionary.

    Returns:
        Validated LambdaRequest.

    Raises:
        ValidationError: If required parameters are missing or invalid.
    """
    body = _get_request_body(event)

    # Extract parameters
    dataset_id = body.get("dataset_id")
    archetype_id = body.get("archetype_id")
    public_key = body.get("public_key")

    # Validate presence
    if not dataset_id:
        raise ValidationError(
            "Missing required parameter: dataset_id",
            field="dataset_id"
        )

    if not archetype_id:
        raise ValidationError(
            "Missing required parameter: archetype_id",
            field="archetype_id"
        )

    if not public_key:
        raise ValidationError(
            "Missing required parameter: public_key",
            field="public_key"
        )

    # Create and validate request model
    try:
        return LambdaRequest(
            dataset_id=dataset_id,
            archetype_id=archetype_id,
            public_key=public_key
        )
    except Exception as e:
        raise ValidationError(
            f"Invalid request parameters: {e}",
            details={"dataset_id": dataset_id, "archetype_id": archetype_id}
        )


def _build_error_response(error: Exception) -> Dict[str, Any]:
    """Build appropriate error response based on exception type.

    Args:
        error: The exception that occurred.

    Returns:
        Lambda response dictionary.
    """
    if isinstance(error, ValidationError):
        response = LambdaResponse.error(
            status_code=400,
            message=error.message,
            details=error.details
        )
    elif isinstance(error, ApiAuthenticationError):
        response = LambdaResponse.error(
            status_code=401,
            message="Authentication failed with Epsilon API",
            details={"error": error.message}
        )
    elif isinstance(error, ApiResourceNotFoundError):
        response = LambdaResponse.error(
            status_code=404,
            message=error.message,
            details=error.details
        )
    elif isinstance(error, ApiClientError):
        response = LambdaResponse.error(
            status_code=error.status_code or 502,
            message="Failed to communicate with Epsilon API",
            details={"error": error.message}
        )
    elif isinstance(error, DatabaseConnectionError):
        response = LambdaResponse.error(
            status_code=503,
            message="Database connection failed",
            details={"error": error.message}
        )
    elif isinstance(error, DatabaseQueryError):
        response = LambdaResponse.error(
            status_code=500,
            message="Database query failed",
            details={"error": error.message}
        )
    elif isinstance(error, QueryBuildError):
        response = LambdaResponse.error(
            status_code=400,
            message="Failed to build query from archetype",
            details={"error": error.message}
        )
    elif isinstance(error, CsvGenerationError):
        response = LambdaResponse.error(
            status_code=500,
            message="Failed to generate CSV output",
            details={"error": error.message}
        )
    elif isinstance(error, EncryptionError):
        response = LambdaResponse.error(
            status_code=400,
            message="Encryption failed",
            details={"error": error.message}
        )
    elif isinstance(error, VaultError):
        response = LambdaResponse.error(
            status_code=503,
            message="Failed to retrieve secrets from Vault",
            details={"error": error.message}
        )
    elif isinstance(error, EpsilonMiddlewareError):
        response = LambdaResponse.error(
            status_code=500,
            message=error.message,
            details=error.details
        )
    else:
        # Unexpected error - don't expose details
        logger.exception("Unexpected error occurred")
        response = LambdaResponse.error(
            status_code=500,
            message="An unexpected error occurred"
        )

    return response.model_dump()


def process_request(
    request: LambdaRequest,
    settings: Settings
) -> dict:
    """Process the data extraction request (legacy mode).

    Orchestrates the full flow: API calls, query building,
    database execution, CSV generation, and encryption.

    Args:
        request: Validated request parameters.
        settings: Application settings.

    Returns:
        Dictionary with encrypted CSV data.

    Raises:
        Various exceptions for different failure modes.
    """
    logger.info(
        f"Processing request: dataset_id={request.dataset_id}, "
        f"archetype_id={request.archetype_id}"
    )

    # Step 1: Get archetype details from API
    with EpsilonApiClient(settings) as api_client:
        archetype = api_client.get_archetype(
            request.dataset_id,
            request.archetype_id
        )

    # Step 2: Get database credentials from Vault
    with VaultService(
        vault_addr=settings.vault_addr,
        vault_token=settings.vault_token,
        vault_token_path=settings.vault_token_path,
        aws_iam_role=settings.vault_aws_iam_role,
        vault_namespace=settings.vault_namespace,
        kv_mount_path=settings.vault_kv_mount_path,
        transit_key_name=settings.vault_transit_key,
    ) as vault_service:
        vault_service.authenticate()
        creds_data = vault_service.get_database_credentials(request.dataset_id)
        credentials = DatabaseCredentials(**creds_data)

    # Step 3: Build SQL query
    query_builder = QueryBuilder(archetype, row_limit=settings.query_row_limit)
    query = query_builder.build_query()

    # Step 4: Execute query against database
    with DatabaseService(credentials, settings) as db_service:
        rows, columns = db_service.execute_query(query)

    # Step 5: Generate CSV
    csv_generator = CsvGenerator()
    csv_content = csv_generator.generate(rows, columns)

    logger.info(
        f"CSV generated: {len(rows)} rows, {len(csv_content)} bytes"
    )

    # Step 6: Encrypt CSV with public key for zero-trust transfer
    encryption_service = EncryptionService(request.public_key)
    encrypted_csv = encryption_service.encrypt_for_enclave(csv_content)

    logger.info(
        f"Request processed successfully: {len(rows)} rows, "
        f"encrypted size: {len(encrypted_csv)} bytes"
    )

    return encrypted_csv


def process_request_metadata_only(
    request: LambdaRequest,
    settings: Settings
) -> dict:
    """Process request in direct_db mode: return encrypted credentials + SQL query.

    The Lambda never touches the actual data. The enclave will connect
    to the database directly via tap0/gvforwarder.

    Args:
        request: Validated request parameters.
        settings: Application settings.

    Returns:
        Dictionary with encrypted_credentials and sql_query.
    """
    logger.info(
        f"Processing metadata-only request: dataset_id={request.dataset_id}, "
        f"archetype_id={request.archetype_id}"
    )

    # Step 1: Get archetype details from API
    with EpsilonApiClient(settings) as api_client:
        archetype = api_client.get_archetype(
            request.dataset_id,
            request.archetype_id
        )

    # Step 2: Get database credentials from Vault
    with VaultService(
        vault_addr=settings.vault_addr,
        vault_token=settings.vault_token,
        vault_token_path=settings.vault_token_path,
        aws_iam_role=settings.vault_aws_iam_role,
        vault_namespace=settings.vault_namespace,
        kv_mount_path=settings.vault_kv_mount_path,
        transit_key_name=settings.vault_transit_key,
    ) as vault_service:
        vault_service.authenticate()
        creds_data = vault_service.get_database_credentials(request.dataset_id)

    # Step 3: Build SQL query
    query_builder = QueryBuilder(archetype, row_limit=settings.query_row_limit)
    sql_query = query_builder.build_query()

    # Step 4: Encrypt credentials with enclave's public key
    creds_json = json.dumps(creds_data)
    encryption_service = EncryptionService(request.public_key)
    encrypted_credentials = encryption_service.encrypt_for_enclave(creds_json)

    logger.info(
        f"Metadata-only request processed: query length={len(sql_query)}, "
        f"encrypted credentials={len(encrypted_credentials)} chars"
    )

    return {
        "encrypted_credentials": encrypted_credentials,
        "sql_query": sql_query,
    }


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """AWS Lambda handler function.

    Main entry point for Lambda invocation. Routes between legacy mode
    (Lambda fetches data) and direct_db mode (enclave fetches data).

    Args:
        event: Lambda event containing request parameters.
        context: Lambda context object (unused but required by AWS).

    Returns:
        Lambda response dictionary.
    """
    # Initialize settings and logging
    try:
        settings = get_settings()
        configure_logging(settings)
    except Exception as e:
        logger.error(f"Failed to load settings: {e}")
        return LambdaResponse.error(
            status_code=500,
            message="Server configuration error"
        ).model_dump()

    logger.info("Lambda invocation started")
    logger.debug(f"Event: {json.dumps(event, default=str)[:500]}")

    # Route: EventBridge scheduled event -> EC2 auto-start
    if _is_eventbridge_event(event):
        logger.info("EventBridge trigger: checking for pending jobs...")
        result = handle_ec2_autostart(settings)
        logger.info(f"EC2 auto-start result: {result}")
        return {
            "statusCode": 200,
            "body": json.dumps(result)
        }

    try:
        # Determine mode from request body
        body = _get_request_body(event)
        mode = body.get("mode", "legacy")
        logger.info(f"Request mode: {mode}")

        # Extract and validate request
        request = _extract_request_params(event)

        # Fetch archetype (needed for all modes) — also returns connectionType + proxyInfo
        with EpsilonApiClient(settings) as api_client:
            archetype = api_client.get_archetype(
                request.dataset_id,
                request.archetype_id
            )

        # Auto-detect proxy mode from archetype response
        connection_type = getattr(archetype, 'connectionType', None) or 'CLOUD_CONNECT'
        if connection_type == "PROXY" and mode == "legacy":
            mode = "proxy"
            logger.info(f"Auto-detected proxy mode for dataset {request.dataset_id}")

        if mode == "direct_db":
            # Metadata-only: return encrypted credentials + SQL query
            result = process_request_metadata_only(request, settings)
            response_body = json.dumps({
                "success": True,
                "mode": "direct_db",
                "encrypted_credentials": result["encrypted_credentials"],
                "sql_query": result["sql_query"],
                "metadata": {
                    "dataset_id": request.dataset_id,
                    "archetype_id": request.archetype_id,
                }
            })
        elif mode == "proxy":
            # Proxy mode: build SQL query + return proxy connection info
            proxy_data = archetype.proxyInfo or {}

            # Build SQL query from archetype (same as legacy, but don't execute it)
            query_builder = QueryBuilder(archetype, row_limit=settings.query_row_limit)
            sql_query = query_builder.build_query()
            logger.info(f"Built SQL query for proxy: {len(sql_query)} chars")

            # Return proxy info with SQL query and identifiers (snake_case for coordinator)
            response_body = json.dumps({
                "success": True,
                "mode": "proxy",
                "proxy_info": {
                    "assigned_port": proxy_data.get("assignedPort"),
                    "proxy_token": proxy_data.get("proxyToken", ""),
                    "sql_query": sql_query,
                    "dataset_id": request.dataset_id,
                    "archetype_id": request.archetype_id,
                    "status": proxy_data.get("status", "UNKNOWN"),
                },
                "metadata": {
                    "dataset_id": request.dataset_id,
                    "archetype_id": request.archetype_id,
                }
            })
        else:
            # Legacy: fetch data, generate CSV, encrypt and return
            encrypted_data = process_request(request, settings)
            response_body = json.dumps({
                "success": True,
                "csv": encrypted_data,
                "metadata": {
                    "dataset_id": request.dataset_id,
                    "archetype_id": request.archetype_id,
                }
            })

        response = LambdaResponse(
            statusCode=200,
            body=response_body,
            headers={"Content-Type": "application/json"}
        )

        result = response.model_dump()
        logger.info(
            f"Lambda completed successfully: statusCode={result['statusCode']}, "
            f"bodyLength={len(result.get('body', ''))}, "
            f"headers={result.get('headers')}"
        )

        return result

    except Exception as e:
        logger.error(f"Request failed: {type(e).__name__}: {e}")
        error_result = _build_error_response(e)
        logger.error(
            f"Lambda returning error: statusCode={error_result.get('statusCode')}, "
            f"body={error_result.get('body', '')[:500]}"
        )
        return error_result


# For local testing
if __name__ == "__main__":
    # Example RSA public key for testing (2048-bit key)
    TEST_PUBLIC_KEY = """-----BEGIN PUBLIC KEY-----
MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAorstrsK7TDfjxveUy5wG
H9yHRRR98hW9ZX807Uq24R7vwhQFzPgDiTilrZrvA18aCPXu+IpM8Fcp1yAhucw+
Z8cH/goB6HgqQ2RgwBfhU4GqgU8iFU+nlSLKRTzzRfST3+wb/JopzRdkg8+iGhUX
V2PZrImtb6ZfLYwCqjfIEUgIIpgwDX0r+vNQ4g5YM2RXPao4TPFihauM6n1LY96l
vucFascalRLJxq9sS+CsuQhLw2xy+WEG7nH4d0v6RYO31bMXqeciFQZeGJPnK/hB
h6/UyFoReAZ7p/CL5vQ6z4lrGabz0nXeSvAl2WygsHaQZVYS/4GQcIjK0N85E1WB
YQIDAQAB
-----END PUBLIC KEY-----"""

    # Example test invocation
    test_event = {
        "dataset_id": "2a45cf39-85f5-4949-a6fd-0f85d334dc05",
        "archetype_id": "miMLjquFg2Jx",
        "public_key": TEST_PUBLIC_KEY
    }

    result = handler(test_event, None)
    print(json.dumps(result, indent=2))
