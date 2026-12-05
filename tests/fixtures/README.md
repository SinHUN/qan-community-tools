# Public TestNet fixtures

Collected on 2026-12-05 via HTTPS GET from the official public endpoint:

- `block_4262098.json`: `/getBlockByNumber/4262098/true/`, four transactions.
- `receipts_4262098.json`: `/getBlockReceipts/4262098/`, four matching receipts.
- `block_4261871.json`: `/getBlockByNumber/4261871/true/`, an empty block.

These are reduced public chain responses, not fabricated successful API samples.
Only fields consumed by the exporter are retained. The transport `$schema`,
signature components, blooms, roots, nonces and other unused fields are omitted.
Retained values, including full public hashes/addresses, have not been changed.
No private keys, credentials, personal labels or local paths are included.

Failed transactions, contract creation, missing/null optional fields, large values,
inconsistencies and interruptions are explicitly synthetic variations constructed
inside tests. They are not represented as live TestNet observations. No real
failed or creation transaction has yet been independently verified in this project.
