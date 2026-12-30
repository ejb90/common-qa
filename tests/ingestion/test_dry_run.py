"""Dry-run tests for both ingestion commands and the Python API."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pytest

from common_qa.cli.cli import main
from common_qa.ingest import bulk_ingest_initial, ingest_run
from common_qa.ingest.settings import load_settings


def _settings(tmp_path: Path) -> dict[str, object]:
    settings = load_settings()
    settings["database"]["path"] = str(tmp_path / "runs.duckdb")
    settings["summary"]["mean_columns"] = ["score"]
    return settings


def _artifact(tmp_path: Path, uid: str) -> Path:
    path = tmp_path / "store" / uid
    path.mkdir(parents=True)
    metadata = {
        "uid": uid,
        "model": "model-a",
        "version": "v1",
        "date": "2026-01-01",
        "score": 2.5,
    }
    (path / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    return path


def test_single_dry_run_shows_first_database_schema_without_writing(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    artifact = _artifact(tmp_path, "one")

    result = ingest_run(artifact, None, settings, dry_run=True)

    assert result["dry_run"]
    assert result["would_create_database"]
    assert result["column_types"]["score"] == "DOUBLE"
    assert "uid" in result["column_types"]
    assert "run_count" in result["summary_column_types"]
    assert "mean_score" in result["summary_column_types"]
    assert not Path(settings["database"]["path"]).exists()


def test_single_dry_run_detects_conflicts_without_replacing_rows(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    artifact = _artifact(tmp_path, "one")
    ingest_run(artifact, None, settings)

    with pytest.raises(ValueError, match="already exists"):
        ingest_run(artifact, None, settings, dry_run=True)
    result = ingest_run(artifact, None, settings, clobber=True, dry_run=True)

    assert result["replaced_rows"] == 1
    with duckdb.connect(settings["database"]["path"]) as connection:
        assert connection.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 1


def test_bulk_dry_run_validates_full_input_and_leaves_no_database(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    artifacts = [_artifact(tmp_path, str(index)) for index in range(3)]

    result = bulk_ingest_initial(((artifact, None) for artifact in artifacts), settings,
                                 batch_size=2, dry_run=True)

    assert result["dry_run"]
    assert result["run_count"] == 3
    assert result["batch_count"] == 2
    assert result["column_types"]["score"] == "DOUBLE"
    assert "run_count" in result["summary_column_types"]
    assert not Path(settings["database"]["path"]).exists()


def test_ingest_dry_run_cli_prints_table_headers_and_types(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    artifact = _artifact(tmp_path, "one")
    database = tmp_path / "preview.duckdb"

    main(["ingest", str(artifact), "--database", str(database), "--dry-run"])

    output = capsys.readouterr().out
    assert "Dry run passed" in output
    assert "Proposed database schema" in output
    for heading in ("Table", "Column", "Type", "runs", "run_summary", "score", "DOUBLE"):
        assert heading in output
    assert not database.exists()


def test_bulk_dry_run_cli_prints_counts_and_schema(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "store"
    _artifact(tmp_path, "one")
    _artifact(tmp_path, "two")
    database = tmp_path / "preview-bulk.duckdb"

    main(["ingest-bulk", str(root), "--database", str(database), "--dry-run"])

    output = capsys.readouterr().out
    assert "Bulk dry run passed" in output
    assert "Validated 2 runs" in output
    assert "Proposed database schema" in output
    for heading in ("Table", "Column", "Type", "runs", "run_summary", "score", "DOUBLE"):
        assert heading in output
    assert not database.exists()
