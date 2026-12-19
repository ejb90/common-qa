# common-qa

Part of the Common Tools suite. [common-tools](https://ejb90.github.io/common-tools/) · [common-analysis](https://ejb90.github.io/common-analysis/) · [common-models](https://ejb90.github.io/common-models/) · [common-qa](https://ejb90.github.io/common-qa/) · [common-workflows](https://ejb90.github.io/common-workflows/)

common-qa is a small system for collecting, browsing, comparing, and exporting quality-assurance run data. It stores run metadata in DuckDB, retains a link to each run's artifact directory, and offers the same analysis through a Streamlit web application or a Rich-powered command line.

!!! tip "Try the hosted example"
    Explore the example database in the [hosted Streamlit demo](https://apptool-kgot2gkatwwj5qzxn5esrm.streamlit.app/).

![common-qa architecture](assets/architecture.svg){ loading=lazy }

## Choose an interface

| Need | Use |
| --- | --- |
| Explore runs interactively, filter, inspect artifacts, or compare individual runs | [Web application](web-app.md) |
| Automate reports, save plots, or work over SSH | [Command line](cli.md) |
| Add a new run and refresh the overview summary | [Ingestion](ingestion.md) |
| Install optional PNG or documentation support | [Installation](installation.md) |
| Choose plot and export formats | [Plots and exports](plotting.md) |
| Preserve, verify, or recover a comparison | [Comparison archives](comparison-archives.md) |
| See recent run data, compute usage, memory, users, and platforms over time | [Activity and trends](activity.md) |
| Find individual runs unusual in a metric within the same model/version | [Outlier runs](outliers.md) |
| Fail CI when metrics exceed a versioned tolerance policy | [Regression gates](regression-gates.md) |

## Key ideas

- **One DuckDB database.** `runs` contains one row per run. `run_summary` contains precomputed overview values.
- **Flexible metadata.** The required source fields are `uid`, `date`, and configured model/version columns. New JSON keys become new DuckDB columns when ingested.
- **Artifact-aware.** The `artifact` column points to the directory that holds detailed outputs such as Parquet time series.
- **Shared calculations.** `common_qa.core` owns the database queries, selections, comparisons, and Plotly figure builders used by both interfaces.

## Typical workflow

```text
metadata.json + artifact directory
        │
        ▼
common-qa ingest
        │
        ▼
runs.duckdb  ──────────► Streamlit dashboard ──► comparison archive
        │
        └──────────────► common-qa reports / comparisons ──► comparison archive
```

Start with [Getting started](getting-started.md), then use the [Configuration](configuration.md) guide to adapt paths and views to your data.

## Common Tools suite

common-qa is the run tracking and regression comparison part of Common Tools.
`common-models` describes geometry and materials, while `common-analysis`
reads and analyses simulation results. These are independent projects; a
direct analysis-to-QA integration is not yet provided.

The distribution and command-line interface are named `common-qa`; the Python
import is `common_qa`.
