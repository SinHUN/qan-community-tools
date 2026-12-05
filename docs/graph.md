# Transaction graphs

## Shared model

```python
from qan_tools.graph import build, select

# result is an ExportResult from the existing collect() function.
graph = build(result, labels={
    "0x1a8dcfe5ddf282613d46eb5d790119cecd31d972": {
        "label": "Research account", "category": "reference"
    }
})
network = graph.to_networkx()              # NetworkX MultiDiGraph
aggregated = graph.to_networkx(aggregated=True)
```

Each transaction retains its full hash, block identity, UTC time, index, addresses,
requested native value, receipt status and fee. Parallel transactions use their
hashes as separate edge keys. Exact monetary values are decimal strings; algorithms
sum integer atomic units. `native:1121` identifies this toolkit's TestNet native asset.

Only successful execution gives `successful_value_atomic` a value. Failed/unknown
attempts retain their requested value, but never contribute to successful totals.
Aggregates group source/target pairs and retain hashes, status counts, successful
requested values and known fees. These sums count transactions, including self
transactions; they are not net balance changes or attributed units of funds.

Successful creation receipts identify contract nodes and the creation edge's target.
An unresolved null recipient remains in `transactions` and is listed in
`unresolved_transaction_hashes`; it creates no artificial address node. Nonempty
input is recorded as `input_call`, without assuming the target's account type.
Analyst labels/categories are plain annotations with `label_source: analyst`.

## Coverage and selection

The original scan metadata, inclusive block range, scanned/missing blocks,
receipts and source filters remain under `metadata.dataset`. A complete scan of a
filtered address set is not a complete network graph. Token transfers and internal
movements are outside the collected data scope.

`select()` supports inclusive block limits, half-open zoned time intervals,
minimum atomic value, status and excluded addresses. Every selection is recorded
in metadata. Construction refuses conflicting hashes/positions, inconsistent
amounts/fees and exceeded size limits instead of silently truncating data.

Graph processing uses [NetworkX](https://networkx.org/) 3.6 without its optional
scientific dependencies. Export collection and wallet calculations still use the
standard library.
