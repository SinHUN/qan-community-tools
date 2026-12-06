# Address label registry

The bundled community registry is version-controlled in
[`src/qan_tools/address_registry.json`](../src/qan_tools/address_registry.json).
It starts empty. Add community entries only when a reliable public source
explicitly identifies the full address on the specified chain. Categories are
open text and can describe documented faucets, project addresses, exchanges,
bridges or validators. Funding relationships alone establish no identity or
ownership.

## Import and export

Pass `--registry PATH` to `export`, `wallet`, `investigate` or any `graph`
subcommand to import a local UTF-8 JSON registry. The root object has
`schema_version` set to `1` and an `entries` array.

| Entry field | Meaning |
| --- | --- |
| `chain_id` | Positive integer chain ID. QAN TestNet uses `1121`. |
| `address` | Full 20-byte hexadecimal address with a `0x` prefix. |
| `label`, `category` | Nonempty plain text for display and filtering. |
| `source` | Nonempty citation identifying the evidence for the label. |
| `added_date`, `last_reviewed_date` | Calendar dates in `YYYY-MM-DD` format, in that order. |
| `notes` | Optional plain text for context. |

Use the `registry export` subcommand with `--output PATH` or `--output -` to
write the bundled registry. Add `--registry PATH` to validate and export a
local registry. Export sorts entries by chain ID and normalized address.
Identical entries for the same key collapse. Conflicting entries within one
registry are rejected. The same address can have different entries on different
chains.

Resolution applies the bundled registry, recorded annotations, the supplied
local registry, then legacy analyst annotations from `--labels`. The last
matching source takes precedence. An explicit legacy annotation can also retain
fields from a previously recorded analyst annotation. Registry provenance stays
with its matching label.

## Reports and Python

Transaction export metadata includes matching `address_labels` in JSON or the
CSV metadata sidecar. Wallet reports include the index in metadata, and
investigation JSON includes it at the report root. Graph formats carry labels
on nodes. A graph or report exposes the complete address and `label_provenance`
for a registry annotation. In interactive views, search by address or label and
inspect an address for its source and review details.

Use `registry.load_registry(path)` to load a local file in Python,
`AddressRegistry.lookup(chain_id, address)` to inspect an entry, and
`AddressRegistry.write_json(stream)` to export it. Pass the object as
`registry=` to `transactions.collect`, `wallet.analyze`, `graph.build`,
`graph_io.read_graph`, `graph_io.load_graph`, `exposure.analyze` or
`investigation.investigate`. Resolution runs locally.
