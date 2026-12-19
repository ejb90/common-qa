# Development

Install the development tools and documentation toolchain:

```bash
uv sync --group dev --extra docs
```

## Package responsibilities

| Package | Responsibility |
| --- | --- |
| `common_qa.core` | DuckDB loading, schema normalization, run aggregation, collection selection, comparisons, settings helpers, and Plotly figure builders. |
| `common_qa.webapp` | Streamlit-specific widgets, styling, navigation, artifact browsing, and download controls. |
| `common_qa.cli` | Rich Click command tree, Rich terminal tables, and file export orchestration. |
| `common_qa.ingest` | JSON/artifact ingestion, evolving DuckDB schema, and summary refresh. |

Keep data calculations in `common_qa.core` whenever they are useful to both the web and command-line interfaces.

## Repository layout

```text
common_qa/
├── cli/       # Rich Click commands and terminal rendering
├── core/      # Shared queries, comparisons, plots, and settings
├── ingest/    # JSON and artifact ingestion
└── webapp/    # Streamlit application and views
tests/         # Unit and application tests
docs/          # MkDocs documentation
examples/      # Small inputs that can be run locally
```

## Checks

Format and lint all packages and tests:

```bash
uv run ruff format common_qa tests
uv run ruff check common_qa tests
```

Run the focused test suite:

```bash
uv run pytest tests/cli tests/app tests/core tests/ingestion -o addopts=''
```

Run the complete release check locally:

```bash
uv run ruff check .
uv run ruff format --check
uv run pytest
uv build
uv run twine check dist/*
uv run mkdocs build --strict
```

The default test command measures statement and branch coverage across the complete `common_qa` package, including the Streamlit application. The build fails below 80% total coverage. HTML detail is written to `htmlcov/`, while `coverage.xml` is available for CI integrations.

## Build documentation

Preview the site locally:

```bash
uv run mkdocs serve
```

Build a static site:

```bash
uv run mkdocs build --strict
```

The generated site is written to `site/` and is intentionally not committed.

## Releases

Set the release version in `pyproject.toml`, merge it to `main`, and let the `Tag` workflow create the matching `vX.Y.Z` tag. Alternatively, push a verified tag manually:

```bash
git tag v0.1.0
git push origin v0.1.0
```

Branch, pull-request, and tagged-release checks all invoke
`.github/workflows/validate.yml`. The reusable workflow runs Ruff, the supported
Python test matrix, strict documentation, package and metadata validation, and
a clean installed-wheel CLI smoke test. The tag-triggered `Publish` workflow
uses the exact distributions uploaded by that validation run; it does not
rebuild them. The validated distributions are attached to the GitHub Release.
Twine publishing through the configured `pypi` trusted-publishing environment
is disabled unless the repository variable `PYPI_PUBLISH_ENABLED` is exactly
`true`. Read the Docs is triggered after the release when
`READTHEDOCS_API_KEY` is configured.

The CI type check runs `uv run ty check common_qa` as an advisory check while existing diagnostics are addressed. Ruff, tests, and the strict documentation build remain required checks.

## Release checks

Run the same checks enforced by continuous integration:

```sh
uv run ruff check --diff
uv run ruff format --check
uv run pytest
uv build
uv run twine check dist/*
uv run mkdocs build --strict
```

CI also installs the built wheel into a clean environment and invokes
`common-qa --version`, `common-qa --help`, and `common-qa doctor --help`. Tagged
releases run the same reusable validation workflow and publish the already
validated distributions as GitHub Release assets rather than rebuilding them.
PyPI upload remains disabled until the repository variable
`PYPI_PUBLISH_ENABLED` is set to `true`.

Use `uv run ruff format .` before opening a pull request to apply formatting.

## Local documentation preview

Preview the documentation locally:

```sh
uv run mkdocs serve
```

Then open <http://127.0.0.1:8000>.

## Releases

Update the version in `pyproject.toml` and merge it to `main`. The `Tag` workflow creates the corresponding `vX.Y.Z` tag; the tag-triggered `Publish` workflow validates, releases, and publishes the package. See the [release guide](releases.md) for the required PyPI and Read the Docs configuration.
