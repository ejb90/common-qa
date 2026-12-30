"""Ingest JSON run metadata and artifact directories into DuckDB."""

from common_qa.ingest.bulk import bulk_ingest_initial
from common_qa.ingest.core import ingest_run, ingest_runs

__all__ = ["bulk_ingest_initial", "ingest_run", "ingest_runs"]
