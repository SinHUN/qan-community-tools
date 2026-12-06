# Changelog

## Unreleased

- Add interactive HTML and JSON address investigation reports, with resumable
  collection, offline replay, relationship paths, contract evidence and optional
  decoding with a supplied ABI.
- Include observed contract creator activity and pre-deployment funding paths in
  address investigations.
- Add a chain-scoped address label registry with bundled TestNet entries, local
  overrides and source provenance in exports and reports.

- Add recorded TestNet flow, dispersion and consolidation examples with browser
  screenshots, local HTML artifacts and reproducible commands.

- Keep isolated addresses visible in mixed HTML graphs and show node-only results
  without an empty-transaction overlay.

- Preserve isolated graph nodes during unrestricted selection and zero-hop paths;
  evaluate repeated counterparty sets with independent nonoverlapping windows.

- Add deterministic GEXF and DOT graph exports, bounded larger-graph tests and
  stricter imported coverage, asset, annotation and isolated-node validation.
- Keep interrupted block output aligned with successfully scanned coverage.

- Add configurable circular, frequency, repeated-amount, reactivation and activity-
  change patterns, with coverage checks for absence-based analysis.

- Export self-contained interactive HTML graphs with exact amount/UTC filters,
  directed edges, search, labels, transaction details and offline operation.

- Add analyst-reference exposure reports with direct/multihop relationships,
  chronological direction, shared-transaction deduplication and global budgets.

- Detect configurable dispersion/consolidation windows, multilevel branches,
  subsequent convergence and repeated counterparty sets.

- Add directed/temporal paths, common counterparties, connected components,
  centrality metrics and exact relationship/time-bucket aggregates.

- Export individual/aggregated graphs as GraphML, JSON and CSV node/edge tables,
  preserving large amounts, null destinations and source coverage.

- Add bounded forward/backward chronological tracing from an address or transaction,
  with explicit resource limits, path states and coverage-aware CLI reports.

- Add a shared transaction graph model with NetworkX interoperability, exact
  aggregation, explicit coverage and analyst-defined labels/categories.

- Implemented bounded, inclusive QAN TestNet transaction collection and CSV/JSON
  export with exact monetary values, block timestamps and block-level receipts.
- Added address/direction/status filters, explicit coverage metadata, sequential
  retry-aware requests and persistent per-block recovery with chain-change checks.
- Added offline fixture/transport/CLI/recovery tests and an opt-in bounded live test.

- Licensed under MIT.
- Retry temporarily null block/receipt responses and stop collection when the API
  requires a longer wait. Preserve partial coverage for a later resume.
- Reuse continuous cached block ranges through parent-hash links to the live pinned
  end block, reducing requests for repeated scans.
- Add wallet activity JSON reports with per-address exact native values, status
  counts, sender fees, counterparties, daily activity and observed activity gaps.
