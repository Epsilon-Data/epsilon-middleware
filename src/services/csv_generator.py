"""CSV generation service for converting query results to CSV format.

This module provides CSV generation with proper encoding, escaping,
and handling of various data types.
"""

import csv
import io
import logging
from datetime import datetime, date
from decimal import Decimal
from typing import List, Tuple, Any, Optional
from uuid import UUID

from src.exceptions import CsvGenerationError


logger = logging.getLogger(__name__)


class CsvGenerator:
    """Generates CSV content from query results.

    Handles proper escaping, encoding, and type conversion for
    database query results.

    Attributes:
        delimiter: CSV field delimiter (default: comma).
        quoting: CSV quoting style (default: QUOTE_MINIMAL).
        include_header: Whether to include column headers (default: True).

    Example:
        >>> generator = CsvGenerator()
        >>> csv_content = generator.generate(rows, columns)
    """

    def __init__(
        self,
        delimiter: str = ",",
        quoting: int = csv.QUOTE_MINIMAL,
        include_header: bool = True
    ) -> None:
        """Initialize the CSV generator.

        Args:
            delimiter: Field delimiter character.
            quoting: CSV quoting style constant.
            include_header: Whether to include column headers.
        """
        self.delimiter = delimiter
        self.quoting = quoting
        self.include_header = include_header

    def _convert_value(self, value: Any) -> str:
        """Convert a database value to string for CSV.

        Handles various Python/database types appropriately.

        Args:
            value: The value to convert.

        Returns:
            String representation of the value.
        """
        if value is None:
            return ""

        if isinstance(value, bool):
            return "true" if value else "false"

        if isinstance(value, (int, float)):
            return str(value)

        if isinstance(value, Decimal):
            return str(value)

        if isinstance(value, datetime):
            return value.isoformat()

        if isinstance(value, date):
            return value.isoformat()

        if isinstance(value, UUID):
            return str(value)

        if isinstance(value, bytes):
            try:
                return value.decode("utf-8")
            except UnicodeDecodeError:
                return value.hex()

        if isinstance(value, (list, dict)):
            import json
            return json.dumps(value)

        return str(value)

    def _convert_row(self, row: Tuple[Any, ...]) -> List[str]:
        """Convert a database row to list of strings.

        Args:
            row: Tuple of database values.

        Returns:
            List of string values.
        """
        return [self._convert_value(value) for value in row]

    def generate(
        self,
        rows: List[Tuple[Any, ...]],
        columns: List[str]
    ) -> str:
        """Generate CSV content from query results.

        Args:
            rows: List of data rows as tuples.
            columns: List of column names.

        Returns:
            CSV content as string.

        Raises:
            CsvGenerationError: If CSV generation fails.

        Example:
            >>> rows = [(1, "John", 30), (2, "Jane", 25)]
            >>> columns = ["id", "name", "age"]
            >>> csv_content = generator.generate(rows, columns)
        """
        logger.info(f"Generating CSV with {len(rows)} rows and {len(columns)} columns")
        logger.info(f"CSV columns: {columns}")

        if not columns:
            raise CsvGenerationError(
                "Cannot generate CSV without column headers",
                details={"row_count": len(rows)}
            )

        try:
            output = io.StringIO()
            writer = csv.writer(
                output,
                delimiter=self.delimiter,
                quoting=self.quoting,
                lineterminator="\n"
            )

            # Write header
            if self.include_header:
                writer.writerow(columns)

            # Write data rows
            for row_idx, row in enumerate(rows):
                try:
                    converted_row = self._convert_row(row)
                    writer.writerow(converted_row)
                except Exception as e:
                    logger.warning(f"Error converting row {row_idx}: {e}")
                    # Write row with error placeholder
                    writer.writerow(["ERROR"] * len(columns))

            csv_content = output.getvalue()

            logger.info(f"Generated CSV content: {len(csv_content)} bytes")

            return csv_content

        except Exception as e:
            logger.error(f"Failed to generate CSV: {e}")
            raise CsvGenerationError(
                f"Failed to generate CSV: {str(e)}",
                details={"row_count": len(rows), "column_count": len(columns)}
            ) from e

    def generate_empty(self, columns: List[str]) -> str:
        """Generate an empty CSV with only headers.

        Args:
            columns: List of column names.

        Returns:
            CSV content with headers only.
        """
        return self.generate([], columns)

    @staticmethod
    def estimate_size(
        rows: List[Tuple[Any, ...]],
        columns: List[str]
    ) -> int:
        """Estimate the size of generated CSV in bytes.

        Useful for checking if output will fit in Lambda response limits.

        Args:
            rows: List of data rows.
            columns: List of column names.

        Returns:
            Estimated size in bytes.
        """
        # Rough estimate: sum of string lengths plus delimiters and newlines
        header_size = sum(len(str(col)) for col in columns) + len(columns) + 1

        row_sizes = []
        for row in rows[:100]:  # Sample first 100 rows
            row_size = sum(len(str(val)) if val is not None else 0 for val in row)
            row_sizes.append(row_size + len(row) + 1)

        avg_row_size = sum(row_sizes) / len(row_sizes) if row_sizes else 0

        estimated_total = header_size + (avg_row_size * len(rows))

        return int(estimated_total * 1.1)  # Add 10% buffer for escaping
