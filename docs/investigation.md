# Address Investigation Report

Investigate a wallet or smart contract on QAN TestNet. The report combines
activity, counterparties, chronological patterns, contract evidence and the
interactive relationship graph. HTML opens locally in a modern browser. JSON
preserves full identifiers, source coverage and exact monetary strings.

## Collect and report

```console
qan-tools investigate --address 0xdb9eb226f658f39a8a998e278f195ea5780fe228 --last-blocks 1000 --output report.html --record recorded.json
```

Use `--from-block` and `--to-block` for an inclusive range. Use `--resume` with
the same `--cache` and RPC URL to restore the most recent unfiltered scan when
its pinned block is unchanged. The collector supports up to 10,000 blocks per
run. `--no-state` skips balance, bytecode and XLINK lookups. A partial collection,
truncated input or input with omitted transaction rows still produces a report
and exits with status 2. Interruption exits with status 130. Optional state
errors appear in coverage.

```console
qan-tools investigate --address 0xdb9eb226f658f39a8a998e278f195ea5780fe228 --input recorded.json --format json --output report.json
```

`--input` accepts a transaction export, graph JSON or a dataset saved with
`--record`. The available rows define the analysis. Keep an unfiltered recording
to retain surrounding transactions for multiple hops. Use `--registry` for
chain-scoped labels or `--labels` for legacy analyst annotations. See the
[address label registry guide](registry.md).

Increase `--max-nodes`, `--max-edges`, `--max-paths` or `--max-states` to investigate more
relationships. Use `--max-depth` to set the number of hops.

## Read the report

- **Activity.** Received and sent totals count successful direct native value,
  excluding self-transactions. Fees paid count known execution fees for
  transactions the subject sent, including failed attempts and self-transactions.
  Zero and positive activity are grouped by requested value. Charts group
  observed transactions in UTC, and the interval table gives exact values.
- **Relationships.** Counts include attempts. Value and concentration use only
  successful native value between distinct addresses. Chronological paths show
  ordered transaction relationships. They cannot establish which account funds
  paid for a later transfer.
- **Patterns.** The report records the configured window and evidence for each
  match. Frequency uses five or more transactions in a window, repeated amounts
  use at least two by directed pair, and dispersion and consolidation use at
  least two counterparties. Reactivation and activity changes require complete
  outgoing coverage. See [pattern definitions](patterns.md).
- **Contracts.** A successful creation receipt or runtime bytecode can establish
  contract evidence. A calldata selector alone identifies an interaction with
  input. Receipt logs count events emitted by the subject in recorded
  transactions, including when a different address received the top-level
  transaction. Repeated call sequences use consecutive observed selectors per
  caller in chain order.
- **Creator and funding history.** A recorded successful top-level creation
  identifies the sender and creation transaction. The report shows observed
  creator activity, recurring direct counterparties, other contracts created by
  that sender and positive successful native transfers into the creator.
  Upstream paths follow transfers in chain order and end at the creator before
  deployment. Transactions with unknown within-block order cannot establish a
  pre-creation path. The graph includes this evidence within its node and
  transaction limits.
- **Coverage.** A complete block scan can still yield a selected transaction
  dataset. Targeted records and event discovery describe collected evidence
  within their bounds. A log search can only find emitting activity. Balance and
  code use the pinned height when available. XLINK is a separate current lookup
  timestamped at observation. The report covers top-level transaction value and
  available receipt logs. Creator history uses the same source coverage and
  reports traversal limits separately. Funding paths describe ordered transfers,
  with no attribution of particular funds to the creation.

Select an address or edge in the graph to view its transactions. Toggle
**Positive values only** to hide zero-value edges. Expand a transaction's
**Details** for full identifiers. Use your browser's print dialog to save a PDF
of the current view, with any sections you want included expanded first.

## Decode a supplied ABI

Install the optional decoding extra, then pass a Solidity JSON ABI array or an
artifact with an `abi` array.

```console
python -m pip install -e ".[abi]"
qan-tools investigate --address 0xdb9eb226f658f39a8a998e278f195ea5780fe228 --input recorded.json --abi contract-abi.json --output report.html
```

Selector and topic matches use the supplied ABI. Raw calldata, topics and event
data remain available. Indexed dynamic arguments retain their topic hashes.
Decoded arguments are recorded separately from native transaction values. Use an
ABI that corresponds to the address and block range being investigated.

## Python

```python
from pathlib import Path

from qan_tools import investigation

dataset = investigation.read_dataset("recorded.json")
report = investigation.investigate(
    dataset,
    "0xdb9eb226f658f39a8a998e278f195ea5780fe228",
    limits=investigation.Limits(max_depth=2),
)
with Path("report.html").open("w", encoding="utf-8") as stream:
    investigation.write_html(report, stream)
```

`investigate()` returns a JSON-serializable dictionary. Use `write_json()` for
the structured document. For programmatic collection, pass an existing
`Client` and `Cache` to `collect_dataset()`, then reuse the returned recording.
