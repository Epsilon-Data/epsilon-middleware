"""Database service for PostgreSQL operations.

This module provides a robust database service with connection pooling,
query execution, and proper resource management.
"""

import logging
from contextlib import contextmanager
from typing import List, Tuple, Any, Optional, Generator

import psycopg2
from psycopg2 import sql, pool
from psycopg2.extras import RealDictCursor

from src.config.settings import Settings
from src.exceptions import DatabaseConnectionError, DatabaseQueryError
from src.models import DatabaseCredentials


logger = logging.getLogger(__name__)


class DatabaseService:
    """Service for PostgreSQL database operations.

    Provides connection management and query execution with proper
    error handling and resource cleanup.

    Attributes:
        credentials: Database connection credentials.
        connection_timeout: Connection timeout in seconds.
        query_timeout: Query execution timeout in seconds.

    Example:
        >>> with DatabaseService(credentials, settings) as db:
        ...     results, columns = db.execute_query("SELECT * FROM users")
    """

    def __init__(
        self,
        credentials: DatabaseCredentials,
        settings: Settings
    ) -> None:
        """Initialize the database service.

        Args:
            credentials: Database connection credentials.
            settings: Application settings.
        """
        self.credentials = credentials
        self.connection_timeout = settings.db_connection_timeout
        self.query_timeout = settings.db_query_timeout
        self._connection: Optional[psycopg2.extensions.connection] = None

    def _get_connection_params(self) -> dict:
        """Get connection parameters dictionary.

        Returns:
            Dictionary of connection parameters.
        """
        host = self.credentials.host
        is_pooler = "-pooler" in (host or "")

        params = {
            "host": host,
            "port": self.credentials.port,
            "database": self.credentials.database,
            "user": self.credentials.username,
            "password": self.credentials.password,
            "connect_timeout": self.connection_timeout,
        }

        # SSL: use credentials ssl field, or check URL for sslmode
        if self.credentials.ssl or "sslmode=require" in self.credentials.url:
            params["sslmode"] = "require"

        # Neon/Supabase pooled connections don't support statement_timeout in options
        if not is_pooler:
            params["options"] = f"-c statement_timeout={self.query_timeout * 1000}"

        logger.info(
            f"[DB] Connection: host={host}, port={self.credentials.port}, "
            f"db={self.credentials.database}, ssl={params.get('sslmode', 'off')}, "
            f"pooler={is_pooler}, statement_timeout={'skip' if is_pooler else self.query_timeout}"
        )

        return params

    def connect(self) -> None:
        """Establish database connection.

        Raises:
            DatabaseConnectionError: If connection fails.
        """
        if self._connection is not None and not self._connection.closed:
            logger.debug("Reusing existing database connection")
            return

        logger.info(
            f"Connecting to database {self.credentials.database} "
            f"at {self.credentials.host}:{self.credentials.port}"
        )

        try:
            self._connection = psycopg2.connect(**self._get_connection_params())
            self._connection.autocommit = True
            logger.info("Database connection established successfully")

        except psycopg2.OperationalError as e:
            logger.error(f"Failed to connect to database: {e}")
            raise DatabaseConnectionError(
                f"Failed to connect to database: {str(e)}",
                details={
                    "host": self.credentials.host,
                    "port": self.credentials.port,
                    "database": self.credentials.database
                }
            ) from e

        except psycopg2.Error as e:
            logger.error(f"Database error during connection: {e}")
            raise DatabaseConnectionError(
                f"Database connection error: {str(e)}"
            ) from e

    def disconnect(self) -> None:
        """Close database connection.

        Safe to call even if not connected.
        """
        if self._connection is not None:
            try:
                self._connection.close()
                logger.debug("Database connection closed")
            except Exception as e:
                logger.warning(f"Error closing database connection: {e}")
            finally:
                self._connection = None

    @contextmanager
    def get_cursor(self) -> Generator[psycopg2.extensions.cursor, None, None]:
        """Get a database cursor with automatic cleanup.

        Yields:
            Database cursor.

        Raises:
            DatabaseConnectionError: If not connected.
        """
        if self._connection is None or self._connection.closed:
            raise DatabaseConnectionError("Not connected to database")

        cursor = self._connection.cursor()
        try:
            yield cursor
        finally:
            cursor.close()

    def execute_query(
        self,
        query: str,
        params: Optional[Tuple[Any, ...]] = None
    ) -> Tuple[List[Tuple[Any, ...]], List[str]]:
        """Execute a SQL query and return results.

        Args:
            query: SQL query string (can use %s placeholders).
            params: Optional tuple of query parameters.

        Returns:
            Tuple of (rows, column_names) where:
                - rows: List of tuples containing row data
                - column_names: List of column names

        Raises:
            DatabaseConnectionError: If not connected.
            DatabaseQueryError: If query execution fails.

        Example:
            >>> rows, columns = db.execute_query(
            ...     "SELECT * FROM users WHERE id = %s",
            ...     (user_id,)
            ... )
        """
        if self._connection is None or self._connection.closed:
            raise DatabaseConnectionError("Not connected to database")

        # Log query preview (truncated for security)
        query_preview = query[:100] + "..." if len(query) > 100 else query
        logger.debug(f"Executing query: {query_preview}")

        try:
            with self.get_cursor() as cursor:
                cursor.execute(query, params)

                # Get column names from cursor description
                if cursor.description:
                    column_names = [desc[0] for desc in cursor.description]
                else:
                    column_names = []

                # Fetch all results
                rows = cursor.fetchall()

                logger.info(f"Query returned {len(rows)} rows with {len(column_names)} columns")

                return list(rows), column_names

        except psycopg2.errors.QueryCanceled as e:
            logger.error(f"Query timeout: {e}")
            raise DatabaseQueryError(
                f"Query timed out after {self.query_timeout} seconds",
                query=query
            ) from e

        except psycopg2.errors.SyntaxError as e:
            logger.error(f"SQL syntax error: {e}")
            raise DatabaseQueryError(
                f"SQL syntax error: {str(e)}",
                query=query
            ) from e

        except psycopg2.errors.UndefinedTable as e:
            logger.error(f"Table not found: {e}")
            raise DatabaseQueryError(
                f"Table not found: {str(e)}",
                query=query
            ) from e

        except psycopg2.errors.UndefinedColumn as e:
            logger.error(f"Column not found: {e}")
            raise DatabaseQueryError(
                f"Column not found: {str(e)}",
                query=query
            ) from e

        except psycopg2.Error as e:
            logger.error(f"Database query error: {e}")
            raise DatabaseQueryError(
                f"Query execution failed: {str(e)}",
                query=query
            ) from e

    def test_connection(self) -> bool:
        """Test the database connection.

        Returns:
            True if connection is valid, False otherwise.
        """
        try:
            with self.get_cursor() as cursor:
                cursor.execute("SELECT 1")
                return True
        except Exception as e:
            logger.warning(f"Connection test failed: {e}")
            return False

    def __enter__(self) -> "DatabaseService":
        """Context manager entry - establishes connection."""
        self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """Context manager exit - closes connection."""
        self.disconnect()
