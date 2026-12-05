# Transaction exporter feasibility and verification

## Scope and evidence, 2026-12-05

The implementation uses only the official public TestNet REST API. No credentials,
funds, signing or submission are involved. The following references were checked:

- [Official QAN API method catalog](https://docs.qanplatform.com/testnet/qan-api-methods).
- [Block receipt documentation](https://docs.qanplatform.com/testnet/qan-api-methods/qan_getblockreceipts):
  GET path, decimal success/failure status, gas used and effective price semantics.
- [Balance denomination documentation](https://docs.qanplatform.com/testnet/qan-api-methods/qan_getbalance):
  atomic units are wei. Native display uses 18 decimal places with the documented
  EVM compatibility. This does not establish a MainNet denomination.
- [Live OpenAPI](https://rpc-testnet.qanplatform.com/openapi.json): GET methods,
  path parameters, full-transaction flag, and response envelopes were inspected.

These live GET requests returned JSON without authentication:

| Request path | Observed result |
| --- | --- |
| `/chainId/` | `ChainId: "1121"` (JSON string) |
| `/blockNumber/` | `BlockNumber: "4262098"` at initial observation |
| `/getBlockByNumber/latest/true/` | Full block 4262098 with four transaction objects |
| `/getBlockByNumber/4262098/true/` | Same concrete block/hash, four transactions |
| `/getBlockReceipts/4262098/` | `TransactionReceipts` array with four matching receipts |
| `/getBlockByNumber/4261871/true/` | Empty `Transactions` array |

Block numbers, indices, values, timestamps and receipt gas/price/status fields were
decimal strings in these samples. Timestamp 1796473106 corresponds to
`2026-12-05T12:18:26Z`. The block hash is
`0xe37baaef127bbb094ddb3430b8500cc13b72a0e30e03803de3dd7e5dce11bf37`.
The first transaction hash is
`0x3cdbb5ee93da5a02179a64589b0cc667431426690580672baf3e6b1e04799450`.
Its receipt reports status 1, gas used 21000 and effective gas price 800000000,
so the exact calculated fee is 16800000000000 atomic units, or
`0.000016800000000000` native units. All four sampled transactions request value
zero and send to their own sender address. This is not a representative sample of
all transaction types or network activity.

Small public fixtures retain the consumed fields; see their
[provenance](../tests/fixtures/README.md). Synthetic edge cases are labeled in
tests rather than passed off as real failed/creation transactions.

## Explorer overlap and release gates

Direct access to [QANscan](https://testnet.qanscan.com/) returned HTTP 403 in the
development environment. The attempted browser fallback failed to initialize due
to a local sandbox/helper error. Consequently, its current export capabilities and
the representative transaction could not be independently compared in the UI.
No undocumented explorer API was guessed or used. The toolkit provisionally
focuses on multi-block receipt joins, repeatable filtering, persistent recovery and
machine-readable coverage rather than a single-transaction viewer. If QANscan
already provides the same workflow, narrow/reassess this capability before release.

Before a v0.1.0 release:

1. Compare representative exported rows with QANscan, including value, timestamp,
   status and fee. Verify the actual transaction URL route before adding links.
2. Check QANscan's current range/address export and receipt features for overlap.
3. Independently check a real failed transaction and contract creation when examples
   are available; current edge-case coverage is synthetic.
4. Observe CI on Windows/macOS/Linux; do not describe an unrun matrix as passed.
5. Confirm the proposed MIT license and attribution, review reachable history and
   repository settings, and obtain explicit public/release approval.

Date filters, native-value ranges, contract classification, later analyzers,
network-wide XLINK counts and MainNet remain outside this development increment.
No QANscan link or package/release publication is claimed.

## Local implementation checks

The opt-in live test successfully collected all four transactions from block
4262098 and checked the representative hash, status and exact calculated fee.
The installed CLI also produced a complete JSON export and resumed the same pinned
request into CSV with its JSON metadata sidecar. Both outputs contained four rows,
with no missing blocks or receipts. One earlier
CLI attempt reported the pinned block unavailable; subsequent direct requests and
the repeated CLI run succeeded. That transient failure was surfaced as a nonzero
exit, rather than replaced with fixture data or reported as a successful export.
Rate limits and endpoint reliability have not been characterized by these few
requests.

The documented `false` transaction-detail variant was separately checked. It
returned the same block identity but `Transactions: null`, rather than the hashes
described by OpenAPI. The exporter uses that variant only for Number/Hash/ParentHash
revalidation; it always obtains transactions from the `true` variant or a matching
cached full block. It never interprets null transactions as an empty block.

## Reproduce the raw checks in PowerShell

```powershell
$base = 'https://rpc-testnet.qanplatform.com'
Invoke-RestMethod "$base/chainId/" | ConvertTo-Json -Depth 20
Invoke-RestMethod "$base/getBlockByNumber/4262098/true/" | ConvertTo-Json -Depth 30
Invoke-RestMethod "$base/getBlockReceipts/4262098/" | ConvertTo-Json -Depth 30
```

For live exporter verification, enable only the bounded opt-in test:

```powershell
$env:QAN_TOOLS_LIVE = '1'
python -m unittest tests.test_live -v
Remove-Item Env:QAN_TOOLS_LIVE
```

On POSIX shells: `QAN_TOOLS_LIVE=1 python -m unittest tests.test_live -v`.
TestNet endpoints and historical data may change. The test deliberately fails if
the fixed recorded block no longer matches; investigate instead of changing
expected values to hide a reset or chain change.
