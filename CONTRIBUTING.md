# Contributing

## Setup and checks

Use Python 3.11+ in a virtual environment:

```console
python -m pip install -e ".[dev]"
python -m ruff check src tests
python -m ruff format --check src tests
python -m unittest discover -v
python -m build
```

Tests run offline by default. To run the bounded TestNet test, set
`QAN_TOOLS_LIVE=1` and run `python -m unittest tests.test_live -v`.

## Changes

- Keep library logic separate from CLI presentation.
- Use exact integers for amounts, UTC timestamps and explicit coverage/errors.
- Reuse collection and cache logic; justify additional runtime dependencies.
- Add focused behavioral tests and update user documentation with each change.
- Use supported official read-only APIs; signing, key handling and telemetry are
  outside the project's scope.
- Keep commits focused, with precise English Conventional Commit messages.
- Exclude credentials, local caches, generated exports and internal notes.

Contributions are licensed under [MIT](LICENSE).

## Optional browser checks

HTML export requires no Node.js runtime. Its browser checks use a separately
installed Playwright package and a local Chrome/Chromium executable. Set
`PLAYWRIGHT_MODULE` to that package's absolute path and `BROWSER_EXECUTABLE` to
the browser, then run `node tests/browser_graph.mjs path/to/graph.html`.
Run `node tests/browser_graph_isolates.mjs path/to/graph.html` to check isolated
addresses, using an artifact with a transaction between different addresses as
the template. The check creates its own in-memory browser fixtures.
Keep local browser dependencies and generated artifacts under ignored `.qan-tools/`.
