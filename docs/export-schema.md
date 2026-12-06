# Export schema version 1

When exported addresses match the [address label registry](registry.md),
metadata includes an `address_labels` index keyed by full normalized address.
CSV keeps the same transaction columns and carries the index in its JSON sidecar.

JSON has two top-level keys, `metadata` and `transactions`. CSV has a header and
one row per matching top-level transaction. It uses UTF-8, comma delimiters and
standard CSV quoting. JSON nulls become empty CSV cells; an actual empty string
cannot be distinguished from null in CSV. Prefer JSON when that distinction matters.

| Field | JSON type | Meaning |
| --- | --- | --- |
| transaction_hash | string | Complete, lowercase 32-byte hash |
| block_number | integer | Inclusive mined block height |
| block_hash | string | Complete mined block hash |
| timestamp_utc | string | Block Unix-seconds timestamp converted to ISO 8601 UTC (`Z`) |
| transaction_index | integer or null | API-provided position; never inferred |
| sender | string | Lowercase 20-byte sender address |
| recipient | string or null | Top-level recipient; null for creation or unavailable |
| value_atomic | string | Requested native value as an unsigned decimal integer |
| value_native | string | Exact value with 18 fractional places |
| status | string or null | `success`, `failed`, or unavailable |
| gas_used | integer or null | Receipt gas consumed |
| effective_gas_price_atomic | string or null | Receipt effective price per gas, in atomic units |
| fee_atomic | string or null | Exact gas-used × effective-price product |
| fee_native | string or null | Exact product with 18 fractional places |
| input_data | string or null | Original transaction input hex data |
| contract_address | string or null | Created address if returned by receipt |

Hashes and addresses are normalized to lowercase without truncation. Monetary
strings avoid JavaScript's integer precision limit. Nonmonetary JSON integer
fields require an integer-preserving consumer if values exceed its numeric range.
Failed requested value is not a completed native transfer. A missing contract
address does not prove a transaction was not a contract creation.

The metadata records:

- `schema_version`, `tool_version`, `network`, verified `chain_id`, `rpc_url` and
  `native_decimals`.
- `started_at_utc` and `finished_at_utc` for collection, rather than a claimed
  instantaneous snapshot or output-write time.
- `requested_range` (`from_block`, `to_block`, `inclusive: true`) and
  `end_block_hash` pinned before collection.
- `scanned_blocks`: exact heights successfully parsed, including empty blocks.
- `missing_blocks`: requested heights not successfully parsed; receipt/data
  inconsistencies may make a block missing even when an HTTP response existed.
- `missing_receipts`: transaction hashes whose receipts were not returned.
- `result_count`, `complete`, `interrupted`, `chain_changed`, `rate_limited` and `errors` (objects
  with `block_number` and a concise `error`).
- `filters`: normalized/deduplicated `addresses`, `direction` and `status`.
- `scope`: explicit top-level-only coverage.

`complete: true` requires every block and receipt in the requested range and
successful continuity/end checks, independently of filters. Optional field nulls
remain possible. Malformed or mismatched receipts are rejected with an explicit
missing block rather than silently joined to the wrong transaction. Exact duplicate
transactions/receipts are deduplicated; conflicting duplicates are rejected.

During CSV output replacement only, an intermediate sidecar contains
`complete: false` and `output_write_pending: true`. It is replaced with final scan
metadata after the CSV is written. Do not consume the pair as complete while that
marker is present. Concurrent readers/writers of the same output paths are not
supported.
