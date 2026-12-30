"""Recovery tests for transaction-bound bulk import checkpoints."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import duckdb
import pytest

from common_qa.cli.cli import main
from common_qa.ingest import bulk_import_status, resumable_bulk_ingest_initial
from common_qa.ingest.resume import staging_path
from common_qa.ingest.settings import load_settings


def _settings(tmp_path: Path) -> dict[str, object]:
    settings = load_settings()
    settings["database"]["path"] = str(tmp_path / "initial.duckdb")
    return settings


def _artifact(tmp_path: Path, name: str, uid: str | None = None) -> Path:
    path = tmp_path / "store" / name
    path.mkdir(parents=True, exist_ok=True)
    if uid is not None:
        metadata = {
            "uid": uid,
            "model": "model-a",
            "version": "v1",
            "date": "2026-01-01",
            "score": 1.5,
        }
        (path / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    return path


def _interrupted(paths: list[Path]) -> Iterator[tuple[Path, None]]:
    for path in paths[:2]:
        yield path, None
    raise RuntimeError("worker interrupted")


def test_resume_skips_committed_batches_and_publishes_complete_database(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    paths = [_artifact(tmp_path, str(index), str(index)) for index in range(3)]

    with pytest.raises(RuntimeError, match="worker interrupted"):
        resumable_bulk_ingest_initial(_interrupted(paths), settings, batch_size=2)

    destination = Path(settings["database"]["path"])
    assert not destination.exists()
    assert staging_path(destination).is_file()
    assert bulk_import_status(destination)["committed"] == 2

    result = resumable_bulk_ingest_initial(
        ((path, None) for path in paths), settings, batch_size=2
    )

    assert result["resumed"]
    assert result["imported"] == 1
    assert result["skipped"] == 2
    assert result["run_count"] == 3
    assert destination.is_file()
    assert not staging_path(destination).exists()
    assert bulk_import_status(destination)["complete"]
    with duckdb.connect(str(destination)) as connection:
        assert connection.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 3
        assert connection.execute("SELECT run_count FROM run_summary").fetchone()[0] == 3


def test_failed_input_is_recorded_and_retried(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    first = _artifact(tmp_path, "first", "first")
    bad = _artifact(tmp_path, "bad")

    with pytest.raises(ValueError, match="Cannot ingest"):
        resumable_bulk_ingest_initial([(first, None), (bad, None)], settings, batch_size=1)

    destination = Path(settings["database"]["path"])
    status = bulk_import_status(destination)
    assert status["committed"] == 1
    assert len(status["failures"]) == 1
    assert status["failures"][0]["source_path"] == str(bad.resolve())
    _artifact(tmp_path, "bad", "bad")

    result = resumable_bulk_ingest_initial(
        [(first, None), (bad, None)], settings, batch_size=1
    )

    assert result["imported"] == 1
    assert result["skipped"] == 1
    assert bulk_import_status(destination)["failures"] == []


def test_changed_committed_source_blocks_publication(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    paths = [_artifact(tmp_path, str(index), str(index)) for index in range(3)]
    with pytest.raises(RuntimeError):
        resumable_bulk_ingest_initial(_interrupted(paths), settings, batch_size=2)
    first_metadata = paths[0] / "metadata.json"
    first_metadata.write_text(
        json.dumps(
            {
                "uid": "changed",
                "model": "model-a",
                "version": "v1",
                "date": "2026-01-01",
                "score": 1.5,
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Committed source changed"):
        resumable_bulk_ingest_initial(
            ((path, None) for path in paths), settings, batch_size=2
        )

    destination = Path(settings["database"]["path"])
    assert not destination.exists()
    assert bulk_import_status(destination)["committed"] == 2


def test_duplicate_uid_across_batches_can_be_corrected(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    first = _artifact(tmp_path, "first", "same")
    second = _artifact(tmp_path, "second", "same")

    with pytest.raises(ValueError, match="already committed"):
        resumable_bulk_ingest_initial(
            [(first, None), (second, None)], settings, batch_size=1
        )
    destination = Path(settings["database"]["path"])
    assert bulk_import_status(destination)["committed"] == 1
    _artifact(tmp_path, "second", "other")

    result = resumable_bulk_ingest_initial(
        [(first, None), (second, None)], settings, batch_size=1
    )

    assert result["imported"] == 1
    assert result["skipped"] == 1
    assert bulk_import_status(destination)["failures"] == []


def test_missing_committed_source_blocks_publication(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    paths = [_artifact(tmp_path, str(index), str(index)) for index in range(3)]
    with pytest.raises(RuntimeError):
        resumable_bulk_ingest_initial(_interrupted(paths), settings, batch_size=2)

    with pytest.raises(ValueError, match="missing from input"):
        resumable_bulk_ingest_initial([(paths[0], None)], settings, batch_size=1)

    destination = Path(settings["database"]["path"])
    assert not destination.exists()
    assert bulk_import_status(destination)["committed"] == 2


def test_resume_cli_reports_progress_and_json_status(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = _settings(tmp_path)
    _artifact(tmp_path, "first", "first")
    destination = Path(settings["database"]["path"])

    main(
        [
            "ingest-bulk",
            str(tmp_path / "store"),
            "--database",
            str(destination),
            "--resume",
            "--batch-size",
            "1",
        ]
    )

    output = capsys.readouterr().out
    assert "Bulk import complete" in output
    assert "Imported now" in output
    assert "Created database schema" in output
    main(["ingest-bulk-status", str(destination), "--format", "json"])
    status = json.loads(capsys.readouterr().out)
    assert status["complete"]
    assert status["committed"] == 1


def test_resume_dry_run_does_not_create_checkpoint(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    artifact = _artifact(tmp_path, "first", "first")

    result = resumable_bulk_ingest_initial([(artifact, None)], settings, dry_run=True)

    destination = Path(settings["database"]["path"])
    assert result["dry_run"]
    assert "uid" in result["column_types"]
    assert not destination.exists()
    assert not staging_path(destination).exists()
