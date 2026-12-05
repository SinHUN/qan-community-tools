# Collection and recovery

## Block ranges and filters

Both block endpoints are inclusive. `--last-blocks N` pins an end height and hash
at scan start. Start with small ranges; each request allows up to 10,000 blocks.

Addresses are validated as 20-byte hex, normalized to lowercase and deduplicated.
Mixed-case checksums are not validated. Direction is relative to the selected
addresses. A self-transfer matches incoming and outgoing, but appears once.
Status filters exclude unknown statuses; missing receipts still affect completeness.

## Cache and resume

The default `.qan-tools/cache.sqlite3` stores blocks, receipts and the latest
pinned request. `--resume` restores its original range and filters. Omit new range
or filter flags, and reuse the same `--cache` and `--rpc-url` overrides.

A new scan replaces the saved request while retaining reusable block data. Use
separate cache files for simultaneous jobs; one writer per cache is supported.

Each run anchors cached blocks to the live pinned end block through uninterrupted
parent-hash links. Other cached blocks are revalidated individually. Matching
blocks reuse transactions and receipts; changed hashes invalidate descendants.
Parent mismatches stop collection. A changed pinned end hash requires a new scan.
The end hash is checked again after collection. A fully cached continuous range
needs only chain identity and two end-block requests, plus any missing receipts.

Ctrl+C during collection writes available partial results and exits with 130.
Checkpoints remain available for resuming. An interruption before collection or
during output can leave no new export. CSV metadata is marked incomplete while
the output pair is written; `output_write_pending: true` requires rerunning output.

## Requests and output

Requests are sequential with 0.2-second spacing, a 20-second timeout and up to two
retries for connection errors, temporarily null blocks/receipts, HTTP 429 and
selected 5xx responses. An exhausted rate-limit retry budget or Retry-After delay
over 60 seconds stops collection; retry the saved scan later. Set `--timeout` to
change the request timeout.

Output directories must exist. Files are replaced only after their contents are
written. Concurrent writes to the same output paths are unsupported. JSON amounts
are strings; import CSV hash/address/amount columns as text to preserve precision
in spreadsheets. See the [schema](export-schema.md).

| Exit status | Meaning |
| --- | --- |
| 0 | Complete export |
| 1 | Configuration, startup or output failure |
| 2 | Incomplete requested scan |
| 130 | Interrupted |

## Python usage

```python
from qan_tools.core.cache import Cache
from qan_tools.core.client import Client
from qan_tools.transactions import collect, write_json

client = Client()
with Cache("transactions.sqlite3", {"rpc_url": client.base_url, "chain_id": 1121}) as cache:
    result = collect(client, cache, from_block=4262000, to_block=4262099)

with open("transactions.json", "w", encoding="utf-8") as output:
    write_json(result, output)
```

Check `result.metadata["complete"]` before using results as a complete range.
Configuration/startup errors raise `QanError`; block/receipt errors appear in partial
result metadata. The internal `core` adapter may change between development versions.
