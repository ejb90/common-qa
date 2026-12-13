"""Ingest JSON run metadata and artifact directories into DuckDB."""

from common_qa.ingest.core import ingest_run, ingest_runs

__all__ = ["ingest_run", "ingest_runs"]
