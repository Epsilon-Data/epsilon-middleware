"""SQL query builder for generating SELECT statements from archetype definitions.

This module generates SQL queries based on archetype schemas, automatically
handling table joins based on foreign key relationships.
"""

import logging
from typing import Dict, List, Set, Tuple, Optional

from src.exceptions import QueryBuildError
from src.models import ArchetypeResponse, DataObject, TableReference, ForeignKey


logger = logging.getLogger(__name__)


class QueryBuilder:
    """Builds SQL SELECT queries from archetype definitions.

    Analyzes data objects and table references to generate optimized
    SQL queries with proper JOINs based on foreign key relationships.

    Attributes:
        archetype: The archetype response containing schema information.

    Example:
        >>> builder = QueryBuilder(archetype)
        >>> query = builder.build_query()
        >>> print(query)
    """

    def __init__(self, archetype: ArchetypeResponse, row_limit: Optional[int] = None) -> None:
        """Initialize the query builder.

        Args:
            archetype: Archetype response with table and column definitions.
            row_limit: Maximum number of rows to return (None for unlimited).
        """
        self.archetype = archetype
        self.row_limit = row_limit
        self._validated = False
        self._group_mapping = self._build_group_mapping()

    def _build_group_mapping(self) -> Dict[str, str]:
        """Build a mapping from flat data object key to dotted group path.

        Uses the archetype's JSON Schema properties to determine which group
        each data object belongs to. For example, if the schema has:
            properties.personal_info.properties.first_name
        Then the mapping is: first_name -> personal_info.first_name

        Returns:
            Dict mapping flat key to dotted group path.
        """
        mapping = {}

        if not self.archetype.properties:
            logger.info("[SCHEMA] No properties/schema in archetype - column names will use flat keys")
            return mapping

        # Walk the JSON Schema properties to find group -> field mappings
        for group_name, group_def in self.archetype.properties.items():
            if not isinstance(group_def, dict):
                continue
            nested_props = group_def.get("properties", {})
            if not isinstance(nested_props, dict):
                continue
            for field_name in nested_props:
                dotted_path = f"{group_name}.{field_name}"
                mapping[field_name] = dotted_path

        if mapping:
            logger.info(f"[SCHEMA] Group mapping from archetype schema: {mapping}")
        else:
            logger.info("[SCHEMA] No group mappings found in archetype properties")

        return mapping

    def _validate_schema(self) -> None:
        """Validate the archetype schema for query building.

        Raises:
            QueryBuildError: If schema is invalid or inconsistent.
        """
        if self._validated:
            return

        # Validate all data object tables exist in tableReferences
        for obj_name, data_obj in self.archetype.dataObjects.items():
            if data_obj.table not in self.archetype.tableReferences:
                raise QueryBuildError(
                    f"Data object '{obj_name}' references unknown table '{data_obj.table}'",
                    details={"data_object": obj_name, "table": data_obj.table}
                )

        # Log archetype overview
        logger.info(f"[SCHEMA] Tables in archetype: {list(self.archetype.tableReferences.keys())}")
        logger.info(f"[SCHEMA] Data objects: {list(self.archetype.dataObjects.keys())}")
        required_tables = {obj.table for obj in self.archetype.dataObjects.values()}
        logger.info(f"[SCHEMA] Required tables (from data objects): {required_tables}")

        # Validate foreign key references (only for tables within the archetype)
        for table_name, table_ref in self.archetype.tableReferences.items():
            logger.info(f"[SCHEMA] Table '{table_name}': {len(table_ref.foreignKeys)} foreign keys")
            for fk in table_ref.foreignKeys:
                logger.info(
                    f"[SCHEMA]   FK: {table_name}.{fk.keyColumns} -> "
                    f"{fk.referenceTable}.{fk.refColumns}"
                )

                # FKs to tables outside the archetype are safe to ignore -
                # they won't be used for joins since those tables aren't selected
                if fk.referenceTable not in self.archetype.tableReferences:
                    logger.warning(
                        f"[SCHEMA] FK target '{fk.referenceTable}' not in archetype - "
                        f"skipping (table not selected for query)"
                    )
                    continue

                if len(fk.keyColumns) != len(fk.refColumns):
                    raise QueryBuildError(
                        f"Foreign key column count mismatch in '{table_name}'",
                        details={
                            "table": table_name,
                            "key_columns": fk.keyColumns,
                            "ref_columns": fk.refColumns
                        }
                    )

        self._validated = True
        logger.info("[SCHEMA] Schema validation passed")

    def _get_required_tables(self) -> Set[str]:
        """Get all tables required for the query.

        Returns:
            Set of fully qualified table names.
        """
        tables = set()
        for data_obj in self.archetype.dataObjects.values():
            tables.add(data_obj.table)
        return tables

    def _get_table_alias(self, table_name: str) -> str:
        """Generate a short alias for a table name.

        Args:
            table_name: Fully qualified table name (schema.table).

        Returns:
            Short alias for use in SQL.
        """
        # Use the table part after the schema
        parts = table_name.split(".")
        if len(parts) > 1:
            return parts[-1]
        return table_name

    def _build_select_columns(self, table_aliases: Dict[str, str]) -> List[str]:
        """Build the SELECT column list.

        Args:
            table_aliases: Mapping of table names to aliases.

        Returns:
            List of column expressions with aliases.
        """
        columns = []
        column_mappings = []  # For logging

        for obj_name, data_obj in self.archetype.dataObjects.items():
            alias = table_aliases.get(data_obj.table, data_obj.table)
            # Use archetype group path for SDK compatibility (e.g., personal_info.first_name)
            # Falls back to flat obj_name if no group mapping exists
            column_alias = self._group_mapping.get(obj_name, obj_name)
            column_expr = f'{alias}."{data_obj.column}" AS "{column_alias}"'
            columns.append(column_expr)

            # Track mapping for debugging
            column_mappings.append({
                "csv_column": column_alias,
                "db_column": data_obj.column,
                "table": alias,
                "archetype_key": obj_name
            })

        # Log column mappings for debugging SDK compatibility
        logger.info(f"Column mappings (archetype -> CSV):")
        for mapping in column_mappings:
            logger.info(
                f"  {mapping['archetype_key']} -> {mapping['csv_column']} "
                f"(DB: {mapping['table']}.{mapping['db_column']})"
            )

        return columns

    def _find_join_path(
        self,
        from_table: str,
        to_table: str,
        visited: Optional[Set[str]] = None
    ) -> Optional[List[Tuple[str, str, ForeignKey]]]:
        """Find a path between two tables using foreign keys.

        Uses BFS to find the shortest join path.

        Args:
            from_table: Starting table name.
            to_table: Target table name.
            visited: Set of already visited tables.

        Returns:
            List of (from_table, to_table, foreign_key) tuples, or None if no path.
        """
        if visited is None:
            visited = set()

        if from_table == to_table:
            return []

        if from_table in visited:
            return None

        visited.add(from_table)

        # Check direct foreign keys from from_table
        from_ref = self.archetype.tableReferences.get(from_table)
        if from_ref:
            for fk in from_ref.foreignKeys:
                # Skip FKs to tables not in archetype
                if fk.referenceTable not in self.archetype.tableReferences:
                    logger.debug(
                        f"[JOIN] Skipping FK {from_table} -> {fk.referenceTable} "
                        f"(not in archetype)"
                    )
                    continue

                if fk.referenceTable == to_table:
                    logger.debug(f"[JOIN] Found direct path: {from_table} -> {to_table}")
                    return [(from_table, to_table, fk)]

                # Recursive search
                sub_path = self._find_join_path(fk.referenceTable, to_table, visited.copy())
                if sub_path is not None:
                    return [(from_table, fk.referenceTable, fk)] + sub_path

        # Check reverse foreign keys (tables that reference from_table)
        for table_name, table_ref in self.archetype.tableReferences.items():
            if table_name in visited:
                continue
            for fk in table_ref.foreignKeys:
                if fk.referenceTable == from_table:
                    if table_name == to_table:
                        return [(from_table, table_name, fk)]

                    sub_path = self._find_join_path(table_name, to_table, visited.copy())
                    if sub_path is not None:
                        return [(from_table, table_name, fk)] + sub_path

        return None

    def _build_join_clauses(
        self,
        required_tables: Set[str],
        table_aliases: Dict[str, str]
    ) -> Tuple[str, List[str]]:
        """Build FROM clause and JOIN statements.

        Args:
            required_tables: Set of tables needed in the query.
            table_aliases: Mapping of table names to aliases.

        Returns:
            Tuple of (base_table, join_clauses).

        Raises:
            QueryBuildError: If tables cannot be joined.
        """
        if not required_tables:
            raise QueryBuildError("No tables required for query")

        tables_list = list(required_tables)

        # Single table - no joins needed
        if len(tables_list) == 1:
            base_table = tables_list[0]
            alias = table_aliases.get(base_table, base_table)
            return f'{base_table} AS {alias}', []

        # Find the "root" table (one with no foreign keys, or the first one)
        base_table = None
        for table_name in tables_list:
            table_ref = self.archetype.tableReferences.get(table_name)
            if table_ref and not table_ref.foreignKeys:
                base_table = table_name
                break

        if base_table is None:
            base_table = tables_list[0]

        logger.info(f"[JOIN] Base table: {base_table}")
        logger.info(f"[JOIN] Tables to join: {required_tables - {base_table}}")

        base_alias = table_aliases.get(base_table, base_table)
        joins = []
        joined_tables = {base_table}
        remaining_tables = required_tables - {base_table}

        # Build joins for remaining tables
        while remaining_tables:
            joined_any = False

            for target_table in list(remaining_tables):
                # Try to find a join path from any joined table
                for joined_table in joined_tables:
                    path = self._find_join_path(joined_table, target_table, set())

                    if path:
                        # Add joins for each step in the path
                        for from_t, to_t, fk in path:
                            if to_t in joined_tables:
                                continue

                            from_alias = table_aliases.get(from_t, from_t)
                            to_alias = table_aliases.get(to_t, to_t)

                            # Determine join direction
                            from_ref = self.archetype.tableReferences.get(from_t)
                            if from_ref and fk in from_ref.foreignKeys:
                                # from_t has FK to to_t
                                join_conditions = [
                                    f'{from_alias}."{key_col}" = {to_alias}."{ref_col}"'
                                    for key_col, ref_col in zip(fk.keyColumns, fk.refColumns)
                                ]
                            else:
                                # to_t has FK to from_t (reverse)
                                join_conditions = [
                                    f'{to_alias}."{key_col}" = {from_alias}."{ref_col}"'
                                    for key_col, ref_col in zip(fk.keyColumns, fk.refColumns)
                                ]

                            join_clause = (
                                f'LEFT JOIN {to_t} AS {to_alias} ON '
                                f'{" AND ".join(join_conditions)}'
                            )
                            joins.append(join_clause)
                            joined_tables.add(to_t)
                            logger.info(f"[JOIN] Added: {join_clause}")

                        remaining_tables.discard(target_table)
                        joined_any = True
                        break

                if joined_any:
                    break

            if not joined_any and remaining_tables:
                raise QueryBuildError(
                    f"Cannot find join path for tables: {remaining_tables}",
                    details={
                        "joined_tables": list(joined_tables),
                        "remaining_tables": list(remaining_tables)
                    }
                )

        from_clause = f'{base_table} AS {base_alias}'
        return from_clause, joins

    def build_query(self) -> str:
        """Build the complete SQL SELECT query.

        Returns:
            SQL SELECT query string.

        Raises:
            QueryBuildError: If query cannot be built.

        Example:
            >>> query = builder.build_query()
            >>> print(query)
            SELECT patient.age AS "Age", vitals.blood_pressure AS "BloodPressure"
            FROM public.patient AS patient
            LEFT JOIN public.vitals AS vitals ON vitals.patient_id = patient.id
        """
        logger.info("Building SQL query from archetype")

        # Validate schema first
        self._validate_schema()

        # Get required tables and create aliases
        required_tables = self._get_required_tables()
        table_aliases = {table: self._get_table_alias(table) for table in required_tables}

        # Handle duplicate aliases
        alias_counts: Dict[str, int] = {}
        for table, alias in list(table_aliases.items()):
            if alias in alias_counts:
                alias_counts[alias] += 1
                table_aliases[table] = f"{alias}_{alias_counts[alias]}"
            else:
                alias_counts[alias] = 1

        logger.debug(f"Table aliases: {table_aliases}")

        # Build query parts
        select_columns = self._build_select_columns(table_aliases)
        from_clause, join_clauses = self._build_join_clauses(required_tables, table_aliases)

        # Assemble query
        query_parts = [
            f"SELECT {', '.join(select_columns)}",
            f"FROM {from_clause}"
        ]
        query_parts.extend(join_clauses)

        # Add row limit if specified
        if self.row_limit is not None and self.row_limit > 0:
            query_parts.append(f"LIMIT {self.row_limit}")
            logger.info(f"Applied row limit: {self.row_limit}")

        query = "\n".join(query_parts)

        logger.info(f"[QUERY] Generated query with {len(select_columns)} columns and {len(join_clauses)} joins")
        logger.info(f"[QUERY] Final SQL:\n{query}")

        return query
