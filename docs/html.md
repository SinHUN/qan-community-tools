# Local interactive graph artifact

```console
qan-tools graph build --input transactions.json --format html --aggregate --output graph.html
```

Open the resulting file directly in a modern browser with BigInt support. The file
contains its data, SVG renderer, styles and scripts; no server or external assets
are needed. Explorer links navigate only when the analyst selects them.
Explicitly synthetic datasets display their origin and omit explorer links.
See the [recorded TestNet examples](../examples/README.md) for visual previews
and ready-to-open HTML graphs.

| Control | Behaviour |
| --- | --- |
| Background drag / mouse wheel | Pan / zoom; Fit graph resets the camera |
| Search | Match a full/partial address or label in the current view |
| Individual / aggregated | Switch between separate transaction edges and directed address-pair groups |
| Minimum requested value | Exact native-decimal filtering, including failed requested amounts |
| UTC bounds | Inclusive start and exclusive end, before aggregation |
| Status / category | Receipt status or a category's incident relationships |
| Node size | Uniform, distinct transaction count, or successful-value rank |
| Edge width | Uniform, transaction count, or successful-value rank |
| Selection | Full identifiers, exact values/fees, transaction references and QANscan links |
| Dataset JSON | Save the original embedded dataset, independently of display filters |

Labels and categories are plain text. Registry provenance appears in address
details. Contract squares are based on creation
receipt evidence; circles do not assert an externally owned account. Short graph
labels retain full addresses in search, tooltips, details and downloaded data.
Aggregated selection exposes individual transaction references. Failed values never
enter successful-value widths/sums. Visual ranks affect presentation only.

Isolated addresses in the embedded graph remain visible and searchable, including
zero-hop results. Transaction filters hide endpoints with no remaining transactions;
category filters also apply to isolated addresses.

Coverage and source-search truncation remain visible. Rendering filters operate on
the embedded dataset and make no new blockchain requests. HTML defaults to at most
2,000 nodes and 10,000 transactions; `--html-node-limit` and
`--html-transaction-limit` adjust those artifact-size limits. Larger datasets can
also use GraphML or a narrower selection.

## Address investigation reports

See the [Address Investigation Report guide](investigation.md) for the combined
HTML report, including charts, transaction history and the embedded graph.
