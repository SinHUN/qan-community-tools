# QAN Community Tools

Read-only Python tools for exporting and analyzing public QANplatform blockchain
data. Independent community project; not an official QANplatform SDK.

![Recorded QAN TestNet transactions: one source, three branches and a shared destination](examples/images/testnet-flow.png)

Six successful transactions form three chronological paths over 18 seconds on
QAN TestNet. Each arrow represents a recorded transaction of 0.0005 native units.
[Explore the visual examples](examples/README.md) for readable graphs, exact
ranges and downloadable HTML files that open locally without installation.

## Features

- Export top-level transactions from an inclusive block range or the last N blocks.
- Filter by address, direction and transaction status.
- Write CSV with a JSON metadata sidecar, or a single JSON document.
- Preserve full hashes, exact native amounts, timestamps and receipt-derived fees.
- Resume interrupted scans using a local SQLite cache with block-hash checks.
- Summarize per-address native values, transaction status, fees, counterparties,
  daily activity and observed activity gaps.
- Trace chronological transaction paths and analyze address relationships,
  centrality, dispersion, consolidation and analyst-reference exposure.
- Detect configurable circular, frequency, amount, inactivity and activity-change
  patterns within the collected coverage.
- Export individual or aggregated graphs as JSON, CSV, GraphML, GEXF, DOT and
  self-contained interactive HTML.

## Supported network

| Network | Chain ID | Default RPC |
| --- | --- | --- |
| QAN TestNet | 1121 | `https://rpc-testnet.qanplatform.com` |

`--rpc-url` accepts a compatible TestNet endpoint; chain ID 1121 is required.

## Install

Requires Python 3.11+. Graph processing uses NetworkX 3.6; no scientific extras
are required.

```console
python -m venv .venv
```

Activate with `.venv\Scripts\Activate.ps1` in PowerShell, or
`source .venv/bin/activate` on macOS/Linux. Then:

```console
python -m pip install -e .
qan-tools --help
```

## Usage

```console
qan-tools export --last-blocks 100 --format json --output transactions.json
qan-tools export --from-block 4262000 --to-block 4262099 --output transactions.csv
qan-tools export --last-blocks 100 --address 0x1a8dcfe5ddf282613d46eb5d790119cecd31d972 --direction outgoing --output transactions.csv
qan-tools export --resume --output transactions.csv
qan-tools wallet --last-blocks 100 --address 0x1a8dcfe5ddf282613d46eb5d790119cecd31d972 --output wallet.json
qan-tools graph build --input transactions.json --format html --output graph.html
qan-tools graph trace --input transactions.json --start-address 0x1a8dcfe5ddf282613d46eb5d790119cecd31d972 --max-depth 2 --output trace.json
```

CSV creates `transactions.csv.metadata.json`. Repeat `--address` for multiple
addresses; use `--status success` or `--status failed` to filter receipt status.
`python -m qan_tools` is equivalent to `qan-tools`.

Progress goes to stderr. JSON supports `--output -`; CSV stdout also requires
`--metadata-output PATH`. Existing output files are replaced.

## Coverage and limits

- Scans cover at most 10,000 blocks per request and hold matching rows in memory.
- Only top-level native transaction activity is included: no token transfers,
  internal transfers or account balance reconciliation.
- `value_*` is the requested value, including for failed transactions.
- Missing blocks/receipts produce `complete: false` and a nonzero exit status.
- API availability and chain reorganizations can affect results; checks do not
  guarantee finality or an atomic snapshot.

See [export formats](docs/export-schema.md) and
[collection, recovery and Python usage](docs/usage.md).
For wallet report fields and counting rules, see [wallet activity](docs/wallet.md).
See [transaction graphs and analysis](docs/graph.md), [transaction patterns](docs/patterns.md)
and [local HTML artifacts](docs/html.md) for CLI and Python semantics.
[Visual examples](examples/README.md) demonstrate recorded TestNet fund flows,
dispersion and consolidation, with commands to reproduce each view.

## Development

See [Contributing](CONTRIBUTING.md) and [Changelog](CHANGELOG.md).

## License

[MIT](LICENSE).
