# Roadmap

Potential extensions to QAN Community Tools beyond the initial TestNet development preview (`0.1.0.dev0`).

These are possible directions, with no committed scope or release schedule.
Feasibility depends on public data coverage, documented interfaces and
representative datasets.

The toolkit includes [address investigation reports with creator funding history](docs/investigation.md),
[multi-hop tracing and graph analysis](docs/graph.md), and
[outgoing-activity reactivation detection](docs/patterns.md). The
[address label registry](docs/registry.md) supports local annotations and
community entries backed by public sources.

## Extensions using existing TestNet APIs

These directions can build on the current block, receipt and per-address XLINK
interfaces without requiring a new endpoint. Historical coverage and data
validation remain prerequisites.

| Area | Potential capabilities | Required data and dependencies |
| --- | --- | --- |
| XLINK address analysis | Batch validity summaries, expiry distributions and comparisons of locally recorded observations for supplied addresses. | Existing `qan_xlinkValid` lookups; validated expiry and absent-value semantics, with observation time per address. |
| Network activity analysis | Block intervals, observed throughput, unique observed senders/recipients, transaction status and contract creation activity. | Complete bounded block/receipt coverage, defined UTC intervals and representative transaction types. Address counts describe observed addresses, not users. |
| Historical dormant address discovery | Extend existing reactivation detection to address discovery across longer collected histories. | Sufficient indexed outgoing-transaction history. Inactivity means the gap between observed outgoing transactions; incoming transfers do not reset it, and first observed activity is not a verified reactivation. |
| Advanced transaction graph analysis | Temporal graph comparisons, additional patterns and larger investigations building on existing multi-hop tracing. | Comparable transaction datasets, explicit comparison rules and complete coverage where conclusions depend on absence of activity. |
| Large-scale analysis | Extend the existing incremental cache and collection model to larger historical datasets and repeated analyses. | Representative historical data and performance/resource measurements within the public API's rate and availability limits. |

Locally recorded XLINK observations accumulate from collection time. They are
not retrospective API history, an atomic network snapshot or an exhaustive
registration/renewal history.

## Extensions requiring additional documentation, interfaces or MainNet access

Existing transaction data alone is insufficient for these capabilities.

| Area | Potential capabilities | Required data and external dependencies |
| --- | --- | --- |
| MainNet support | Transaction collection, wallet analysis and forensics on the production network. | MainNet availability/access, official RPC documentation, verified network configuration and production data semantics. TestNet assumptions cannot establish MainNet compatibility. |
| Network-wide XLINK analytics | Network-wide validity totals, registration/renewal trends and migration statistics where applicable. | Authoritative account enumeration, including accounts without ordinary transactions; historical event data for registration/renewal metrics; documented MainNet XLINK semantics for MainNet statistics. |
| Token transfer analysis | Token-specific transaction graphs, wallet activity and fund flows. | Existing `qan_getLogs` and receipts provide a starting point. Supported token standards, event/ABI definitions, metadata and representative logs are also required. |
| Internal transaction analysis | Contract-to-contract and contract-to-address value movements within transactions. | A supported execution-trace interface or another documented source of internal value movements; none is identified in the reviewed TestNet method catalog. |

Per-address XLINK lookups and addresses discovered through transactions do not
establish a network-wide account total.

## Data prerequisites

Broader validation requires diverse recorded flows, failed transactions and
contract creations. Historical absence-based analysis requires complete coverage
of its stated observation interval. MainNet conclusions require MainNet data and
documented production semantics.

## Technical references

- [QAN TestNet API methods](https://docs.qanplatform.com/testnet/qan-api-methods)
- [XLINK validity API](https://docs.qanplatform.com/testnet/qan-api-methods/qan_xlinkvalid)
- [XLINK desktop app and re-validation process](https://docs.qanplatform.com/testnet/setup/qan-xlink/desktop-app)
- [Transaction log API](https://docs.qanplatform.com/testnet/qan-api-methods/qan_getlogs)
