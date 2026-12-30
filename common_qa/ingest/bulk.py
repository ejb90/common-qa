"""Bulk creation of a new DuckDB runs database."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterable, Iterator
from itertools import chain, islice
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from common_qa.ingest.core import (
    FLOAT_TYPE_PREFIXES,
    INTEGER_TYPE_PREFIXES,
    _prepare_row,
    configured_column_types,
    quote_identifier,
    reconciled_column_type,
    refresh_summary,
    required_columns,
    table_columns,
    table_exists,
    type_starts_with,
)

RunInput = tuple[str | Path, str | Path | dict[str, Any] | None]


def _batches(items: Iterable[RunInput], size: int) -> Iterator[list[RunInput]]:
    iterator = iter(items)
    while batch := list(islice(iterator, size)):
        yield batch


def _insert_batch(
    connection: duckdb.DuckDBPyConnection,
    table_name: str,
    rows: list[dict[str, Any]],
    configured_types: dict[str, str],
) -> dict[str, str]:
    """Reconcile a batch schema, validate casts, and insert its rows at once."""
    names = list(dict.fromkeys(name for row in rows for name in row))
    # Construct object columns directly: a missing value must not turn Python
    # integers into floats before DuckDB sees them.
    frame = pd.DataFrame(
        {name: pd.Series([row.get(name) for row in rows], dtype=object) for name in names}
    )
    connection.register("incoming_bulk", frame)
    try:
        incoming = table_columns(connection, "incoming_bulk")
        existing = (
            table_columns(connection, table_name) if table_exists(connection, table_name) else {}
        )
        targets = dict(existing)
        inferred: dict[str, str] = {}
        for name, configured in configured_types.items():
            if name in existing:
                targets[name] = reconciled_column_type(name, existing[name], configured, configured)
            else:
                targets[name] = configured

        for name, incoming_type in incoming.items():
            if name in existing:
                target = reconciled_column_type(
                    name, existing[name], incoming_type, configured_types.get(name)
                )
            else:
                target = configured_types.get(name, incoming_type)
                if name not in configured_types:
                    inferred[name] = target
            targets[name] = target

            incoming_is_number = type_starts_with(
                incoming_type.upper(), INTEGER_TYPE_PREFIXES + FLOAT_TYPE_PREFIXES
            )
            target_is_number = type_starts_with(
                target.upper(), INTEGER_TYPE_PREFIXES + FLOAT_TYPE_PREFIXES
            )
            compatible = incoming_type.upper() == target.upper()
            compatible |= (
                incoming_is_number
                and target_is_number
                and not (
                    type_starts_with(incoming_type.upper(), FLOAT_TYPE_PREFIXES)
                    and type_starts_with(target.upper(), INTEGER_TYPE_PREFIXES)
                )
            )
            compatible |= incoming_type.upper() == "VARCHAR" and target.upper() in {
                "DATE",
                "JSON",
                "TIMESTAMP",
                "TIMESTAMP WITH TIME ZONE",
            }
            if not compatible:
                raise ValueError(
                    f"Column {name} cannot be stored as {target}; incoming type is {incoming_type}"
                )
            invalid = connection.execute(
                f"SELECT COUNT(*) FROM incoming_bulk WHERE {quote_identifier(name)} IS NOT NULL "
                f"AND TRY_CAST({quote_identifier(name)} AS {target}) IS NULL"
            ).fetchone()
            if invalid and invalid[0]:
                raise ValueError(f"Column {name} contains values that cannot be stored as {target}")

        if not existing:
            definitions = ", ".join(
                f"{quote_identifier(name)} {type_name}" for name, type_name in targets.items()
            )
            connection.execute(f"CREATE TABLE {quote_identifier(table_name)} ({definitions})")
        else:
            for name, type_name in targets.items():
                if name not in existing:
                    connection.execute(
                        f"ALTER TABLE {quote_identifier(table_name)} "
                        f"ADD COLUMN {quote_identifier(name)} {type_name}"
                    )
                elif type_name.upper() != existing[name].upper():
                    connection.execute(
                        f"ALTER TABLE {quote_identifier(table_name)} "
                        f"ALTER COLUMN {quote_identifier(name)} TYPE {type_name}"
                    )

        columns = ", ".join(quote_identifier(name) for name in incoming)
        values = ", ".join(
            f"CAST({quote_identifier(name)} AS {targets[name]})" for name in incoming
        )
        connection.execute(
            f"INSERT INTO {quote_identifier(table_name)} ({columns}) "
            f"SELECT {values} FROM incoming_bulk"
        )
        return inferred
    finally:
        connection.unregister("incoming_bulk")


def bulk_ingest_initial(
    runs: Iterable[RunInput],
    settings: dict[str, Any],
    *,
    batch_size: int = 1000,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Create a new database from bounded batches and publish it after success.

    Existing databases are never modified. Metadata dictionaries can be supplied
    directly, without intermediate JSON files. Any error rolls back the whole
    import and removes its staging database.
    """
    if batch_size < 1:
        raise ValueError("batch_size must be positive")
    database_settings = settings["database"]
    destination = Path(database_settings["path"])
    if destination.exists():
        raise ValueError(f"Bulk import requires a new database path: {destination}")
    required_columns(settings)
    configured = configured_column_types(settings)
    artifact_column = str(settings["input"].get("artifact_column", "artifact"))
    column_types = {artifact_column: "VARCHAR", **configured}
    batches = iter(_batches(runs, batch_size))
    first = next(batches, None)
    if first is None:
        raise ValueError("Bulk import has no runs to ingest")

    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.bulk-", dir=destination.parent
    )
    os.close(descriptor)
    temporary = Path(temporary_name)
    temporary.unlink()
    count = 0
    batch_count = 0
    columns: dict[str, str] = {}
    summary_columns: dict[str, str] = {}
    inferred_types: dict[str, str] = {}
    table_name = str(database_settings["runs_table"])
    try:
        with duckdb.connect(str(temporary)) as connection:
            connection.execute("BEGIN TRANSACTION")
            try:
                for batch in chain((first,), batches):
                    rows: list[dict[str, Any]] = []
                    for artifact, metadata in batch:
                        try:
                            rows.append(_prepare_row(artifact, metadata, settings))
                        except (OSError, ValueError) as error:
                            raise ValueError(f"Cannot ingest {artifact}: {error}") from error
                    inferred_types.update(_insert_batch(connection, table_name, rows, column_types))
                    count += len(rows)
                    batch_count += 1
                if "uid" in table_columns(connection, table_name):
                    duplicate = connection.execute(
                        f"SELECT CAST({quote_identifier('uid')} AS VARCHAR), COUNT(*) "
                        f"FROM {quote_identifier(table_name)} "
                        f"WHERE {quote_identifier('uid')} IS NOT NULL "
                        f"GROUP BY 1 HAVING COUNT(*) > 1 LIMIT 1"
                    ).fetchone()
                    if duplicate:
                        raise ValueError(f"Duplicate run UID {duplicate[0]} in bulk import")
                refresh_summary(connection, settings)
                columns = table_columns(connection, table_name)
                summary_columns = table_columns(connection, str(database_settings["summary_table"]))
            except Exception:
                connection.execute("ROLLBACK")
                raise
            else:
                connection.execute("COMMIT")
        # Publish without overwriting a destination created during this import.
        if not dry_run:
            os.link(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)

    return {
        "database": str(destination),
        "runs_table": table_name,
        "summary_table": database_settings["summary_table"],
        "run_count": count,
        "batch_count": batch_count,
        "column_types": columns,
        "summary_column_types": summary_columns,
        "inferred_types": inferred_types,
        "dry_run": dry_run,
    }
