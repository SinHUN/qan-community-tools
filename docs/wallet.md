# Wallet activity

## Usage

```console
qan-tools wallet --from-block 4262000 --to-block 4262099 --address 0x1a8dcfe5ddf282613d46eb5d790119cecd31d972 --output wallet.json
qan-tools wallet --resume --include-transactions --output wallet.json
```

Repeat `--address` for multiple wallets. Output is JSON; `--output -` writes to
stdout. The command shares export's block ranges, cache, RPC override, timeout,
progress and exit statuses. `--include-transactions` adds matching source rows,
deduplicated across selected wallets.

`--resume` restores the saved scan's addresses. To analyze an unfiltered export's
saved range, provide `--resume --address ADDRESS`. A source narrowed to different
addresses or filtered by direction/status cannot support a full wallet summary.

## Counting rules

| Activity | Value totals | Counts | Sender fees |
| --- | --- | --- | --- |
| Successful incoming/outgoing | Included in the respective total | By direction and success | Included for sender |
| Failed or unknown status | Excluded | By direction and status | Included when known |
| Self-transfer | Excluded from incoming/outgoing totals | Separate `self` direction | Included |
| Contract creation (null recipient) | Successful value counts as outgoing | Outgoing | Included |

Directions are exclusive per wallet. A transfer between two selected wallets is
outgoing for one and incoming for the other; reports do not sum wallets into a
portfolio total. Addresses are normalized and deduplicated.

Counterparties are unique direct sender/recipient addresses across all statuses,
including failed attempts. Self and null recipients are excluded. A created
contract address is not treated as a direct recipient. Addresses are not people.

## JSON report

`metadata` contains report schema version 1, generation time, selected addresses,
unique matching `transaction_count`, `complete` and the original `source_scan`
coverage. `wallets` contains one entry per selected address, including empty ones.

| Wallet field | Meaning |
| --- | --- |
| `transaction_count` | Distinct observed top-level transactions |
| `counts` | `incoming`, `outgoing`, `self`, each with `success`, `failed`, `unknown` counts |
| `successful_incoming_value_*`, `successful_outgoing_value_*` | Exact native-value totals; `_atomic` and `_native` strings |
| `known_outgoing_fee_*` | Sum of available sender fees, including self-transfers and failed transactions |
| `unknown_outgoing_fee_count` | Sender transactions whose fee is unavailable |
| `counterparties`, `unique_counterparty_count` | Sorted direct addresses and their count |
| `first_activity_utc`, `last_activity_utc` | First/last observed transaction, or null |
| `daily_activity` | Same counts/value/fee fields grouped by UTC `date_utc`; observed days only |
| `observed_gaps` | Consecutive activity pairs with full hashes, UTC times and integer seconds |
| `max_observed_gap_seconds` | Largest observed gap, or null for fewer than two transactions |

Activity gaps include incoming, outgoing, self, failed and unknown-status
transactions; simultaneous transactions have a zero-second gap. They do not measure
inactivity before or after the covered range. Missing history can hide activity,
so incomplete reports cannot establish an inactivity period.

`complete` follows the source scan. Totals describe the observed top-level
transactions, not account balances or lifetime wallet history. Token transfers,
internal execution and protocol-level effects are excluded. Fee sums contain only
known fees; consult the unknown-fee count before treating them as totals.

## Python

```python
from qan_tools.wallet import analyze

# result is an ExportResult from collect(), without direction/status filters.
report = analyze(result, ["0x1a8dcfe5ddf282613d46eb5d790119cecd31d972"],
                 include_transactions=True)
```

Analysis makes no additional network requests. Inspect `report["metadata"]["complete"]`
and `source_scan` coverage before using the report as a complete range summary.
