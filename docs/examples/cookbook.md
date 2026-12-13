# Cookbook

Run these recipes in order from a checkout after [installation](../installation.md).
If your checkout installs the earlier `qa-tool` command, substitute that name for `common-qa` below.
Use a fresh database so the example stays separate from your own results.

## Load one known run

```bash
common-qa ingest examples/sample-run --database cookbook.duckdb
```

The [sample metadata](../getting-started.md) supplies model `h2` and version `v1.0.0`.
The bundled run has UID `sample-run-001`. Reuse the database for the next steps.

## Diagnose an empty dashboard

```bash
common-qa doctor --database cookbook.duckdb
```

Check the database location and row count. If the dashboard shows different results,
compare its configured path with the file you just checked. See [Configuration](../configuration.md).

## Export one metric for a spreadsheet

```bash
common-qa report models h2 --database cookbook.duckdb --metric density --format csv --output-dir cookbook-report
```

Open the CSV in `cookbook-report/`. With the single sample run, the mean density
should be 1.41. To investigate timing, repeat with `--metric runtime`.
See [Plots and exports](../plotting.md) for other formats and [Regression gates](../regression-gates.md)
for automated comparisons once you have a baseline and candidate.
