"""Tests for initial database bulk ingestion."""

from __future__ import annotations

import json
import tarfile
from io import BytesIO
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


def _artifact(tmp_path: Path, name: str, metadata: dict[str, object]) -> Path:
    path = tmp_path / "artifacts" / name
    path.mkdir(parents=True)
    (path / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    return path


def _metadata(uid: str, score: object) -> dict[str, object]:
    return {
        "uid": uid,
        "model": "model-a",
        "version": "v1",
        "date": "2026-01-01",
        "score": score,
    }


def test_bulk_import_batches_and_preserves_single_run_path(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    paths = [_artifact(tmp_path, str(i), _metadata(str(i), i + 0.5)) for i in range(5)]
    result = bulk_ingest_initial(((path, None) for path in paths), settings, batch_size=2)

    assert result["run_count"] == 5
    with duckdb.connect(result["database"]) as connection:
        assert connection.execute("SELECT COUNT(*), AVG(score) FROM runs").fetchone() == (5, 2.5)
        assert connection.execute("SELECT run_count, mean_score FROM run_summary").fetchone() == (
            5,
            2.5,
        )
    extra = _artifact(tmp_path, "extra", _metadata("extra", 6.5))
    ingest_run(extra, None, settings)
    with duckdb.connect(result["database"]) as connection:
        assert connection.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 6


def test_bulk_import_reconciles_columns_across_batches(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    first = _artifact(tmp_path, "first", _metadata("first", 1))
    second_metadata = _metadata("second", 2.5)
    second_metadata["new_metric"] = 4
    second = _artifact(tmp_path, "second", second_metadata)

    bulk_ingest_initial([(first, None), (second, None)], settings, batch_size=1)

    with duckdb.connect(settings["database"]["path"]) as connection:
        assert connection.execute(
            "SELECT uid, score, new_metric FROM runs ORDER BY uid"
        ).fetchall() == [("first", 1.0, None), ("second", 2.5, 4)]


def test_bulk_import_duplicate_uid_rolls_back_and_leaves_no_database(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    first = _artifact(tmp_path, "first", _metadata("same", 1))
    second = _artifact(tmp_path, "second", _metadata("same", 2))

    with pytest.raises(ValueError, match="Duplicate run UID"):
        bulk_ingest_initial([(first, None), (second, None)], settings, batch_size=1)

    assert not Path(settings["database"]["path"]).exists()


def test_bulk_import_invalid_later_batch_rolls_back(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    settings["input"]["types"]["score"] = "DOUBLE"
    first = _artifact(tmp_path, "first", _metadata("first", 1))
    bad = _artifact(tmp_path, "bad", _metadata("bad", "not a number"))

    with pytest.raises(ValueError, match="score"):
        bulk_ingest_initial([(first, None), (bad, None)], settings, batch_size=1)

    assert not Path(settings["database"]["path"]).exists()


def test_bulk_import_refuses_existing_database(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    database = Path(settings["database"]["path"])
    database.write_bytes(b"existing")
    artifact = _artifact(tmp_path, "one", _metadata("one", 1))

    with pytest.raises(ValueError, match="new database"):
        bulk_ingest_initial([(artifact, None)], settings)

    assert database.read_bytes() == b"existing"


def test_bulk_import_accepts_metadata_dict_without_json(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    artifact = tmp_path / "artifact"
    artifact.mkdir()

    result = bulk_ingest_initial([(artifact, _metadata("direct", 3))], settings)

    with duckdb.connect(result["database"]) as connection:
        assert connection.execute("SELECT uid, score FROM runs").fetchone() == ("direct", 3)


def test_bulk_command_imports_tar_archive(tmp_path: Path) -> None:
    root = tmp_path / "archives"
    root.mkdir()
    archive_path = root / "run.tar.gz"
    payload = json.dumps(_metadata("archived", 4)).encode()
    with tarfile.open(archive_path, "w:gz") as archive:
        member = tarfile.TarInfo("metadata.json")
        member.size = len(payload)
        archive.addfile(member, BytesIO(payload))
    database = tmp_path / "archive.duckdb"

    main(["ingest-bulk", str(root), "--database", str(database)])

    with duckdb.connect(str(database)) as connection:
        assert connection.execute("SELECT uid FROM runs").fetchone()[0] == "archived"


def test_bulk_command_imports_direct_children(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "artifacts"
    _artifact(tmp_path, "one", _metadata("one", 1))
    _artifact(tmp_path, "two", _metadata("two", 2))
    (root / "README.txt").write_text("skip", encoding="utf-8")
    database = tmp_path / "bulk.duckdb"

    main(["ingest-bulk", str(root), "--database", str(database), "--batch-size", "1"])

    assert "Ingested 2 runs" in capsys.readouterr().out
    with duckdb.connect(str(database)) as connection:
        assert connection.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 2
