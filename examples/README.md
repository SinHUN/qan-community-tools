# Reproducible investigations

Run from the repository root after installing the package. Create an output
directory first:

```console
mkdir exports
```

## Synthetic transaction graph

`synthetic-transactions.json` is an explicitly fictional six-block dataset:
eight transactions, six addresses, two branches, consolidation, a return path,
one failed attempt and a successful contract creation. `synthetic-labels.json`
contains example analyst annotations. These addresses and hashes are not evidence
of TestNet activity; the HTML artifact omits explorer links for this dataset.

```console
qan-tools graph build --input examples/synthetic-transactions.json --labels examples/synthetic-labels.json --format html --output exports/investigation.html
qan-tools graph build --input examples/synthetic-transactions.json --format graphml --output exports/investigation.graphml
qan-tools graph trace --input examples/synthetic-transactions.json --start-address 0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa --max-depth 2 --output exports/trace.json
qan-tools graph dispersion --input examples/synthetic-transactions.json --window-seconds 180 --min-counterparties 2 --max-depth 2 --output exports/dispersion.json
qan-tools graph consolidation --input examples/synthetic-transactions.json --window-seconds 180 --min-counterparties 2 --max-depth 1 --output exports/consolidation.json
qan-tools graph exposure --input examples/synthetic-transactions.json --reference 0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa --direction outgoing --max-depth 2 --labels examples/synthetic-labels.json --output exports/exposure.json
qan-tools graph patterns --input examples/synthetic-transactions.json --kind circular --max-depth 3 --output exports/circular.json
```

Open `exports/investigation.html` directly in a browser. Switch representation,
select a node or edge, and use the exact amount, UTC time and status filters.
See [analysis definitions](../docs/graph.md) and [pattern parameters](../docs/patterns.md).

## Recorded TestNet data

| File | Scope | Values |
| --- | --- | --- |
| `testnet-1352807.json` | Complete single-block transaction export | One successful requested value of 1 QANX; receipt fee `96532450337863575` atomic |
| `testnet-path.json` | Two-hop chronological path extracted from blocks 3072768–3072809 | Two successful transactions, each requesting `500000000000000` atomic |

The recorded data was collected on 2026-12-05 from the official public
`https://rpc-testnet.qanplatform.com` API, using `getBlockByNumber` and
`getBlockReceipts`. The path retains its original 42-block source metadata and
analysis parameters; it contains the selected path, not every transaction in that
source range. Its summed cross-hop value is not a net transfer or fund attribution.

The single-block transaction is also available on
[QANscan](https://testnet.qanscan.com/tx/0xcaf04582c097c57f425e923bca68bc91697144e34cb16b74d13a185e5000959a).
Full identifiers, receipt fees and UTC timestamps remain in both files.
Historical TestNet data may change after a network reset.

```console
qan-tools graph build --input examples/testnet-path.json --format gexf --output exports/testnet-path.gexf
qan-tools graph build --input examples/testnet-path.json --format html --output exports/testnet-path.html
qan-tools export --from-block 1352807 --to-block 1352807 --format json --output exports/current-block.json
```

## Python

```python
from qan_tools.flow import trace
from qan_tools.graph_io import read_graph, read_json

graph = read_graph(
    "examples/synthetic-transactions.json",
    labels=read_json("examples/synthetic-labels.json"),
)
report = trace(
    graph,
    start_address="0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    max_depth=2,
)
print(report["statistics"])
```
