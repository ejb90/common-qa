# Installation

common-qa requires Python 3.11 or newer. The base installation includes command-line reporting, ingestion, interactive Plotly output, and CSV/Parquet export. Install the `web` extra to use the dashboard.

## Install from PyPI

These commands require `common-qa` to have been published to PyPI. Until a
release is available, use [a checkout](#install-from-a-checkout).

=== "pip"

    Install common-qa into the active Python environment:

    ```bash
    python -m pip install common-qa
    ```

=== "uv tool"

    Install the command into an isolated, managed environment:

    ```bash
    uv tool install common-qa
    ```

The installation provides one command tree:

| Command | Purpose |
| --- | --- |
| `common-qa ingest` | Add one run's metadata to DuckDB. |
| `common-qa serve` | Start the Streamlit dashboard. |
| `common-qa report models`, `versions`, `breakdown` | Generate terminal reports, plots, and tabular exports. |
| `common-qa compare` | Compare runs, versions, models, or collections and save a snapshot. |

Verify the installation with `common-qa --help`.

The installed executable is `common-qa`. Ingestion, reporting, comparison, and the web application are exposed as subcommands such as `common-qa ingest`, `common-qa report`, and `common-qa serve`.

## Optional extras

Optional features are kept out of the base environment.

| Extra | Adds | Required when |
| --- | --- | --- |
| `web` | Streamlit | Running the dashboard with `common-qa serve`. |
| `png` | Kaleido | Writing static Plotly PNG files. |
| `docs` | MkDocs, Material for MkDocs, and mkdocstrings | Building or previewing this documentation. |

Install an extra with the package:

=== "pip"

    ```bash
    python -m pip install "common-qa[web]"
    python -m pip install "common-qa[png]"
    python -m pip install "common-qa[docs]"
    ```

=== "uv tool"

    ```bash
    uv tool install "common-qa[png]"
    ```

Combine extras when both are needed:

```bash
python -m pip install "common-qa[png,docs]"
```

!!! note "PNG browser requirement"

    Kaleido also needs access to a compatible Chrome or Chromium browser. common-qa checks for the optional Python dependency before running and reports an actionable error if PNG rendering is unavailable.

## Install from a checkout

Clone the repository, then let uv create the project environment:

```bash
git clone https://github.com/ejb90/common-qa.git
cd common-qa
uv sync --no-dev
```

Add only the optional features you need:

```bash
uv sync --no-dev --extra web
uv sync --no-dev --extra png
uv sync --no-dev --extra docs
```

For contribution work, install test, lint, release, and documentation tools:

```bash
uv sync --group dev --extra docs --extra web
```

Run project commands from a checkout with `uv run`, for example:

```bash
uv run common-qa --help
uv run --extra web common-qa serve
```

## Upgrade or remove

With pip:

```bash
python -m pip install --upgrade common-qa
python -m pip uninstall common-qa
```

With uv tool:

```bash
uv tool upgrade common-qa
uv tool uninstall common-qa
```
