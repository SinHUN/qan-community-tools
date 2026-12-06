# Visual investigations

Explore real QAN TestNet transaction relationships, from a five-address flow to
a broader two-hop trace across 16 addresses. No code or live connection is needed
to read the previews or open the bundled HTML graphs.

## Address Investigation Report

[HTML report](html/address-investigation.html) ·
[Structured JSON](address-investigation.json) ·
[Recorded input](address-investigation-data.json)

On GitHub, choose **Download raw** on the HTML file page, then open the file in
a modern browser. Start with **Activity** to see how transaction frequency and
native value change. Use **Patterns** to see the repeated 0.0005 QANX transfers,
then select a node in **Graph** to follow two-hop connections. The subject had
27 direct transactions, including three zero-value self-transactions, across 19
distinct direct counterparties.

![Report overview with observed activity and native values](images/address-investigation-overview.png)

![Transaction frequency, successful native values and activity breakdowns](images/address-investigation-charts.png)

![Embedded transaction graph with the investigated address selected](images/address-investigation-graph.png)

The original QAN TestNet recording was collected on 2026-12-05 from
`getBlockByNumber` and `getBlockReceipts`. This example uses blocks
**3072781–3072791 inclusive**, whose timestamps span **2026-09-05
11:44:38–11:45:38 UTC**. All 11 blocks and 240 receipts were collected. The
bundled input retains 47 transactions, including all 27 direct transactions for
the subject plus empty-calldata transactions between addresses from the
[multi-step example](#multi-step-transaction-investigation). The focused view
shows 42 transactions across 26 addresses. The bundled report leaves historical
state fields and receipt log data unavailable.

Reproduce both outputs offline from the repository root. Each command writes
its report and exits with status 2 because the recording retains 47 of the
240 collected transactions.

```console
qan-tools investigate --address 0xdb9eb226f658f39a8a998e278f195ea5780fe228 --input examples/address-investigation-data.json --labels examples/testnet-multistep-labels.json --window-seconds 30 --max-depth 2 --output report.html
qan-tools investigate --address 0xdb9eb226f658f39a8a998e278f195ea5780fe228 --input examples/address-investigation-data.json --labels examples/testnet-multistep-labels.json --window-seconds 30 --max-depth 2 --output report.json
```

## Open a graph

Download an HTML file from the table and open it in a modern browser. On GitHub,
use **Download raw** on the file page. Each file includes its data and viewer.

| View | Open locally | Addresses / transactions | Transaction blocks (inclusive) |
| --- | --- | --- | --- |
| Chronological fund flow | [testnet-flow.html](html/testnet-flow.html) | 5 / 6 | 3072788–3072791 |
| Multi-step investigation | [testnet-multistep.html](html/testnet-multistep.html) | 16 / 17 | 3072781–3072788 |
| Dispersion | [dispersion.html](html/dispersion.html) | 4 / 3 | 3072788 |
| Consolidation | [consolidation.html](html/consolidation.html) | 4 / 3 | 3072789–3072791 |

Circles are addresses; arrows follow transaction direction. Select an address
to see its full identifier and transaction references. Select an arrow to inspect
the exact value, UTC timestamp, receipt status and fee. Search accepts labels
such as **Branch A**. Scroll to zoom; **Fit graph** restores the overview.

## Chronological fund flow

![Five TestNet addresses connected by six successful transactions](images/testnet-flow.png)

At **11:45:20 UTC on 2026-09-05**, Source sent **0.0005 native units** to each
of Branches A, B and C. The branches subsequently sent the same amount to
Destination: A and B at **11:45:26**, C at **11:45:38**. These are three
chronological two-hop relationships, spanning 18 seconds.

The first-hop total is **0.0015 native units**, and the second-hop total is also
**0.0015**. Summing all six arrows gives **0.003**, which counts value at both
hops. The paths establish transaction order; they do not attribute particular
units of account funds to later transfers.

The labels describe roles in this selected graph. They are analyst annotations,
not identities or claims of common ownership. [Label-to-address mapping](testnet-flow-labels.json)
and [full transactions and paths](testnet-flow.json) retain complete identifiers.

## Multi-step transaction investigation

![Two-hop TestNet trace with 16 addresses, three relay branches, repeated transfers and a shared destination](images/testnet-multistep.png)

This broader trace contains **16 addresses and 17 successful transactions** in
blocks **3072781–3072788**, from **2026-09-05T11:44:38Z** to **11:45:20Z**.
Source sends nine transactions to eight distinct recipients. Relays A, B and C
extend the trace with eight further transactions to seven distinct recipients.

Relays A and B both reach **Shared**. The two edges from Source to **D3** are
separate transfers, retained individually. Every transaction requests **0.0005
native units**. The graph shows chronological relationships across two hops.

**D1–D5** receive directly from Source; **A1–A3**, **B1** and **C1–C2** are
other recipients of the corresponding relays. Labels describe roles in this
example, with the full [address mapping](testnet-multistep-labels.json) and
[transaction/path data](testnet-multistep.json) available separately. Node size
reflects transaction count in the selected graph.

## Dispersion: one source, three recipients

![TestNet dispersion graph with Source selected and three transaction references](images/dispersion.png)

The outgoing view isolates the three successful first-hop transfers in block
**3072788**, all timestamped **2026-09-05T11:45:20Z**. It shows **0.0015 native
units** distributed among three distinct recipients. Selecting Source lists all
three transaction references.

## Consolidation: three senders, one destination

![TestNet consolidation graph with Destination selected and three incoming transactions](images/consolidation.png)

The incoming view shows the three successful second-hop transfers in blocks
**3072789** and **3072791**, from **2026-09-05T11:45:26Z** through
**11:45:38Z**. Destination receives **0.0015 native units** from three distinct
senders. This view makes the shared recipient visible without the first-hop edges.

## Reproduce the views

After [installation](../README.md#install), run these commands from the repository
root. They use the bundled data and make no blockchain requests. Create an output
directory once:

```console
mkdir exports
```

**Full flow:**

```console
qan-tools graph build --input examples/testnet-flow.json --labels examples/testnet-flow-labels.json --format html --output exports/testnet-flow.html
```

**Dispersion and consolidation:** the 30-second window and minimum of three
counterparties select the patterns shown here.

```console
qan-tools graph dispersion --input examples/testnet-flow.json --window-seconds 30 --min-counterparties 3 --max-depth 1 --output exports/dispersion.json
qan-tools graph build --input exports/dispersion.json --labels examples/testnet-flow-labels.json --format html --output exports/dispersion.html
qan-tools graph consolidation --input examples/testnet-flow.json --window-seconds 30 --min-counterparties 3 --max-depth 1 --output exports/consolidation.json
qan-tools graph build --input exports/consolidation.json --labels examples/testnet-flow-labels.json --format html --output exports/consolidation.html
```

**Multi-step investigation:**

```console
qan-tools graph build --input examples/testnet-multistep.json --labels examples/testnet-multistep-labels.json --format html --output exports/testnet-multistep.html
```

**Follow the outgoing flow:** depth two includes the branches and their later
transfers. The dispersion report also identifies the subsequent consolidation.

```console
qan-tools graph trace --input examples/testnet-flow.json --start-address 0xdb9eb226f658f39a8a998e278f195ea5780fe228 --direction outgoing --max-depth 2 --output exports/trace.json
qan-tools graph dispersion --input examples/testnet-flow.json --window-seconds 30 --min-counterparties 3 --max-depth 2 --output exports/two-hop-dispersion.json
```

Open the generated HTML files. For the flow, dispersion and consolidation
previews, choose **Node size → Uniform**. The multi-step preview keeps
**Node size → Transaction count**. Keep **Individual transactions** and uniform
edge width, then choose **Fit graph**. Select Source in the dispersion view or
Destination in the consolidation view. PNGs are browser screenshots at twice
pixel density; the
full-flow and multi-step previews crop to the graph pane. Node positions use the
viewer's layout.

## Data source and selection

The data was collected on **2026-12-05** from the official public
`https://rpc-testnet.qanplatform.com` API, using `getBlockByNumber` and
`getBlockReceipts`. The original collection covers **3072768–3072809** inclusive:
42 blocks, 976 transactions, with no missing blocks or receipts.

The bundled [flow dataset](testnet-flow.json) contains only the six transactions
on chronological paths from Source to Destination, with a maximum depth of two,
within blocks **3072788–3072791**. Successful status and positive native value
were required. Original collection coverage and selection parameters are retained
in its metadata. The viewer's **Dataset coverage** panel describes that original
collection, rather than a full history for the selected addresses.

The [multi-step dataset](testnet-multistep.json) retains the successful,
positive-value transactions reached by a chronological outgoing trace from the
same Source, with a maximum depth of two, within blocks **3072781–3072788**.
Its 17 transactions also retain the original collection metadata and selection
parameters.

To reproduce either selection from an export of the original range:

```console
qan-tools graph paths --input transactions.json --from-block 3072788 --to-block 3072791 --status success --min-value-atomic 1 --source 0xdb9eb226f658f39a8a998e278f195ea5780fe228 --target 0x3f56f075484b2a85bc556b03120157d05d2ecb66 --chronological --max-depth 2 --output exports/selected-paths.json
qan-tools graph trace --input transactions.json --from-block 3072781 --to-block 3072788 --status success --min-value-atomic 1 --start-address 0xdb9eb226f658f39a8a998e278f195ea5780fe228 --direction outgoing --max-depth 2 --output exports/multistep-trace.json
```

These examples cover top-level native transactions. Fees are separate from
transferred values; token transfers and internal execution are outside this
dataset. Historical TestNet data can change after a network reset.
See [analysis definitions](../docs/graph.md) and [HTML controls](../docs/html.md).

## Other examples

| Dataset | Contents |
| --- | --- |
| [testnet-path.json](testnet-path.json) | Two chronological transactions from blocks 3072768 and 3072798, each requesting 0.0005 native units |
| [testnet-1352807.json](testnet-1352807.json) | Complete single-block export: one successful transaction requesting 1 native unit; fee `96532450337863575` atomic |
| [Synthetic investigation](synthetic.md) | Explicitly fictional cases including failure, creation and a circular path |

The single-block sample has a recorded
[QANscan transaction reference](https://testnet.qanscan.com/tx/0xcaf04582c097c57f425e923bca68bc91697144e34cb16b74d13a185e5000959a).
