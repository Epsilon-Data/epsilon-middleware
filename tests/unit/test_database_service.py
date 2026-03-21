"""Unit tests for DatabaseService.

Tests cover connection management, query execution, and error handling.
"""

import pytest
from unittest.mock import MagicMock, patch, PropertyMock
import psycopg2

from src.services.database_service import DatabaseService
from src.exceptions import DatabaseConnectionError, DatabaseQueryError


class TestDatabaseServiceInit:
    """Tests for DatabaseService initialization."""

    def test_init_with_credentials_and_settings(self, sample_credentials, settings):
        """Test service initializes with credentials and settings."""
        service = DatabaseService(sample_credentials, settings)

        assert service.credentials == sample_credentials
        assert service.connection_timeout == settings.db_connection_timeout
        assert service.query_timeout == settings.db_query_timeout
        assert service._connection is None

    def test_get_connection_params_returns_correct_values(
        self, sample_credentials, settings
    ):
        """Test connection parameters are correctly constructed."""
        service = DatabaseService(sample_credentials, settings)
        params = service._get_connection_params()

        assert params["host"] == sample_credentials.host
        assert params["port"] == sample_credentials.port
        assert params["database"] == sample_credentials.database
        assert params["user"] == sample_credentials.username
        assert params["password"] == sample_credentials.password


class TestDatabaseServiceConnect:
    """Tests for connection management."""

    def test_connect_success(self, sample_credentials, settings):
        """Test successful database connection."""
        service = DatabaseService(sample_credentials, settings)

        with patch("src.services.database_service.psycopg2.connect") as mock_connect:
            mock_conn = MagicMock()
            mock_conn.closed = False
            mock_connect.return_value = mock_conn

            service.connect()

            mock_connect.assert_called_once()
            assert service._connection is not None

    def test_connect_sets_autocommit(self, sample_credentials, settings):
        """Test connection sets autocommit mode."""
        service = DatabaseService(sample_credentials, settings)

        with patch("src.services.database_service.psycopg2.connect") as mock_connect:
            mock_conn = MagicMock()
            mock_conn.closed = False
            mock_connect.return_value = mock_conn

            service.connect()

            assert mock_conn.autocommit is True

    def test_connect_reuses_existing_connection(self, sample_credentials, settings):
        """Test connect reuses open connection."""
        service = DatabaseService(sample_credentials, settings)

        with patch("src.services.database_service.psycopg2.connect") as mock_connect:
            mock_conn = MagicMock()
            mock_conn.closed = False
            mock_connect.return_value = mock_conn

            service.connect()
            service.connect()  # Second call

            # Should only connect once
            assert mock_connect.call_count == 1

    def test_connect_operational_error_raises_connection_error(
        self, sample_credentials, settings
    ):
        """Test OperationalError raises DatabaseConnectionError."""
        service = DatabaseService(sample_credentials, settings)

        with patch("src.services.database_service.psycopg2.connect") as mock_connect:
            mock_connect.side_effect = psycopg2.OperationalError("Connection refused")

            with pytest.raises(DatabaseConnectionError) as exc_info:
                service.connect()

            assert "connect" in exc_info.value.message.lower()

    def test_connect_generic_error_raises_connection_error(
        self, sample_credentials, settings
    ):
        """Test generic psycopg2 error raises DatabaseConnectionError."""
        service = DatabaseService(sample_credentials, settings)

        with patch("src.services.database_service.psycopg2.connect") as mock_connect:
            mock_connect.side_effect = psycopg2.Error("Database error")

            with pytest.raises(DatabaseConnectionError):
                service.connect()


class TestDatabaseServiceDisconnect:
    """Tests for disconnection."""

    def test_disconnect_closes_connection(self, sample_credentials, settings):
        """Test disconnect closes the connection."""
        service = DatabaseService(sample_credentials, settings)

        with patch("src.services.database_service.psycopg2.connect") as mock_connect:
            mock_conn = MagicMock()
            mock_conn.closed = False
            mock_connect.return_value = mock_conn

            service.connect()
            service.disconnect()

            mock_conn.close.assert_called_once()
            assert service._connection is None

    def test_disconnect_safe_when_not_connected(self, sample_credentials, settings):
        """Test disconnect is safe when not connected."""
        service = DatabaseService(sample_credentials, settings)

        # Should not raise
        service.disconnect()

    def test_disconnect_handles_close_error(self, sample_credentials, settings):
        """Test disconnect handles errors during close."""
        service = DatabaseService(sample_credentials, settings)

        with patch("src.services.database_service.psycopg2.connect") as mock_connect:
            mock_conn = MagicMock()
            mock_conn.closed = False
            mock_conn.close.side_effect = Exception("Close failed")
            mock_connect.return_value = mock_conn

            service.connect()
            service.disconnect()  # Should not raise

            assert service._connection is None


class TestDatabaseServiceExecuteQuery:
    """Tests for query execution."""

    def test_execute_query_success(self, sample_credentials, settings):
        """Test successful query execution."""
        service = DatabaseService(sample_credentials, settings)

        with patch("src.services.database_service.psycopg2.connect") as mock_connect:
            mock_conn = MagicMock()
            mock_conn.closed = False
            mock_cursor = MagicMock()
            mock_cursor.description = [
                ("col1", None, None, None, None, None, None),
                ("col2", None, None, None, None, None, None)
            ]
            mock_cursor.fetchall.return_value = [(1, "a"), (2, "b")]
            mock_conn.cursor.return_value = mock_cursor
            mock_connect.return_value = mock_conn

            service.connect()
            rows, columns = service.execute_query("SELECT * FROM test")

            assert len(rows) == 2
            assert columns == ["col1", "col2"]

    def test_execute_query_with_parameters(self, sample_credentials, settings):
        """Test query execution with parameters."""
        service = DatabaseService(sample_credentials, settings)

        with patch("src.services.database_service.psycopg2.connect") as mock_connect:
            mock_conn = MagicMock()
            mock_conn.closed = False
            mock_cursor = MagicMock()
            mock_cursor.description = [("id", None, None, None, None, None, None)]
            mock_cursor.fetchall.return_value = [(1,)]
            mock_conn.cursor.return_value = mock_cursor
            mock_connect.return_value = mock_conn

            service.connect()
            service.execute_query(
                "SELECT * FROM test WHERE id = %s",
                (123,)
            )

            mock_cursor.execute.assert_called_once_with(
                "SELECT * FROM test WHERE id = %s",
                (123,)
            )

    def test_execute_query_not_connected_raises_error(
        self, sample_credentials, settings
    ):
        """Test execute_query raises error when not connected."""
        service = DatabaseService(sample_credentials, settings)

        with pytest.raises(DatabaseConnectionError) as exc_info:
            service.execute_query("SELECT 1")

        assert "not connected" in exc_info.value.message.lower()

    def test_execute_query_syntax_error_raises_query_error(
        self, sample_credentials, settings
    ):
        """Test syntax error raises DatabaseQueryError."""
        service = DatabaseService(sample_credentials, settings)

        with patch("src.services.database_service.psycopg2.connect") as mock_connect:
            mock_conn = MagicMock()
            mock_conn.closed = False
            mock_cursor = MagicMock()
            mock_cursor.execute.side_effect = psycopg2.errors.SyntaxError(
                "Syntax error"
            )
            mock_conn.cursor.return_value = mock_cursor
            mock_connect.return_value = mock_conn

            service.connect()

            with pytest.raises(DatabaseQueryError) as exc_info:
                service.execute_query("SELEC * FROM test")

            assert "syntax" in exc_info.value.message.lower()

    def test_execute_query_undefined_table_raises_query_error(
        self, sample_credentials, settings
    ):
        """Test undefined table raises DatabaseQueryError."""
        service = DatabaseService(sample_credentials, settings)

        with patch("src.services.database_service.psycopg2.connect") as mock_connect:
            mock_conn = MagicMock()
            mock_conn.closed = False
            mock_cursor = MagicMock()
            mock_cursor.execute.side_effect = psycopg2.errors.UndefinedTable(
                "Table not found"
            )
            mock_conn.cursor.return_value = mock_cursor
            mock_connect.return_value = mock_conn

            service.connect()

            with pytest.raises(DatabaseQueryError) as exc_info:
                service.execute_query("SELECT * FROM nonexistent")

            assert "table" in exc_info.value.message.lower()

    def test_execute_query_undefined_column_raises_query_error(
        self, sample_credentials, settings
    ):
        """Test undefined column raises DatabaseQueryError."""
        service = DatabaseService(sample_credentials, settings)

        with patch("src.services.database_service.psycopg2.connect") as mock_connect:
            mock_conn = MagicMock()
            mock_conn.closed = False
            mock_cursor = MagicMock()
            mock_cursor.execute.side_effect = psycopg2.errors.UndefinedColumn(
                "Column not found"
            )
            mock_conn.cursor.return_value = mock_cursor
            mock_connect.return_value = mock_conn

            service.connect()

            with pytest.raises(DatabaseQueryError) as exc_info:
                service.execute_query("SELECT bad_col FROM test")

            assert "column" in exc_info.value.message.lower()

    def test_execute_query_timeout_raises_query_error(
        self, sample_credentials, settings
    ):
        """Test query timeout raises DatabaseQueryError."""
        service = DatabaseService(sample_credentials, settings)

        with patch("src.services.database_service.psycopg2.connect") as mock_connect:
            mock_conn = MagicMock()
            mock_conn.closed = False
            mock_cursor = MagicMock()
            mock_cursor.execute.side_effect = psycopg2.errors.QueryCanceled(
                "Query timed out"
            )
            mock_conn.cursor.return_value = mock_cursor
            mock_connect.return_value = mock_conn

            service.connect()

            with pytest.raises(DatabaseQueryError) as exc_info:
                service.execute_query("SELECT * FROM large_table")

            assert "timed out" in exc_info.value.message.lower()


class TestDatabaseServiceTestConnection:
    """Tests for connection testing."""

    def test_test_connection_returns_true_when_connected(
        self, sample_credentials, settings
    ):
        """Test test_connection returns True for valid connection."""
        service = DatabaseService(sample_credentials, settings)

        with patch("src.services.database_service.psycopg2.connect") as mock_connect:
            mock_conn = MagicMock()
            mock_conn.closed = False
            mock_cursor = MagicMock()
            mock_conn.cursor.return_value = mock_cursor
            mock_connect.return_value = mock_conn

            service.connect()
            result = service.test_connection()

            assert result is True
            mock_cursor.execute.assert_called_with("SELECT 1")

    def test_test_connection_returns_false_on_error(
        self, sample_credentials, settings
    ):
        """Test test_connection returns False on error."""
        service = DatabaseService(sample_credentials, settings)

        with patch("src.services.database_service.psycopg2.connect") as mock_connect:
            mock_conn = MagicMock()
            mock_conn.closed = False
            mock_cursor = MagicMock()
            mock_cursor.execute.side_effect = Exception("Connection lost")
            mock_conn.cursor.return_value = mock_cursor
            mock_connect.return_value = mock_conn

            service.connect()
            result = service.test_connection()

            assert result is False


class TestDatabaseServiceContextManager:
    """Tests for context manager functionality."""

    def test_context_manager_connects_and_disconnects(
        self, sample_credentials, settings
    ):
        """Test context manager handles connection lifecycle."""
        with patch("src.services.database_service.psycopg2.connect") as mock_connect:
            mock_conn = MagicMock()
            mock_conn.closed = False
            mock_connect.return_value = mock_conn

            with DatabaseService(sample_credentials, settings) as service:
                assert service._connection is not None

            mock_conn.close.assert_called_once()

    def test_context_manager_disconnects_on_error(
        self, sample_credentials, settings
    ):
        """Test context manager disconnects even on error."""
        with patch("src.services.database_service.psycopg2.connect") as mock_connect:
            mock_conn = MagicMock()
            mock_conn.closed = False
            mock_connect.return_value = mock_conn

            try:
                with DatabaseService(sample_credentials, settings) as service:
                    raise ValueError("Test error")
            except ValueError:
                pass

            mock_conn.close.assert_called_once()
