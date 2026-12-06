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
Analyst labels and categories use `label_source: analyst`. Use `--registry` or
`registry=` for [chain-scoped labels with provenance](registry.md).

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

## Chronological tracing

```console
qan-tools graph trace --input transactions.json --start-address 0x1a8dcfe5ddf282613d46eb5d790119cecd31d972 --direction outgoing --max-depth 3 --min-value-atomic 1 --output trace.json
```

Use `--start-transaction HASH` instead of an address to include a specific seed
transaction. Incoming tracing walks backward; outgoing tracing walks forward.
`both` explores those directions independently, without changing direction inside
a path. Each returned path is in traversal order, including full transaction hashes.

Transactions must be strictly ordered by block/index, with nondecreasing UTC time.
Unknown indices do not establish order within one block. Addresses can recur in a
path; a transaction cannot be reused. Every path prefix is returned, preserving
distinct arrivals at the same address. Values are not allocated between account
inflows and outflows: reachability does not identify which incoming funds paid for
a later transaction.

The default follows successful transactions with at least one atomic unit.
`--status any --min-value-atomic 0` explores transaction relationships including
zero-value calls and failed attempts; only successful values enter aggregate sums.
Use `--from-block`, `--to-block`, `--from-time`, `--to-time` and repeated `--exclude`
to narrow the existing dataset, without expanding its collection coverage.

`--max-nodes`, `--max-edges`, `--max-paths` and `--max-states` bound exploration.
Resource limits set `truncated` and a nonzero exit status. `max_depth` defines the
query boundary, reported separately as `depth_limited`. Source completeness remains
under `metadata.dataset`; `search_complete` refers only to the bounded local search.
The same logic is available as `qan_tools.flow.trace(graph, ...)` in Python.

## Graph exports

```console
qan-tools graph build --input transactions.json --format graphml --output graph.graphml
qan-tools graph build --input transactions.json --format gexf --output graph.gexf
qan-tools graph build --input transactions.json --format dot --output graph.dot
qan-tools graph build --input transactions.json --format csv --output exports/graph
qan-tools graph build --input transactions.json --aggregate --output graph.json
```

Create the `exports` directory before writing into it. Individual JSON preserves
`metadata`, `nodes` and `transactions`; aggregated JSON also adds
`aggregated_edges`, retaining the original transactions. Trace JSON can be read
back as graph input, including its resource-limit provenance.

CSV writes `.nodes.csv`, `.edges.csv`, `.unresolved.csv` and `.metadata.json` for
the supplied prefix. Null destinations go into the unresolved table, rather than
becoming artificial nodes. A pending metadata marker protects interrupted output
replacement. Import identifiers and monetary columns as text.

GraphML is compatible with NetworkX, Gephi and yEd. Monetary attributes are strings
to avoid float/int64 coercion. Lists use JSON strings; `null_fields_json` preserves
null attribute names. Original coverage is in the graph's `metadata_json`, and
unresolved transactions in `unresolved_transactions_json`. No transaction is
silently lost when an XML graph cannot represent a missing destination.

GEXF supports Gephi and NetworkX, retaining full hashes as individual edge IDs.
Its standard `meta/description` field contains JSON with `metadata_json` and
`unresolved_transactions_json`. DOT supports Graphviz with separate parallel edges
and the same graph attributes as GraphML. Monetary fields remain strings in all
formats; counts and block/index fields use integers where supported.

For interactive, self-contained investigation artifacts, see [local HTML graphs](html.md).

## Address relationships

| CLI action / Python function | Definition |
| --- | --- |
| `graph paths` / `relationships.paths` | Directed simple paths; `--shortest` selects a hop-minimal path; `--chronological` also enforces transaction order |
| `graph common` / `common_counterparties` | Intersection of direct incoming/outgoing neighbour sets for repeated `--address` values |
| `graph components` / `components` | Weak or strong components (`--kind`), sorted deterministically |
| `graph centrality` / `centrality` | Degree, in/out-degree, incoming closeness or betweenness on binary directed adjacency without self-loops |
| `graph relationships` / `frequency` | Directed pair counts, exact value/fee aggregates, and optional UTC-aligned `--bucket-seconds` bins |

```console
qan-tools graph components --input transactions.json --kind strong --output components.json
qan-tools graph centrality --input transactions.json --metric betweenness --output centrality.json
```

Path enumeration uses bounded breadth-first states and returns distinct transaction
choices for parallel edges. Its path-prefix budget is `--max-paths`; incomplete
enumeration is reported explicitly. Static shortest paths use NetworkX and choose
the earliest stored transaction for each hop. Zero-hop self paths are permitted.
Sampled betweenness uses seed 0. Exact closeness/betweenness defaults to a 5,000-node
computational limit; the Python API can adjust it. Centrality values describe
graph topology, not ownership or risk. Pair statistics retain self-transactions;
centrality excludes them.

## Dispersion and consolidation

```console
qan-tools graph dispersion --input transactions.json --window-seconds 3600 --min-counterparties 3 --max-depth 2 --output dispersion.json
qan-tools graph consolidation --input transactions.json --window-seconds 3600 --min-counterparties 3 --max-depth 2 --output consolidation.json
```

`qan_tools.dispersion.analyze()` detects successful positive-value transactions
from one source to multiple recipients, or multiple sources to one destination.
Self-transactions and unresolved destinations are excluded. Window duration and
the required number of counterparties are explicit parameters, not risk thresholds.

Windows are half-open and anchored to distinct observed transaction times. At depth
one, windows that only remove transactions from the previous window are omitted. Each event
contains its addresses, hashes, direct-value statistics, time bounds and graph depth.
Depth above one adds chronological branches and distinct-transaction statistics;
outgoing events also identify subsequent convergence through multiple first-hop
addresses. Cross-hop sums describe transaction values, not newly created value or
the provenance of particular funds.

Repeated patterns require the same focal address and counterparty set in
nonoverlapping accepted windows (`--min-repeats`). Overlapping events can share
transactions; the report-wide statistics deduplicate hashes. Result/window and
traversal budgets explicitly mark truncated analysis.

## Analyst reference exposure

```console
qan-tools graph exposure --input transactions.json --reference 0xd305fdb393081714fe80bf2145949e7f2ec72248 --direction outgoing --max-depth 2 --labels labels.json --output exposure.json
```

Use repeated `--reference` and optional `--subject` values. Relationships include
direction, minimum hop depth, chronological paths, transaction references and exact
successful-value sums. `--static` selects topological reachability instead.
By default all transaction statuses and zero-value calls are relationships;
status/value filters can restrict the selection. Failed attempts never enter
successful-value sums.

References can use registry labels or analyst annotations. References without activity
in the selected dataset are listed separately. Shared transactions are counted once
in report-wide totals, and resource budgets apply across references. The Python API
is `qan_tools.exposure.analyze()`. No risk score or ownership classification is
generated.
