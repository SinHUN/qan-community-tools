# Transaction patterns

Methods return parameters, transaction references, exact-value statistics and the
original collection coverage.

| `graph patterns --kind` | Required parameters | Definition |
| --- | --- | --- |
| `circular` | Optional `--window-seconds`, traversal limits | Strictly chronological closed paths with at least two distinct addresses; rotations deduplicated |
| `high_frequency` | `--window-seconds`, `--min-transactions` | Sender transaction counts in observed-time half-open windows |
| `repeated_amount` | Window and count as above; optional `--group-by sender/pair/global` | Exact requested atomic-value repetitions |
| `reactivation` | `--inactive-seconds` | Gap between two consecutive observed outgoing transactions |
| `activity_change` | `--window-seconds`, `--baseline-windows`, `--change-factor`, `--min-transactions` | Increase/drop against preceding full UTC bins |
| `rapid_dispersion`, `rapid_consolidation` | `--window-seconds`, `--min-counterparties` | The existing positive successful-value distribution/consolidation method within the supplied interval |

```console
qan-tools graph patterns --input transactions.json --kind repeated_amount --window-seconds 3600 --min-transactions 5 --output repeated.json
qan-tools graph patterns --input transactions.json --kind activity_change --window-seconds 60 --baseline-windows 5 --change-factor 3 --min-transactions 10 --output changes.json
```

## Selection and limits

`--address` restricts sender patterns/cycle roots. Common graph status, value, date,
block and exclusion filters apply before analysis. Repeated/high-frequency windows
are anchored to distinct observed times; subset-only windows are omitted. Counts
can include failed attempts when status is `any`; successful-value sums cannot.

`--max-results`, `--max-windows`, `--max-window-transactions` and traversal limits
are computational boundaries. Truncation remains explicit. Circular detection
retains directional temporal paths and never reuses a transaction in one cycle.

## Absence-based methods

Reactivation and activity-change comparisons require complete, unfiltered outgoing
coverage. Status/value/exclusion-filtered or analytical subsets cannot establish
absence. Address-filtered sources qualify only their fully covered senders.

Reactivation uses outgoing attempts, including failed/self-transactions; incoming
dust does not reset that clock. First observed activity is never a reactivation.
Only the interval between the two recorded outgoing transactions is assessed.

Activity change compares a current UTC-aligned half-open window with the preceding
N full windows. Only bins between the first and last observed dataset timestamps
are eligible, avoiding partial boundary windows. The factor must exceed one;
`--change-direction` selects increase, decrease or both. Increase checks the current
minimum count; decrease checks the baseline mean. A zero baseline is reported as
`increase_from_zero` without an infinite ratio. Ratios use exact integer numerators
and denominators. Thresholds are analyst-supplied.

Python functions are in `qan_tools.patterns`; the methods share the graph,
chronological traversal and half-open window implementation.
