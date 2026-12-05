# Synthetic investigation

Run from the repository root after [installation](../README.md#install), using
an existing `exports` directory. For recorded blockchain activity, see the
[TestNet visual examples](README.md).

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

Open `exports/investigation.html` in a browser. Switch representation, select a
node or edge, and use the exact amount, UTC time and status filters.
See [analysis definitions](../docs/graph.md) and [pattern parameters](../docs/patterns.md).
