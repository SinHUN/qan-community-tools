# QAN Community Tools

Independent, read-only Python tools for collecting and exporting public QANplatform
blockchain data. This community project is **not an official QANplatform SDK** and
does not imply endorsement or affiliation.

The first implemented tool exports top-level transactions from a bounded QAN
TestNet block range, joins block timestamps and receipts, filters supplied addresses,
and produces CSV or JSON with explicit coverage metadata. There are no runtime
dependencies outside the Python standard library.

**Development preview (`0.1.0.dev0`), not a published release.** Real TestNet data
and offline recovery/error cases have been checked. Independent verification against
QANscan and its current export capabilities remains pending because explorer access
was blocked in the development environment. See [verification notes](docs/verification.md).

## Install from a checkout

Requires Python 3.11 or later. Intended for Windows, macOS and Linux; local
verification has been performed on Windows with Python 3.12. CI covers all three
operating systems, but a workflow definition alone does not establish passing runs.

```console
python -m venv .venv
```

Activate the virtual environment: `.venv\Scripts\Activate.ps1` in PowerShell or
`source .venv/bin/activate` on macOS/Linux. Then install:

```console
python -m pip install -e .
qan-tools --help
qan-tools export --help
```

Alternatively run the environment's Python executable directly. `python -m
qan_tools` is equivalent to `qan-tools`.

## Reproducible bounded export

Block 4262098 contained four top-level transactions when checked on 2026-12-05:

```console
qan-tools export --from-block 4262098 --to-block 4262098 --format json --output transactions.json
qan-tools export --from-block 4262098 --to-block 4262098 --output transactions.csv
```

The CSV command also writes `transactions.csv.metadata.json`. Historical TestNet
data may change or become unavailable; commands report current coverage rather than
guaranteeing that a particular historical result remains accessible forever.

```console
qan-tools export --last-blocks 20 --address 0x1a8dcfe5ddf282613d46eb5d790119cecd31d972 --direction outgoing --output transactions.csv
qan-tools export --resume --output transactions.csv
```

Both block endpoints are inclusive. `--last-blocks` pins a concrete end height and
hash at the beginning. Each invocation is limited to 10,000 blocks; start with
small ranges. Rows are accumulated in memory, so use smaller ranges for blocks
with many transactions. This is not a full-chain indexing command.

Repeat `--address` to select multiple addresses. Addresses are validated for length
and hex encoding, normalized to lowercase and deduplicated; mixed-case checksums
are not verified. Direction is relative to the selected set. A self-transfer matches
incoming and outgoing but appears only once in an export. `--status success` and
`--status failed` filter receipt status; unknown statuses are excluded by either
filter, and missing receipts still make the scan incomplete.

Progress and the result summary go to stderr. For JSON stdout use `--format json
--output -`. CSV stdout additionally requires `--metadata-output PATH`. Existing
output files are replaced after successful writing; ensure the paths identify
disposable exports. Output directories must already exist.

## Recovery and network behavior

The default `.qan-tools/cache.sqlite3` persists raw blocks, receipts and the most
recent pinned request. `--resume` restores that request's range and filters; omit
range/address/status flags. Specify the same `--cache` and `--rpc-url` if overridden.
A new scan in the same cache replaces the saved request while retaining reusable
block data. Keep separate cache files for separate active jobs. One writer per
cache file is supported.

Cached block hashes are revalidated against the API on every run. Matching blocks
reuse cached transactions and receipts. Changed hashes invalidate cached
descendants; a parent mismatch stops the scan with an incomplete result. A changed
pinned end hash prevents resuming that request; start a new explicit scan. The end
hash is checked again after collection. These checks detect observed changes;
they do not guarantee finality or make API responses an atomic chain snapshot.

Ctrl+C during block collection writes the available partial result, exits with 130,
and leaves committed checkpoints for resuming. Interruptions before collection or
during output may leave no new export. With CSV, the metadata is marked incomplete
while the output pair is being replaced; an interrupted write can leave
`output_write_pending: true`. Rerun/resume to finish writing the pair.

Requests are sequential, spaced by 0.2 seconds, with a 20-second timeout and up to
two retries for transient connection errors, HTTP 429 and selected 5xx responses.
Retry-After is respected; delays over 60 seconds abort instead of retrying early.
No practical service rate limit is claimed. `--rpc-url` explicitly selects another
compatible TestNet endpoint; chain ID 1121 is required and caches are bound to the
normalized RPC URL and chain ID. MainNet is not supported.

## Data and coverage

The [schema reference](docs/export-schema.md) defines each column and metadata key.
JSON includes `metadata` and `transactions`. CSV uses the same fixed row fields and
a JSON sidecar. Full hashes and original monetary precision are preserved. Atomic
amounts and native-unit amounts are strings in JSON; never parse them as floats.
Unavailable optional values remain JSON null or an empty CSV cell.

`complete` means the requested blocks and their transaction receipts were collected
and the continuity checks passed. It does not imply full wallet history, inclusion
of every kind of chain activity, or availability of every optional field. Metadata
lists the scanned blocks, missing blocks/receipt hashes, filters and errors even
when no rows match the filters.

Only top-level transactions are included. Token transfers, logs and internal
execution are outside this preview. `value_*` records the transaction's **requested
native value**, including for failed transactions; it is not proof of a successful
value transfer. `fee_*` is `GasUsed × EffectiveGasPrice` from the receipt, not a
complete balance reconciliation. Decimal display uses 18 native decimal places,
consistent with the documented wei denomination and EVM compatibility.

Exit statuses: `0` complete export; `1` configuration/connection/output error before
a usable export; `2` incomplete requested scan; `130` interrupted. Treat nonzero
status and incomplete metadata as failures in automation.

## Python library

```python
from qan_tools.core.cache import Cache
from qan_tools.core.client import Client
from qan_tools.transactions import collect, write_json

client = Client()
with Cache("transactions.sqlite3", {"rpc_url": client.base_url, "chain_id": 1121}) as cache:
    result = collect(client, cache, from_block=4262098, to_block=4262098)

with open("transactions.json", "w", encoding="utf-8") as output:
    write_json(result, output)
if not result.metadata["complete"]:
    raise RuntimeError("The requested scan is incomplete")
```

`collect` returns structured results; configuration and startup failures raise
`QanError`. Individual block/receipt failures become explicit partial-result
metadata. `core` is an internal supporting adapter; its API may change before a
stable release.

## Development and project status

```console
python -m unittest discover -v
```

Tests are offline by default. Sanitized, reduced public TestNet responses have
[provenance notes](tests/fixtures/README.md). For an explicit, bounded live check:

```console
python -m unittest tests.test_live -v
```

Set `QAN_TOOLS_LIVE=1` first to enable that opt-in test. It queries only block
4262098 and its receipts, plus chain identity and end-hash checks.

Wallet/network analysis, date and amount filters, contract classification, XLINK
analysis and MainNet are not implemented. Network-wide XLINK counts remain blocked
until a complete authoritative enumeration source is established.

Development is private-first. Public source, packages and releases require explicit
maintainer approval. License selection is pending; MIT is the proposed option and
must be confirmed before public distribution. No open-source license is granted
by this development preview yet.

See [contributing](CONTRIBUTING.md) and [the changelog](CHANGELOG.md).
