# Contributing

This is an independent community project. Develop in a local clone or your own
fork under the [MIT license](LICENSE); sending changes upstream is optional.

## Setup and checks

Use Python 3.11+ and follow the [virtual environment setup](README.md#install).
Then install the development dependencies and run checks locally:

```console
python -m pip install -e ".[dev]"
python -m ruff check src tests
python -m ruff format --check src tests
python -m unittest discover -v
python -m build
```

Tests run offline by default. For an optional bounded TestNet check, set
`QAN_TOOLS_LIVE=1` and run `python -m unittest tests.test_live -v`.

## CI policy

Upstream CI runs on pushes to `main` and manual runs authorised through GitHub
repository write access. Pull requests and other external activity do not trigger
upstream CI. Run checks locally or enable Actions in your own fork, where the
workflow supports pushes to `main` and manual execution.

## Changes

- Keep library logic separate from CLI presentation.
- Use exact integers for amounts, UTC timestamps and explicit coverage/errors.
- Reuse collection and cache logic; justify additional runtime dependencies.
- Add focused behavioral tests and update user documentation with each change.
- Use supported official read-only APIs; signing, key handling and telemetry are
  outside the project's scope.
- Keep commits focused, with precise English Conventional Commit messages.
- Exclude credentials, local caches, generated exports and internal notes.

If you submit a pull request, briefly describe the change and checks performed.
Contributions use the project's MIT license.

## Code boundaries

`core` handles RPC, SQLite, network configuration and low-level parsing.
`transactions` coordinates scans and writes transaction exports. `dataset` owns
the shared transaction result, fields and ordering helpers used by offline
analysis. Existing imports from `transactions` and `graph` remain supported.

`investigation` composes analysis over collected or recorded data. Reuse row
calculations directly when only part of a report is needed. The CLI modules
share setup and writing through `cli_support`. Format-specific graph and HTML
writers consume the analysis results.

## Optional browser checks

HTML export requires no Node.js runtime. Its browser checks use a separately
installed Playwright package and a local Chrome/Chromium executable. Set
`PLAYWRIGHT_MODULE` to that package's absolute path and `BROWSER_EXECUTABLE` to
the browser, then run:

```console
node tests/browser_graph.mjs path/to/graph.html
node tests/browser_graph_isolates.mjs path/to/graph.html
```

The isolated-address check needs an artifact with a transaction between different
addresses as its template. It creates its own in-memory browser fixtures.

Keep local browser dependencies and generated artifacts under ignored `.qan-tools/`.
