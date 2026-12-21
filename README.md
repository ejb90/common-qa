<p align="center">
  <img src="docs/assets/logo.svg" width="72" height="72" alt="common-qa logo">
</p>

# common-qa

[![Tests and coverage](https://github.com/ejb90/common-qa/actions/workflows/test.yml/badge.svg)](https://github.com/ejb90/common-qa/actions/workflows/test.yml)
[![Documentation](https://github.com/ejb90/common-qa/actions/workflows/pages.yml/badge.svg)](https://ejb90.github.io/common-qa/)
[![License](https://img.shields.io/github/license/ejb90/common-qa)](LICENSE.md)

common-qa collects run metadata in DuckDB and provides a command line and optional Streamlit dashboard for comparing results, exporting reports and tracking regressions.

Part of the [Common Tools suite](https://ejb90.github.io/common-tools/).

## Quick start

From a checkout with [uv](https://docs.astral.sh/uv/) and Python 3.11+, ingest the included sample.

```sh
uv sync --locked --extra web
uv run --locked --extra web common-qa ingest examples/sample-run
uv run --locked --extra web common-qa report models h2 --metric density
uv run --locked --extra web common-qa serve
```

Open <http://localhost:8501> for the dashboard. Ingestion creates a local database.

## Documentation

[Read the documentation](https://ejb90.github.io/common-qa/)

[Getting started](https://ejb90.github.io/common-qa/getting-started/) · [Deployment](https://ejb90.github.io/common-qa/deployment/) · [API](https://ejb90.github.io/common-qa/api/)

## Development

Run the documentation build and checks from the repository root.

```sh
uv run --locked --extra docs --extra web mkdocs build --strict
uv run --locked --group dev --extra web pytest
```

## Contributing

See the [contributing guide](https://github.com/ejb90/common-tools/blob/main/CONTRIBUTING.md).

## Licence

[MIT licence](LICENSE.md).
