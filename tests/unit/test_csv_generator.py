"""Unit tests for CsvGenerator.

Tests cover CSV generation, type conversion, and edge cases.
"""

import csv
import pytest
from datetime import datetime, date
from decimal import Decimal
from uuid import UUID

from src.services.csv_generator import CsvGenerator
from src.exceptions import CsvGenerationError


class TestCsvGeneratorInit:
    """Tests for CsvGenerator initialization."""

    def test_init_default_values(self):
        """Test generator initializes with default values."""
        generator = CsvGenerator()

        assert generator.delimiter == ","
        assert generator.quoting == csv.QUOTE_MINIMAL
        assert generator.include_header is True

    def test_init_custom_values(self):
        """Test generator accepts custom values."""
        generator = CsvGenerator(
            delimiter=";",
            quoting=csv.QUOTE_ALL,
            include_header=False
        )

        assert generator.delimiter == ";"
        assert generator.quoting == csv.QUOTE_ALL
        assert generator.include_header is False


class TestCsvGeneratorGenerate:
    """Tests for CSV generation."""

    def test_generate_basic_csv(self):
        """Test basic CSV generation."""
        generator = CsvGenerator()
        rows = [(1, "John", 30), (2, "Jane", 25)]
        columns = ["id", "name", "age"]

        csv_content = generator.generate(rows, columns)

        lines = csv_content.strip().split("\n")
        assert len(lines) == 3  # Header + 2 data rows
        assert lines[0] == "id,name,age"

    def test_generate_includes_header(self):
        """Test CSV includes header row."""
        generator = CsvGenerator(include_header=True)
        rows = [(1,), (2,)]
        columns = ["id"]

        csv_content = generator.generate(rows, columns)

        assert csv_content.startswith("id")

    def test_generate_excludes_header_when_disabled(self):
        """Test CSV excludes header when disabled."""
        generator = CsvGenerator(include_header=False)
        rows = [(1,), (2,)]
        columns = ["id"]

        csv_content = generator.generate(rows, columns)

        assert not csv_content.startswith("id")
        lines = csv_content.strip().split("\n")
        assert len(lines) == 2

    def test_generate_custom_delimiter(self):
        """Test CSV with custom delimiter."""
        generator = CsvGenerator(delimiter=";")
        rows = [(1, "John")]
        columns = ["id", "name"]

        csv_content = generator.generate(rows, columns)

        assert "id;name" in csv_content

    def test_generate_empty_rows_with_header(self):
        """Test CSV with no data rows."""
        generator = CsvGenerator()
        rows = []
        columns = ["id", "name"]

        csv_content = generator.generate(rows, columns)

        assert csv_content.strip() == "id,name"

    def test_generate_raises_error_without_columns(self):
        """Test generation fails without column headers."""
        generator = CsvGenerator()
        rows = [(1, 2)]
        columns = []

        with pytest.raises(CsvGenerationError) as exc_info:
            generator.generate(rows, columns)

        assert "column" in exc_info.value.message.lower()


class TestCsvGeneratorTypeConversion:
    """Tests for data type conversion."""

    def test_convert_none_to_empty_string(self):
        """Test None values become empty strings."""
        generator = CsvGenerator()

        result = generator._convert_value(None)

        assert result == ""

    def test_convert_boolean_true(self):
        """Test True converts to 'true'."""
        generator = CsvGenerator()

        result = generator._convert_value(True)

        assert result == "true"

    def test_convert_boolean_false(self):
        """Test False converts to 'false'."""
        generator = CsvGenerator()

        result = generator._convert_value(False)

        assert result == "false"

    def test_convert_integer(self):
        """Test integer conversion."""
        generator = CsvGenerator()

        result = generator._convert_value(42)

        assert result == "42"

    def test_convert_float(self):
        """Test float conversion."""
        generator = CsvGenerator()

        result = generator._convert_value(3.14159)

        assert result == "3.14159"

    def test_convert_decimal(self):
        """Test Decimal conversion."""
        generator = CsvGenerator()

        result = generator._convert_value(Decimal("123.45"))

        assert result == "123.45"

    def test_convert_datetime(self):
        """Test datetime conversion to ISO format."""
        generator = CsvGenerator()
        dt = datetime(2024, 1, 15, 10, 30, 0)

        result = generator._convert_value(dt)

        assert result == "2024-01-15T10:30:00"

    def test_convert_date(self):
        """Test date conversion to ISO format."""
        generator = CsvGenerator()
        d = date(2024, 1, 15)

        result = generator._convert_value(d)

        assert result == "2024-01-15"

    def test_convert_uuid(self):
        """Test UUID conversion."""
        generator = CsvGenerator()
        uid = UUID("12345678-1234-5678-1234-567812345678")

        result = generator._convert_value(uid)

        assert result == "12345678-1234-5678-1234-567812345678"

    def test_convert_bytes_utf8(self):
        """Test UTF-8 bytes conversion."""
        generator = CsvGenerator()

        result = generator._convert_value(b"hello")

        assert result == "hello"

    def test_convert_bytes_non_utf8(self):
        """Test non-UTF-8 bytes conversion to hex."""
        generator = CsvGenerator()

        result = generator._convert_value(b"\xff\xfe")

        assert result == "fffe"

    def test_convert_list(self):
        """Test list converts to JSON string."""
        generator = CsvGenerator()

        result = generator._convert_value([1, 2, 3])

        assert result == "[1, 2, 3]"

    def test_convert_dict(self):
        """Test dict converts to JSON string."""
        generator = CsvGenerator()

        result = generator._convert_value({"key": "value"})

        assert '"key"' in result
        assert '"value"' in result

    def test_convert_string_passthrough(self):
        """Test string passes through unchanged."""
        generator = CsvGenerator()

        result = generator._convert_value("hello world")

        assert result == "hello world"


class TestCsvGeneratorSpecialCharacters:
    """Tests for handling special characters."""

    def test_generate_with_commas_in_data(self):
        """Test values containing commas are quoted."""
        generator = CsvGenerator()
        rows = [("John, Jr.",)]
        columns = ["name"]

        csv_content = generator.generate(rows, columns)

        # CSV should quote the value
        assert '"John, Jr."' in csv_content

    def test_generate_with_quotes_in_data(self):
        """Test values containing quotes are escaped."""
        generator = CsvGenerator()
        rows = [('Say "hello"',)]
        columns = ["phrase"]

        csv_content = generator.generate(rows, columns)

        # Quotes should be escaped
        assert '""hello""' in csv_content or '\\"hello\\"' in csv_content

    def test_generate_with_newlines_in_data(self):
        """Test values containing newlines are handled."""
        generator = CsvGenerator()
        rows = [("Line1\nLine2",)]
        columns = ["text"]

        csv_content = generator.generate(rows, columns)

        # Should be quoted
        assert '"' in csv_content


class TestCsvGeneratorMixedTypes:
    """Tests for rows with mixed data types."""

    def test_generate_mixed_types_row(self):
        """Test row with various data types."""
        generator = CsvGenerator()
        rows = [
            (1, "text", None, True, 3.14, datetime(2024, 1, 1, 12, 0, 0))
        ]
        columns = ["id", "text", "null", "bool", "float", "datetime"]

        csv_content = generator.generate(rows, columns)

        assert "1" in csv_content
        assert "text" in csv_content
        assert "true" in csv_content
        assert "3.14" in csv_content
        assert "2024-01-01" in csv_content

    def test_generate_handles_row_conversion_error(self):
        """Test row with conversion error is handled gracefully."""
        generator = CsvGenerator()

        # Create a mock object that raises on str()
        class BadValue:
            def __str__(self):
                raise ValueError("Cannot convert")

        rows = [(BadValue(),)]
        columns = ["bad"]

        csv_content = generator.generate(rows, columns)

        # Should have ERROR placeholder
        assert "ERROR" in csv_content


class TestCsvGeneratorEmpty:
    """Tests for generating empty CSV."""

    def test_generate_empty_returns_header_only(self):
        """Test generate_empty returns headers only."""
        generator = CsvGenerator()
        columns = ["col1", "col2", "col3"]

        csv_content = generator.generate_empty(columns)

        assert csv_content.strip() == "col1,col2,col3"


class TestCsvGeneratorSizeEstimation:
    """Tests for size estimation."""

    def test_estimate_size_returns_integer(self):
        """Test estimate_size returns an integer."""
        rows = [(1, "test"), (2, "data")]
        columns = ["id", "value"]

        size = CsvGenerator.estimate_size(rows, columns)

        assert isinstance(size, int)
        assert size > 0

    def test_estimate_size_scales_with_rows(self):
        """Test estimate increases with more rows."""
        columns = ["id"]
        small_rows = [(i,) for i in range(10)]
        large_rows = [(i,) for i in range(1000)]

        small_size = CsvGenerator.estimate_size(small_rows, columns)
        large_size = CsvGenerator.estimate_size(large_rows, columns)

        assert large_size > small_size

    def test_estimate_size_empty_rows(self):
        """Test estimate for empty rows."""
        rows = []
        columns = ["id", "name"]

        size = CsvGenerator.estimate_size(rows, columns)

        # Should at least account for headers
        assert size > 0
