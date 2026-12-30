"""Recoverable initial imports with transaction-bound archive checkpoints."""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterable
from itertools import chain
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from common_qa.ingest.bulk import RunInput, _batches, _insert_batch, bulk_ingest_initial
from common_qa.ingest.core import (
    _prepare_row,
    configured_column_types,
    quote_identifier,
    refresh_summary,
    required_columns,
    table_columns,
    table_exists,
    value_is_missing,
)

META_TABLE = "_common_qa_bulk_meta"
PROGRESS_TABLE = "_common_qa_bulk_progress"
FAILURES_TABLE = "_common_qa_bulk_failures"


def staging_path(destination: str | Path) -> Path:
    """Return the persistent, private database used before publication."""
    path = Path(destination)
    return path.with_name(path.name + ".bulk-partial.duckdb")


def _digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def _source_identity(
    artifact: str | Path, metadata: str | Path | dict[str, Any] | None
) -> tuple[str, str]:
    """Fingerprint the path, artifact stat, and metadata source without extraction."""
    path = Path(artifact).resolve(strict=True)
    stat = path.stat()
    identity: dict[str, object] = {
        "path": str(path),
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "inode": stat.st_ino,
    }
    if isinstance(metadata, dict):
        identity["metadata"] = metadata
    else:
        candidate = Path(metadata) if metadata is not None else path / "metadata.json"
        if candidate.is_file():
            metadata_stat = candidate.stat()
            identity["metadata_file"] = {
                "path": str(candidate.resolve()),
                "size": metadata_stat.st_size,
                "mtime_ns": metadata_stat.st_mtime_ns,
                "inode": metadata_stat.st_ino,
            }
        elif metadata is not None:
            identity["metadata_member"] = str(metadata)
    return str(path), _digest(identity)


def _record_failure(connection: duckdb.DuckDBPyConnection, source_path: str, message: str) -> None:
    connection.execute(
        f"INSERT OR REPLACE INTO {quote_identifier(FAILURES_TABLE)} "
        '(source_path, "error", failed_at) VALUES (?, ?, CURRENT_TIMESTAMP)',
        [source_path, message],
    )


def _count_rows(connection: duckdb.DuckDBPyConnection, table_name: str) -> int:
    row = connection.execute(f"SELECT COUNT(*) FROM {quote_identifier(table_name)}").fetchone()
    if row is None:
        raise RuntimeError(f"Could not count rows in {table_name}")
    return int(row[0])


def _initialize(
    connection: duckdb.DuckDBPyConnection,
    settings: dict[str, Any],
    *,
    existing_stage: bool,
) -> None:
    expected = _digest(settings)
    names = {
        str(settings["database"]["runs_table"]),
        str(settings["database"]["summary_table"]),
    }
    if names & {META_TABLE, PROGRESS_TABLE, FAILURES_TABLE}:
        raise ValueError("Configured table names conflict with reserved bulk import tables")
    if not existing_stage:
        connection.execute("BEGIN TRANSACTION")
        try:
            connection.execute(
                f"CREATE TABLE {quote_identifier(META_TABLE)} (settings_hash VARCHAR NOT NULL)"
            )
            connection.execute(
                f"CREATE TABLE {quote_identifier(PROGRESS_TABLE)} ("
                "source_path VARCHAR PRIMARY KEY, signature VARCHAR NOT NULL, "
                "uid VARCHAR NOT NULL, committed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"
            )
            connection.execute(
                f"CREATE TABLE {quote_identifier(FAILURES_TABLE)} ("
                'source_path VARCHAR PRIMARY KEY, "error" VARCHAR NOT NULL, '
                "failed_at TIMESTAMP NOT NULL)"
            )
            connection.execute(f"INSERT INTO {quote_identifier(META_TABLE)} VALUES (?)", [expected])
        except Exception:
            connection.execute("ROLLBACK")
            raise
        else:
            connection.execute("COMMIT")
        return

    if not all(
        table_exists(connection, name) for name in (META_TABLE, PROGRESS_TABLE, FAILURES_TABLE)
    ):
        raise ValueError("Partial bulk database has no valid checkpoint tables")
    stored = connection.execute(
        f"SELECT settings_hash FROM {quote_identifier(META_TABLE)}"
    ).fetchall()
    if len(stored) != 1 or stored[0][0] != expected:
        raise ValueError("Bulk import settings changed; use the original settings or restart")


def resumable_bulk_ingest_initial(
    runs: Iterable[RunInput],
    settings: dict[str, Any],
    *,
    batch_size: int = 1000,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Import new runs in committed batches and resume from their checkpoints.

    A committed batch records its rows and source signatures in one transaction.
    The destination is published only when every discovered source is present.
    """
    names = {
        str(settings["database"]["runs_table"]),
        str(settings["database"]["summary_table"]),
    }
    if names & {META_TABLE, PROGRESS_TABLE, FAILURES_TABLE}:
        raise ValueError("Configured table names conflict with reserved bulk import tables")
    if dry_run:
        preview = bulk_ingest_initial(runs, settings, batch_size=batch_size, dry_run=True)
        return {**preview, "imported": preview["run_count"], "skipped": 0, "resumed": False}
    if batch_size < 1:
        raise ValueError("batch_size must be positive")
    required_columns(settings)
    configured = configured_column_types(settings)
    database_settings = settings["database"]
    destination = Path(database_settings["path"])
    if destination.exists():
        raise ValueError(f"Bulk import requires a new database path: {destination}")
    stage = staging_path(destination)
    batches = iter(_batches(runs, batch_size))
    first = next(batches, None)
    if first is None:
        raise ValueError("Bulk import has no runs to ingest")
    destination.parent.mkdir(parents=True, exist_ok=True)
    existed = stage.exists()
    artifact_column = str(settings["input"].get("artifact_column", "artifact"))
    column_types = {artifact_column: "VARCHAR", **configured}
    table_name = str(database_settings["runs_table"])
    seen: set[str] = set()
    imported = 0
    skipped = 0
    batch_count = 0
    inferred_types: dict[str, str] = {}
    with duckdb.connect(str(stage)) as connection:
        _initialize(connection, settings, existing_stage=existed)
        for batch in chain((first,), batches):
            batch_count += 1
            sources: list[tuple[str, str, str | Path, str | Path | dict[str, Any] | None]] = []
            for artifact, metadata in batch:
                try:
                    source, signature = _source_identity(artifact, metadata)
                except OSError as error:
                    source = str(Path(artifact).resolve())
                    _record_failure(connection, source, str(error))
                    raise ValueError(f"Cannot inspect {artifact}: {error}") from error
                if source in seen:
                    _record_failure(
                        connection, source, "Source appears more than once in the input"
                    )
                    raise ValueError(f"Source appears more than once in the input: {source}")
                seen.add(source)
                sources.append((source, signature, artifact, metadata))

            placeholders = ", ".join("?" for _ in sources)
            stored = dict(
                connection.execute(
                    f"SELECT source_path, signature FROM {quote_identifier(PROGRESS_TABLE)} "
                    f"WHERE source_path IN ({placeholders})",
                    [source for source, *_ in sources],
                ).fetchall()
            )
            rows: list[dict[str, Any]] = []
            progress: list[tuple[str, str, str]] = []
            skipped_sources: list[str] = []
            for source, signature, artifact, metadata in sources:
                if source in stored:
                    if stored[source] != signature:
                        _record_failure(
                            connection, source, "Source changed after its batch committed"
                        )
                        raise ValueError(f"Committed source changed: {source}")
                    skipped += 1
                    skipped_sources.append(source)
                    continue
                try:
                    row = _prepare_row(artifact, metadata, settings)
                    if "uid" not in row or value_is_missing(row["uid"]):
                        raise ValueError("Resumable imports require a non-empty UID")
                    if _source_identity(artifact, metadata)[1] != signature:
                        raise ValueError("Source changed while metadata was being read")
                except (OSError, ValueError) as error:
                    _record_failure(connection, source, str(error))
                    raise ValueError(f"Cannot ingest {source}: {error}") from error
                rows.append(row)
                progress.append((source, signature, str(row["uid"])))
            if skipped_sources:
                cleared = ", ".join("?" for _ in skipped_sources)
                connection.execute(
                    f"DELETE FROM {quote_identifier(FAILURES_TABLE)} "
                    f"WHERE source_path IN ({cleared})",
                    skipped_sources,
                )
            if not rows:
                continue

            uid_sources: dict[str, str] = {}
            for source, _, uid in progress:
                if uid in uid_sources:
                    message = f"Duplicate run UID {uid} in {uid_sources[uid]} and {source}"
                    _record_failure(connection, source, message)
                    raise ValueError(message)
                uid_sources[uid] = source
            if table_exists(connection, table_name):
                uid_frame = pd.DataFrame({"uid": list(uid_sources)})
                connection.register("candidate_uids", uid_frame)
                try:
                    duplicate = connection.execute(
                        f"SELECT c.uid FROM candidate_uids c JOIN {quote_identifier(table_name)} r "
                        f"ON c.uid = CAST(r.{quote_identifier('uid')} AS VARCHAR) LIMIT 1"
                    ).fetchone()
                finally:
                    connection.unregister("candidate_uids")
                if duplicate:
                    source = uid_sources[str(duplicate[0])]
                    message = f"Run UID {duplicate[0]} already committed; affected source: {source}"
                    _record_failure(connection, source, message)
                    raise ValueError(message)

            connection.execute("BEGIN TRANSACTION")
            try:
                inferred_types.update(_insert_batch(connection, table_name, rows, column_types))
                checkpoint = pd.DataFrame(
                    {
                        "source_path": [source for source, _, _ in progress],
                        "signature": [signature for _, signature, _ in progress],
                        "uid": [uid for _, _, uid in progress],
                    }
                )
                connection.register("pending_checkpoint", checkpoint)
                try:
                    connection.execute(
                        f"INSERT INTO {quote_identifier(PROGRESS_TABLE)} "
                        "(source_path, signature, uid) "
                        "SELECT source_path, signature, uid FROM pending_checkpoint"
                    )
                    connection.execute(
                        f"DELETE FROM {quote_identifier(FAILURES_TABLE)} "
                        "WHERE source_path IN (SELECT source_path FROM pending_checkpoint)"
                    )
                finally:
                    connection.unregister("pending_checkpoint")
            except Exception as error:
                connection.execute("ROLLBACK")
                for source, _, _ in progress:
                    _record_failure(connection, source, str(error))
                raise
            else:
                connection.execute("COMMIT")
                imported += len(rows)

        checkpoint_count = _count_rows(connection, PROGRESS_TABLE)
        if not seen or checkpoint_count != len(seen):
            cursor = connection.execute(
                f"SELECT source_path FROM {quote_identifier(PROGRESS_TABLE)}"
            )
            while chunk := cursor.fetchmany(1000):
                missing = next((source for (source,) in chunk if source not in seen), None)
                if missing is not None:
                    message = f"Previously committed source is missing from input: {missing}"
                    _record_failure(connection, missing, message)
                    raise ValueError(message)
            raise ValueError("Input source count does not match committed checkpoints")

        connection.execute("BEGIN TRANSACTION")
        try:
            refresh_summary(connection, settings)
        except Exception:
            connection.execute("ROLLBACK")
            raise
        else:
            connection.execute("COMMIT")
        run_types = table_columns(connection, table_name)
        summary_types = table_columns(connection, str(database_settings["summary_table"]))
    os.link(stage, destination)
    stage.unlink()
    return {
        "database": str(destination),
        "runs_table": table_name,
        "summary_table": database_settings["summary_table"],
        "run_count": checkpoint_count,
        "batch_count": batch_count,
        "column_types": run_types,
        "summary_column_types": summary_types,
        "inferred_types": inferred_types,
        "dry_run": False,
        "resumed": existed,
        "imported": imported,
        "skipped": skipped,
    }


def bulk_import_status(destination: str | Path) -> dict[str, Any]:
    """Inspect authoritative checkpoint and failure records as plain data."""
    target = Path(destination)
    stage = staging_path(target)
    database = stage if stage.is_file() else target
    if not database.is_file():
        raise ValueError(f"No bulk import database or checkpoint exists for {target}")
    with duckdb.connect(str(database), read_only=True) as connection:
        if not all(
            table_exists(connection, name) for name in (META_TABLE, PROGRESS_TABLE, FAILURES_TABLE)
        ):
            raise ValueError(f"Database has no resumable bulk import records: {database}")
        committed = _count_rows(connection, PROGRESS_TABLE)
        rows = connection.execute(
            f'SELECT source_path, "error", CAST(failed_at AS VARCHAR) '
            f"FROM {quote_identifier(FAILURES_TABLE)} ORDER BY source_path"
        ).fetchall()
    return {
        "database": str(target),
        "checkpoint_database": str(database),
        "complete": target.is_file(),
        "committed": committed,
        "failures": [
            {"source_path": source, "error": error, "failed_at": failed_at}
            for source, error, failed_at in rows
        ],
    }
