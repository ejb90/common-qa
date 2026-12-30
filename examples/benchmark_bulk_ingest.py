"""Measure database-writing time for synthetic initial and single-run ingestion."""

from __future__ import annotations

import argparse
import tempfile
from pathlib import Path
from time import perf_counter

from common_qa.ingest import bulk_ingest_initial, ingest_run
from common_qa.ingest.settings import load_settings


def metadata(index: int) -> dict[str, object]:
    return {
        "uid": f"run-{index}",
        "model": "model-a",
        "version": "v1",
        "date": "2026-01-01",
        "score": float(index),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bulk-runs", type=int, default=5000)
    parser.add_argument("--single-runs", type=int, default=100)
    parser.add_argument("--batch-size", type=int, default=1000)
    args = parser.parse_args()
    if args.bulk_runs < 1 or args.single_runs < 1 or args.batch_size < 1:
        parser.error("run counts and batch size must be positive")

    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        artifact = root / "artifact"
        artifact.mkdir()
        settings = load_settings()
        settings["database"]["path"] = str(root / "bulk.duckdb")

        start = perf_counter()
        bulk_ingest_initial(
            ((artifact, metadata(index)) for index in range(args.bulk_runs)),
            settings,
            batch_size=args.batch_size,
        )
        bulk_seconds = perf_counter() - start

        settings["database"]["path"] = str(root / "single.duckdb")
        start = perf_counter()
        for index in range(args.single_runs):
            ingest_run(artifact, metadata(index), settings)
        single_seconds = perf_counter() - start

        print(f"Bulk: {args.bulk_runs} rows in {bulk_seconds:.3f}s")
        print(f"Single-run path: {args.single_runs} rows in {single_seconds:.3f}s")
        print("Metadata is supplied as dictionaries; archive extraction is excluded.")


if __name__ == "__main__":
    main()
