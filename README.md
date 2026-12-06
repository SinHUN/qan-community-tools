# QAN Community Tools

QAN Community Tools is an independent, MIT-licensed toolkit for investigating
public blockchain transactions. It helps blockchain researchers, security
analysts, financial investigators and institutional research teams trace
transactions, explore address relationships and prepare reproducible datasets.

Currently supports QAN TestNet through read-only public data access, with a
command-line interface and Python library. Not an official QANplatform SDK.

## Address investigation example

![Address Investigation Report overview for a QAN TestNet address](examples/images/address-investigation-overview.png)

Explore 27 observed transactions, including three zero-value self-transactions,
in QAN TestNet blocks 3072781–3072791. The report brings activity charts, repeated
amounts, counterparties and a two-hop graph into one place.

[Downloadable HTML report](examples/html/address-investigation.html) ·
[Structured JSON](examples/address-investigation.json) ·
[Coverage, screenshots and reproduction](examples/README.md#address-investigation-report)

## Application areas

The toolkit's capabilities can support the following research and review tasks:

| Area | Example applications |
| --- | --- |
| **Blockchain Forensics** | Trace chronological transaction paths and uncover relationships between addresses. |
| **Cybersecurity** | Examine transaction activity around an incident and investigate configurable transaction patterns. |
| **Financial Investigations** | Analyze distribution, consolidation and connections across multiple transfers. |
| **Compliance & Audit Support** | Prepare structured transaction records with full identifiers and documented data coverage for review. |
| **Institutional Research** | Independently analyze and visualize activity within defined blockchain datasets. |
| **Public Sector Research** | Collect public transaction data and examine transaction networks for analytical studies. |

## Features

### Address Investigation Report

Investigate a wallet or smart contract in one command. Generate an interactive
HTML report and structured JSON with activity, counterparties, patterns,
contract observations and a searchable transaction history. Replay recorded
data offline. [Investigation guide](docs/investigation.md)

### Transaction Exporter

Collect transactions by block range or the last N blocks, filter by address,
direction and status, and resume interrupted scans with a local cache.

*Prepare reusable CSV or JSON datasets with full hashes, exact native values,
timestamps, receipt-derived fees and coverage metadata.*

### Wallet Activity Analyzer

Summarize successful incoming/outgoing values, status counts, fees, direct
counterparties, daily activity and observed gaps for selected addresses.

*Review wallet activity within a defined collected range.*

### Fund Flow Tracker

Trace chronological transaction paths forward or backward from an address or
transaction, with configurable depth, filters and traversal limits.

*Investigate connections through successive transfers while preserving their order.*

### Address Relationship Analysis

Find directed and shortest paths, common counterparties, connected groups and
address centrality; aggregate transaction frequency and values.

*Understand the structure of the collected transaction network and locate
addresses that connect its different parts.*

### Dispersion and Consolidation

Detect one-to-many distribution, many-to-one consolidation, multilevel branches
and later convergence within configurable time windows.

*Examine how transaction flows split across addresses and come together again.*

### Reference Address Exposure Analysis

Explore direct and multihop relationships with analyst-supplied reference
addresses, including direction, depth and chronological paths.

*Investigate connections to a chosen address set using your own labels and categories.*

### Transaction Pattern Analysis

Find circular paths, repeated amounts, high-frequency activity, reactivation
after observed outgoing inactivity and changes in transaction activity.

*Identify events for closer inspection using explicit, configurable criteria.*

### Interactive Graphs and Graph Exports

Inspect individual or aggregated transactions in local HTML graphs with search,
selection and filters. Export JSON, CSV, GraphML, GEXF or DOT.

*Share self-contained visual investigations or continue analysis in tools such
as Gephi, yEd and NetworkX.*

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

## Quick start

### Investigate an address

```console
qan-tools investigate --address 0xdb9eb226f658f39a8a998e278f195ea5780fe228 --input examples/address-investigation-data.json --output report.html
```

Open the HTML file in a browser. Use `--last-blocks 1000` in place of
`--input` for a live scan, or choose `--format json` for structured output.

### Export transactions

Collect the last 100 blocks as JSON, then export the same pinned range as CSV:

```console
qan-tools export --last-blocks 100 --format json --output transactions.json
qan-tools export --resume --format csv --output transactions.csv
```

CSV creates `transactions.csv.metadata.json`. Repeat `--address` for multiple
addresses; use `--status success` or `--status failed` to filter receipt status.

### Summarize wallet activity

Analyze an address over the unfiltered range collected above:

```console
qan-tools wallet --resume --address 0x1a8dcfe5ddf282613d46eb5d790119cecd31d972 --output wallet.json
```

### Explore transaction relationships

Use the bundled TestNet example to create an interactive graph and trace its
outgoing paths. These commands work offline:

```console
qan-tools graph build --input examples/testnet-flow.json --labels examples/testnet-flow-labels.json --format html --output graph.html
qan-tools graph trace --input examples/testnet-flow.json --start-address 0xdb9eb226f658f39a8a998e278f195ea5780fe228 --direction outgoing --max-depth 2 --output trace.json
```

Open `graph.html` in a browser to select addresses and inspect transactions.
`python -m qan_tools` is equivalent to `qan-tools` for all commands.

Progress goes to stderr. JSON supports `--output -`; CSV stdout also requires
`--metadata-output PATH`. Existing output files are replaced.

## Supported network

| Network | Chain ID | Default RPC |
| --- | --- | --- |
| QAN TestNet | 1121 | `https://rpc-testnet.qanplatform.com` |

`--rpc-url` accepts a compatible TestNet endpoint; chain ID 1121 is required.

## Coverage and limits

- Scans cover at most 10,000 blocks per request and hold matching rows in memory.
- Only top-level native transaction activity is included: no token transfers,
  internal transfers or account balance reconciliation.
- `value_*` is the requested value, including for failed transactions.
- Missing blocks/receipts produce `complete: false` and a nonzero exit status.
- API availability and chain reorganizations can affect results; checks do not
  guarantee finality or an atomic snapshot.

## Documentation

| Guide | Contents |
| --- | --- |
| [Collection and recovery](docs/usage.md) | Block ranges, filters, cache, resume and Python usage |
| [Transaction export schema](docs/export-schema.md) | CSV/JSON fields, exact amounts and coverage metadata |
| [Wallet activity](docs/wallet.md) | Report fields and counting rules |
| [Address investigation](docs/investigation.md) | Live and offline reports, state, receipt logs and ABI decoding |
| [Address label registry](docs/registry.md) | Bundled TestNet labels, local overrides and source provenance |
| [Transaction graphs and analysis](docs/graph.md) | Tracing, relationships, dispersion, consolidation, exposure and graph formats |
| [Transaction patterns](docs/patterns.md) | Detection methods, parameters and coverage requirements |
| [Local HTML graphs](docs/html.md) | Viewer controls, selection and filtering |
| [Visual examples](examples/README.md) | Recorded TestNet investigations and reproducible commands |

## Development

See [Contributing](CONTRIBUTING.md), [Roadmap](ROADMAP.md) and
[Changelog](CHANGELOG.md).

## License

[MIT](LICENSE).
