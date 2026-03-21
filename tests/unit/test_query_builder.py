"""Unit tests for QueryBuilder.

Tests cover SQL generation, JOIN handling, and edge cases.
"""

import pytest

from src.services.query_builder import QueryBuilder
from src.models import ArchetypeResponse
from src.exceptions import QueryBuildError


class TestQueryBuilderInit:
    """Tests for QueryBuilder initialization."""

    def test_init_with_archetype(self, sample_archetype_response):
        """Test builder initializes with archetype."""
        builder = QueryBuilder(sample_archetype_response)

        assert builder.archetype == sample_archetype_response
        assert builder._validated is False


class TestQueryBuilderValidation:
    """Tests for schema validation."""

    def test_validate_schema_passes_for_valid_archetype(self, sample_archetype_response):
        """Test validation passes for valid schema."""
        builder = QueryBuilder(sample_archetype_response)
        builder._validate_schema()

        assert builder._validated is True

    def test_validate_schema_fails_for_unknown_table_in_data_object(self):
        """Test validation fails when data object references unknown table."""
        invalid_archetype = ArchetypeResponse.model_validate({
            "tableReferences": {
                "public.patient": {"db": "public", "foreignKeys": []}
            },
            "dataObjects": {
                "age": {
                    "label": "Age",
                    "table": "public.unknown_table",
                    "column": "age"
                }
            }
        })

        builder = QueryBuilder(invalid_archetype)

        with pytest.raises(QueryBuildError) as exc_info:
            builder._validate_schema()

        assert "unknown table" in exc_info.value.message.lower()

    def test_validate_schema_fails_for_unknown_foreign_key_reference(self):
        """Test validation fails when FK references unknown table."""
        invalid_archetype = ArchetypeResponse.model_validate({
            "tableReferences": {
                "public.vitals": {
                    "db": "public",
                    "foreignKeys": [
                        {
                            "referenceTable": "public.nonexistent",
                            "refColumns": ["id"],
                            "keyColumns": ["patient_id"]
                        }
                    ]
                }
            },
            "dataObjects": {
                "bp": {
                    "label": "BP",
                    "table": "public.vitals",
                    "column": "bp"
                }
            }
        })

        builder = QueryBuilder(invalid_archetype)

        with pytest.raises(QueryBuildError) as exc_info:
            builder._validate_schema()

        assert "unknown table" in exc_info.value.message.lower()

    def test_validate_schema_fails_for_mismatched_fk_columns(self):
        """Test validation fails when FK column counts don't match."""
        invalid_archetype = ArchetypeResponse.model_validate({
            "tableReferences": {
                "public.patient": {"db": "public", "foreignKeys": []},
                "public.vitals": {
                    "db": "public",
                    "foreignKeys": [
                        {
                            "referenceTable": "public.patient",
                            "refColumns": ["id", "extra"],
                            "keyColumns": ["patient_id"]
                        }
                    ]
                }
            },
            "dataObjects": {
                "bp": {
                    "label": "BP",
                    "table": "public.vitals",
                    "column": "bp"
                }
            }
        })

        builder = QueryBuilder(invalid_archetype)

        with pytest.raises(QueryBuildError) as exc_info:
            builder._validate_schema()

        assert "mismatch" in exc_info.value.message.lower()


class TestQueryBuilderSingleTable:
    """Tests for single-table queries (no joins)."""

    def test_build_query_single_table(self, single_table_archetype_response):
        """Test query generation for single table."""
        builder = QueryBuilder(single_table_archetype_response)
        query = builder.build_query()

        assert "SELECT" in query
        assert "FROM public.users" in query
        assert "JOIN" not in query
        # SDK-compatible format: tableAlias.archetype_key
        assert '"users.user_id"' in query
        assert '"users.user_email"' in query

    def test_build_query_single_table_includes_all_columns(
        self, single_table_archetype_response
    ):
        """Test all data object columns are in SELECT."""
        builder = QueryBuilder(single_table_archetype_response)
        query = builder.build_query()

        assert "id" in query.lower()
        assert "email" in query.lower()


class TestQueryBuilderMultipleTablesWithJoins:
    """Tests for multi-table queries with JOINs."""

    def test_build_query_two_tables_with_join(self, sample_archetype_response):
        """Test query generation with two tables and JOIN."""
        builder = QueryBuilder(sample_archetype_response)
        query = builder.build_query()

        assert "SELECT" in query
        assert "FROM" in query
        assert "JOIN" in query
        assert "public.patient" in query
        assert "public.vitals" in query

    def test_build_query_includes_join_condition(self, sample_archetype_response):
        """Test JOIN includes proper ON condition."""
        builder = QueryBuilder(sample_archetype_response)
        query = builder.build_query()

        # Check for join condition
        assert "patient_id" in query
        assert "id" in query

    def test_build_query_complex_multiple_joins(self, complex_archetype_response):
        """Test query with multiple tables and joins."""
        builder = QueryBuilder(complex_archetype_response)
        query = builder.build_query()

        # All tables should be referenced
        assert "public.patient" in query
        assert "public.vitals" in query
        assert "public.medications" in query
        assert "public.lab_results" in query

        # Multiple JOIN clauses
        join_count = query.upper().count("JOIN")
        assert join_count >= 3

    def test_build_query_uses_left_join(self, sample_archetype_response):
        """Test query uses LEFT JOIN for flexibility."""
        builder = QueryBuilder(sample_archetype_response)
        query = builder.build_query()

        assert "LEFT JOIN" in query


class TestQueryBuilderColumnAliasing:
    """Tests for column aliasing in SELECT."""

    def test_build_query_uses_sdk_compatible_aliases(self, sample_archetype_response):
        """Test data object uses SDK-compatible aliases (tableAlias.archetype_key)."""
        builder = QueryBuilder(sample_archetype_response)
        query = builder.build_query()

        # SDK-compatible format: tableAlias.archetype_key
        assert '"patient.age"' in query
        assert '"vitals.bloodpressure"' in query

    def test_build_query_preserves_column_names(self, sample_archetype_response):
        """Test actual column names are in query."""
        builder = QueryBuilder(sample_archetype_response)
        query = builder.build_query()

        assert "age" in query.lower()
        assert "blood_pressure" in query.lower()


class TestQueryBuilderTableAliasing:
    """Tests for table aliasing."""

    def test_build_query_creates_table_aliases(self, sample_archetype_response):
        """Test tables get short aliases."""
        builder = QueryBuilder(sample_archetype_response)
        query = builder.build_query()

        # Should have AS keyword for aliases
        assert " AS " in query

    def test_table_alias_extracts_table_name(self, sample_archetype_response):
        """Test alias is extracted from schema.table format."""
        builder = QueryBuilder(sample_archetype_response)
        alias = builder._get_table_alias("public.patient")

        assert alias == "patient"

    def test_table_alias_handles_simple_name(self, sample_archetype_response):
        """Test alias works for simple table names."""
        builder = QueryBuilder(sample_archetype_response)
        alias = builder._get_table_alias("users")

        assert alias == "users"


class TestQueryBuilderEdgeCases:
    """Tests for edge cases and error conditions."""

    def test_build_query_caches_validation(self, sample_archetype_response):
        """Test validation is cached after first run."""
        builder = QueryBuilder(sample_archetype_response)

        builder.build_query()
        assert builder._validated is True

        # Second call shouldn't re-validate
        builder._validated = True
        builder.build_query()

    def test_get_required_tables_returns_correct_tables(self, sample_archetype_response):
        """Test _get_required_tables returns all referenced tables."""
        builder = QueryBuilder(sample_archetype_response)
        tables = builder._get_required_tables()

        assert "public.patient" in tables
        assert "public.vitals" in tables
        assert len(tables) == 2

    def test_build_query_is_valid_sql_syntax(self, sample_archetype_response):
        """Test generated query has valid SQL structure."""
        builder = QueryBuilder(sample_archetype_response)
        query = builder.build_query()

        # Basic SQL structure checks
        assert query.upper().startswith("SELECT")
        assert "FROM" in query.upper()
        assert query.count("(") == query.count(")")  # Balanced parentheses


class TestQueryBuilderJoinPathFinding:
    """Tests for join path finding logic."""

    def test_find_join_path_direct_relationship(self, sample_archetype_response):
        """Test finding direct join path."""
        builder = QueryBuilder(sample_archetype_response)
        path = builder._find_join_path("public.vitals", "public.patient")

        assert path is not None
        assert len(path) == 1

    def test_find_join_path_same_table_returns_empty(self, sample_archetype_response):
        """Test path to same table is empty."""
        builder = QueryBuilder(sample_archetype_response)
        path = builder._find_join_path("public.patient", "public.patient")

        assert path == []

    def test_find_join_path_indirect_relationship(self, complex_archetype_response):
        """Test finding indirect join path through intermediate table."""
        builder = QueryBuilder(complex_archetype_response)
        path = builder._find_join_path("public.lab_results", "public.patient")

        assert path is not None
        # Should go through vitals
        assert len(path) >= 2
