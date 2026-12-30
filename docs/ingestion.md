# Data ingestion

`common-qa ingest` converts one JSON metadata object and its artifact location into a row in DuckDB. The artifact can be a directory or a `.tar`, `.tar.gz`, or `.tgz` archive. Ingestion creates the database on first use, evolves the `runs` schema when new keys appear, records the artifact path, and rebuilds `run_summary` after every insertion.

## Ingest one run

Given this layout:

```text
store/
└── my-run/
    ├── metadata.json
    ├── density.parquet
    └── report.txt
```

run:

```bash
common-qa ingest store/my-run
```

The metadata path defaults to `<artifact_dir>/metadata.json`. Override it when the JSON lives elsewhere:

```bash
common-qa ingest store/my-run --metadata results/my-run.json
```

Choose a destination database explicitly:

```bash
common-qa ingest store/my-run --database results/experiment.duckdb
```

Parent directories and the `.duckdb` file are created automatically.

Preview an ingestion without changing the database:

```bash
common-qa ingest store/my-run --database results/experiment.duckdb --dry-run
```

The dry run reads and validates the artifact and metadata, checks existing UID
and type conflicts, and prints the proposed `runs` and `run_summary` table
headers and storage types. For a new database it also shows the schema that
would be created. Neither the database nor the artifact is changed. The
Python `ingest_run(..., dry_run=True)` API returns the same schema information.

## Ingest a tar archive

Pass an archive in place of the artifact directory:

```bash
common-qa ingest results/my-run.tar.gz
```

The archive can contain nested directories. common-qa uses its sole JSON member as metadata, or prefers a file named `metadata.json` when the archive also contains other JSON artifacts. The Parquet files do not need to be named or referenced by the metadata; recording the archive as the run's artifact location associates every file in it with that run.

An explicit `--metadata` may also name a local JSON file outside the archive. If a local file and an archive member have the same path, the local file takes precedence.

If an archive has several possible metadata JSON files and none is uniquely named `metadata.json`, select the member explicitly using its archive-relative path:

```bash
common-qa ingest results/my-run.tar.gz --metadata output/run.json
```

Ambiguous archives are rejected rather than choosing a JSON file arbitrarily. Metadata is read directly from the archive without extracting it during ingestion. The dashboard safely extracts the archive to a temporary location when you inspect the run's artifacts.

## Metadata format

The JSON document must contain an object at its top level:

```json
{
  "uid": "e2f3bdf2",
  "name": "release density",
  "model": "h2",
  "version": "v2.1.0",
  "date": "2026-11-17T12:30:00Z",
  "density": 1.41,
  "error": 0.003,
  "git_branch": "release",
  "modified": false,
  "provenance": {
    "commit": "abc123"
  }
}
```

Top-level scalar values are stored using DuckDB-compatible native types inferred from the first non-null value for each field. A JSON `null` is treated as an absent value: it does not create or constrain a column, and becomes SQL `NULL` if a later run supplies that field. Dictionaries and lists are serialized as JSON text. The ingestion command adds its own `artifact` value containing the artifact-directory path supplied on the command line.

The analysis interfaces expect these conventional fields:

| Field | Purpose |
| --- | --- |
| `uid` | Stable run identifier. |
| `date` | Sorting and date-window selection. |
| `model` | Default model/device/material grouping. |
| `version` | Default release grouping. |
| `name` | Optional display name; the analysis layer falls back to `uid`. |
| `modified` | Optional filtering of modified runs. |

Any other numeric column is eligible for tables, summaries, and plots.

## Metadata for compute, user, and platform trends

To enable **Trends**, include these optional top-level keys in each run's
`metadata.json`. They are not inferred from scheduler logs, dashboard logins,
or the service account.

| Key | Type and meaning | Used for |
| --- | --- | --- |
| `date` | Run timestamp, preferably ISO 8601 with a UTC offset. | What's New and Trends time windows. |
| `procs` | Positive integer: total process count allocated to the run. | Compute usage, together with wallclock. |
| `wallclock` | Finite, non-negative elapsed time in **seconds**. Convert `HH:MM:SS` before ingestion. | Compute usage, together with process count. |
| `memory_hwm` | Finite, non-negative reported memory high-water mark in one consistent unit. | Mean and peak memory HWM over time. |
| `user` | Run submitter or owner as a string. | Active users and main users by run count. |
| `platform` | Execution environment, cluster, or hardware platform as a string. | Platform activity and compute summaries. |

For example:

```json
{
  "uid": "job-123",
  "model": "h2",
  "version": "v2.0.0",
  "date": "2026-12-07T12:00:00Z",
  "procs": 32,
  "wallclock": 1800.0,
  "memory_hwm": 4096.0,
  "user": "alice",
  "platform": "cluster-a",
  "error": 0.003
}
```

This run contributes `32 * 1800 / 3600 = 16` allocated process-hours. Both
`procs` and `wallclock` must be present and valid in the **same run**. This is
allocated compute usage, not a measurement of CPU utilization. Missing inputs
are excluded from compute totals and reported through coverage counts; they
are not treated as zero usage. Other activity charts still work without them.

Set consistent storage types in ingestion settings when producing these fields:

```toml
[input.types]
procs = "BIGINT"
wallclock = "DOUBLE"
memory_hwm = "DOUBLE"
user = "VARCHAR"
platform = "VARCHAR"
```

These fields remain optional for ordinary ingestion. If using `[input].include`,
include the fields needed for your charts; do not remove them with `exclude`.
Keep their types and units consistent across producers. State whether the
reported memory HWM is per-process or per-job and use the same meaning across
runs; the dashboard does not multiply memory by process count.

Existing metadata names can be mapped in **dashboard** settings without
rewriting stored data:

```toml
[trends]
processes_column = "total_procs"
wallclock_column = "elapsed_seconds"
wallclock_seconds_per_unit = 1.0
memory_column = "memory_hwm"
memory_unit = "MiB"
user_column = "submitter"
platform_column = "cluster"
```

The defaults are `procs`, `wallclock`, `memory_hwm`, `user`, and `platform`.
If wallclock values are stored in hours, set `wallclock_seconds_per_unit = 3600.0`.
`memory_unit` labels the reported values; it does not convert them. `user`
identifies the run owner supplied by the producer, not the web user or the
operating-system account running common-qa. See [Activity tabs](activity.md).
The same field guidance is available with `common-qa ingest --help`.

## Configure ingestion

Create an `ingest.toml` override when metadata keys need selecting or renaming:

```toml
[database]
path = "runs.duckdb"
runs_table = "runs"
summary_table = "run_summary"

[input]
include = ["run_id", "device", "release", "date", "density", "elapsed_seconds"]
exclude = []
artifact_column = "artifact"
required = ["uid", "model", "version", "date"]

[input.rename]
uid = "run_id"
model = "device"
version = "release"

[input.types]
uid = "VARCHAR"
date = "TIMESTAMP"
density = "DOUBLE"
elapsed_seconds = "DOUBLE"

[summary]
distinct_columns = ["model", "version"]
mean_columns = ["density", "elapsed_seconds"]
```

Apply it with:

```bash
common-qa ingest store/my-run --settings ingest.toml
```

An empty `include` list selects every top-level key. `exclude` removes selected keys. Each rename uses the output column on the left and source JSON key on the right.

`required` names stored columns after rename rules have been applied. By default, `uid`, `model`, `version`, and `date` must be present and non-null, and `date` must be parseable. Override the list only when intentionally building a database for a different consumer.

The default settings declare `date = "TIMESTAMP"`; existing text date columns are converted on ingestion when all stored values can be cast. Override the type explicitly if a different representation is required.

The Python API accepts a metadata dictionary directly: `ingest_run(artifact_path, metadata_dict, settings)`, using settings from `common_qa.ingest.settings.load_settings`. For multiple runs, use `ingest_runs` to reuse one connection and transaction and refresh the summary once:

```python
from common_qa.ingest import ingest_runs
from common_qa.ingest.settings import load_settings

settings = load_settings("ingest.toml")
metadata_1 = {"uid": "1", "model": "model-a", "version": "v1", "date": "2026-01-01"}
metadata_2 = {"uid": "2", "model": "model-a", "version": "v1", "date": "2026-01-02"}
runs = [
    ("store/run-1", metadata_1),
    ("store/run-2", metadata_2),
]
results = ingest_runs(runs, settings)
```

Here `metadata_1` and `metadata_2` are Python dictionaries; they do not need to be written to JSON files. Each pair can also use a metadata JSON path, an archive member path, or `None` for discovery. An iterable or generator can supply the pairs. The function returns one result per run in input order, applies the same `force` and `clobber` rules as `ingest_run`, and rolls back all database changes if any run fails. An empty iterable leaves the database untouched. Rows are still validated and inserted individually, so gains depend on the workload and database size. Keep transactions reasonably sized for very large imports.

`[input.types]` optionally declares authoritative DuckDB types. Supported declarations are `BIGINT`, `BOOLEAN`, `DATE`, `DOUBLE`, `JSON`, `TIMESTAMP`, `TIMESTAMPTZ`, and `VARCHAR`. Declared columns are created even when their first value is `null`. Every non-null value is checked before the database schema is changed; incompatible values reject the complete ingestion. Undeclared fields continue to infer their type from their first non-null value. When a new type is inferred, the CLI prints a warning and ready-to-copy `[input.types]` entries; later rows using the already established type do not repeat that warning.

## Schema evolution

The first row creates the `runs` table. For later rows, ingestion:

1. compares incoming fields with existing columns;
2. adds missing columns using the incoming DuckDB type;
3. inserts values for the fields present in that run;
4. leaves other existing columns null;
5. replaces `run_summary` with freshly calculated values.

`run_summary` always contains `refreshed_at` and `run_count`. It also contains `<column>_count` for configured distinct columns and `mean_<column>` for configured numeric mean columns.

!!! warning "Type changes"

    Each DuckDB column has one nullable type. Schema evolution adds columns and safely widens integer columns to `DOUBLE` when a later run supplies a floating-point value. Other incompatible type changes are rejected rather than silently converting data. A configured type takes precedence over inference. Keep the type of a metadata key consistent across runs.

## Recover or replace a duplicate UID

Ordinary ingestion rejects a `uid` that already exists. If a previous ingestion left exactly one incomplete row, replace it with complete metadata using:

```bash
common-qa ingest store/recovered-run --force
```

`--force` checks the stored row against the current `required` list and refuses to overwrite a complete run.

To deliberately replace a complete run—or collapse several legacy duplicate rows into one validated row—use the stronger option:

```bash
common-qa ingest store/replacement-run --clobber
```

`--clobber` deletes every row with the incoming UID, then inserts the replacement inside the same transaction. The replacement must still satisfy required-field and type validation. The option changes rows only; it preserves the existing table and its column types. `--force` and `--clobber` cannot be combined.

## Bulk creation of a new database

Use `ingest-bulk` for a large initial load. It scans the direct children of one
directory, importing each artifact directory and supported tar archive. Other
files are skipped. Each directory must contain `metadata.json`; archives use
the same metadata discovery rules as `ingest`.

```bash
common-qa ingest-bulk store --database initial.duckdb --batch-size 1000
```

Preview the full import, including the proposed table headers and types,
before creating the database:

```bash
common-qa ingest-bulk store --database initial.duckdb --batch-size 1000 --dry-run
```

The bulk dry run validates all rows and duplicate UIDs, reports run and batch
counts, and discards its temporary staging database. It does not create the
requested destination. It uses temporary disk space to validate a large
import while keeping Python memory bounded.

The destination must not exist. This command prepares rows in bounded batches
and inserts each batch with one DuckDB statement. It checks required values,
configured types, schema compatibility, and duplicate UIDs across the full
import. It refreshes the summary once. The entire import is one transaction in
a staging database in the destination directory; a failure removes that
database and leaves the destination absent. A successful import is published
without replacing a destination that appeared in the meantime. The destination
filesystem must support hard links for that final publication. The transaction
and staging database can use substantial disk space on a very large import;
`--batch-size` bounds Python row memory, not database transaction storage.

The Python API also accepts a generator of artifact and metadata pairs, so
parallel extraction can supply metadata dictionaries directly without writing
one JSON file per archive:

```python
from common_qa.ingest import bulk_ingest_initial
from common_qa.ingest.settings import load_settings

settings = load_settings("ingest.toml")
settings["database"]["path"] = "initial.duckdb"
result = bulk_ingest_initial(
    ((archive_path, metadata_dict) for archive_path, metadata_dict in extracted_runs),
    settings,
    batch_size=1000,
)
```

To measure database writing on a given machine, run
`uv run python examples/benchmark_bulk_ingest.py --bulk-runs 5000 --single-runs 100`.
The script supplies metadata dictionaries and excludes archive extraction; measure
real archive traversal and extraction separately for a production workload.

### Resume an interrupted bulk import

For large imports that may be interrupted, opt into batch checkpoints:

```bash
common-qa ingest-bulk store --database initial.duckdb --batch-size 1000 --resume
```

This creates `initial.duckdb.bulk-partial.duckdb` beside the requested
destination. Each committed batch records its run rows and per-source checkpoint
in one transaction. The requested `initial.duckdb` appears only after every
source in the current input set has been checked and imported. Rerun the same
command after an interruption or extraction failure. It skips committed sources
and retries pending ones. The output shows total, newly imported, and skipped
runs, followed by the created table headers and types.

Inspect progress and recorded per-source failures without changing the import:

```bash
common-qa ingest-bulk-status initial.duckdb
common-qa ingest-bulk-status initial.duckdb --format json
```

The status command reads the checkpoint database while the import is partial
and the final database once complete. It reports committed counts and failures
in machine-readable JSON. Failed batches are rolled back; their committed
predecessors remain. Fix a failed, uncommitted input and rerun. A committed
source that changes, or disappears from the next input set, blocks publication
rather than silently replacing it. To intentionally rebuild with changed
committed sources, choose a new destination or remove the partial checkpoint
database after verifying it is no longer needed.

Source identity uses the resolved path, file size, modification time, inode,
and supplied metadata. For directories, it also includes the metadata file's
stat when available. It does not hash every archive byte or recursively inspect
other directory artifacts. Keep source files stable during an import and use
content-addressed or immutable archive storage when stronger change detection
is required. A resume scans the input directory again; it skips metadata
extraction for unchanged committed sources. The partial database needs space
for all committed batches. One DuckDB writer may resume it at a time.

`--resume --dry-run` validates the complete input and prints the proposed
table schema without changing either the destination or an existing checkpoint.
It does not advance checkpoints. The ordinary bulk command without `--resume`
retains its all-or-nothing transaction behavior.

Declare stable column types in `[input.types]` for large imports. Inferred
types follow the first non-null batch and compatible widening rules. Bulk
creation rejects existing databases; use the ordinary `ingest` command or
`ingest_runs` API to add or replace runs in an existing database. Interrupted
imports start again from the beginning; checkpointed resumption is tracked
separately in [issue #3](https://github.com/ejb90/common-qa/issues/3).

## Ingest several directories

The command accepts one artifact directory or tar archive at a time. A shell loop can ingest an existing store:

```bash
for run_dir in store/*; do
  [ -f "$run_dir/metadata.json" ] || continue
  common-qa ingest "$run_dir"
done
```

For automated pipelines, stop on the first failed ingestion and publish the database only after the complete batch succeeds.

## Operational considerations

- A duplicate `uid` is rejected. `--force` may replace exactly one matching row only when that stored row is incomplete under the current `required` policy; it never overwrites a complete run.
- `--clobber` is the explicit destructive alternative: it deletes every existing row with the incoming UID and inserts the new validated row, even when the old run is complete. It does not bypass required-field or type validation, and it does not recreate the table schema. `--force` and `--clobber` are mutually exclusive.
- Use one writer at a time. Do not let the dashboard or another job write the same DuckDB file concurrently.
- Configure `[database].artifact_root` for every dashboard deployment and store artifact paths that resolve inside it. Relative database paths may be relative to the process working directory or to `artifact_root`, but their canonical target must remain beneath the configured root.
- When modifying `runs` outside common-qa, rebuild `run_summary` before relying on the Overview page.
- For remote deployment, publish complete database-and-artifact snapshots rather than replacing a live database in place. See [Deployment](deployment.md).

## Run status for model failure trends

Include `status`, `model`, `date`, and `platform` in run metadata to track the
fraction of failing models by platform and time, for example:

```json
{"uid": "run-123", "model": "h2", "version": "v2.1.0", "date": "2026-12-08T12:00:00Z", "platform": "cluster-a", "status": "failed"}
```

Keep `status` and `platform` in ingestion include/exclude rules, and declare
them as `VARCHAR` when using explicit field types. A custom status field or
exit-code column can be mapped with `[trends].status_column`, `failed_statuses`,
and `passed_statuses`. Missing and unrecognised outcomes are reported as
unknown, not silently treated as passes. See [model failure rates](activity.md#model-failure-rates-and-platform-robustness).

When runs include a `step` metadata column, the dashboard sidebar offers a Step filter. Selecting a step restricts the runs used for model and version averages; “All steps” retains every run.
