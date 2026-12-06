// All report input is inserted as text or as a validated TestNet identifier.
const $ = (id) => document.getElementById(id);
const report = JSON.parse($("investigation-data").textContent);
const { overview, activity, coverage, contract, metadata } = report;
const tones = {
  teal: "#167865", navy: "#265878", gold: "#9c6019", red: "#a1383e", gray: "#718691",
};
const labels = {
  success: "Success", failed: "Failed", unknown: "Unknown",
  incoming: "Incoming", outgoing: "Outgoing", self: "Self",
  contract: "Smart contract", no_runtime_code: "No runtime bytecode",
  active: "Active", expired: "Expired", no_validity_returned: "No validity returned",
  contiguous_range: "Contiguous block range", targeted_blocks: "Targeted blocks",
  event_discovery: "Event-based discovery", recorded_blocks: "Recorded blocks",
  top_level_transaction: "Empty calldata", contract_creation: "Contract creation",
  calldata_interaction: "Calldata interaction", contract_call: "Contract call",
  input_call: "Calldata interaction", creation_attempt: "Creation attempt", input_unavailable: "Input unavailable",
};
function element(tag, value = null, className = "") {
  const node = document.createElement(tag);
  if (value !== null) node.textContent = value;
  if (className) node.className = className;
  return node;
}
const text = (value) => document.createTextNode(value);
const count = (value) => Number(value).toLocaleString("en-GB");
const shown = (value) => value === null || value === undefined ? "Unavailable" : value;
const amount = (value) => value == null ? "Unavailable" : value.replace(/(\.\d*?[1-9])0+$|\.0+$/, "$1");
const at = (value) => value ? value.replace("T", " ").replace(/Z$/, " UTC") : "Unavailable";
const short = (value) => value.slice(0, 10) + "…" + value.slice(-6);
function reference(value, type, abbreviated = true) {
  if (!value) return text("—");
  const valid = type === "tx" ? /^0x[0-9a-f]{64}$/i : /^0x[0-9a-f]{40}$/i;
  const link = report.explorer_url && valid.test(value);
  const node = element(link ? "a" : "code", abbreviated ? short(value) : value, abbreviated ? "id-link" : "identifier");
  node.title = value;
  if (link) {
    node.href = report.explorer_url + "/" + type + "/" + value;
    node.target = "_blank";
    node.rel = "noopener noreferrer";
  }
  return node;
}
function references(values, type) {
  const list = element("div", null, "ref-list");
  for (const value of values) list.append(reference(value, type));
  return list;
}
function field(list, name, value) {
  const wrapper = element("div"), dd = element("dd");
  dd.append(value instanceof Node ? value : text(shown(value)));
  wrapper.append(element("dt", name), dd);
  list.append(wrapper);
}
function facts(entries) {
  const list = element("dl", null, "facts");
  for (const [label, value] of entries) field(list, label, value);
  return list;
}
function details(title, fill) {
  const panel = element("details"), body = element("div", null, "detail-content");
  panel.append(element("summary", title), body);
  panel.addEventListener("toggle", () => {
    if (panel.open && !body.childNodes.length) fill(body);
  });
  return panel;
}
function table(headers, rows, { sortable = null, selected = null, descending = false, detailsFor = null } = {}) {
  const wrapper = element("div", null, "table-wrap"), sheet = element("table");
  const head = element("thead"), headings = element("tr"), body = element("tbody");
  headers.forEach((value, i) => {
    const th = element("th");
    th.scope = "col";
    th.dataset.column = value;
    if (sortable && sortable[i] !== null) {
      const active = selected === sortable[i];
      th.setAttribute("aria-sort", active ? descending ? "descending" : "ascending" : "none");
      const button = element("button", value + (active ? descending ? " ↓" : " ↑" : ""));
      button.type = "button";
      button.onclick = () => sortHistory(sortable[i]);
      th.append(button);
    } else th.textContent = value;
    headings.append(th);
  });
  rows.forEach((values, i) => {
    const row = element("tr");
    values.forEach((value) => {
      const td = element("td");
      td.append(value instanceof Node ? value : text(shown(value)));
      row.append(td);
    });
    body.append(row);
    if (detailsFor) {
      const extra = element("tr", null, "tx-detail");
      extra.hidden = true;
      const toggle = row.lastElementChild.firstElementChild;
      toggle.onclick = () => {
        extra.hidden = !extra.hidden;
        toggle.setAttribute("aria-expanded", String(!extra.hidden));
        if (!extra.firstChild) {
          const td = element("td");
          td.colSpan = headers.length;
          td.append(detailsFor(i));
          extra.append(td);
        }
      };
      body.append(extra);
    }
  });
  head.append(headings);
  sheet.append(head, body);
  wrapper.append(sheet);
  return wrapper;
}
const empty = (message) => element("p", message, "empty");
const native = (value) => value == null ? "Unavailable" : amount(value) + " QANX";
const status = (value) => element("span", labels[value || "unknown"], "status-" + (value || "unknown"));
$("network").textContent = metadata.network + " · Chain " + metadata.chain_id;
$("subject").append(reference(overview.address, "address", false));
$("address-type").textContent = overview.address_type === "unknown" ? "Type unavailable" : labels[overview.address_type];
$("observed-period").textContent = overview.first_activity_utc
  ? "Observed " + at(overview.first_activity_utc) + " – " + at(overview.last_activity_utc)
  : "No activity observed";
const balance = overview.balance;
const created = overview.creation;
field($("overview-details"), balance ? "Balance · block " + count(balance.block_number) : "Native balance", native(balance?.value_native));
field($("overview-details"), "XLINK validity", overview.xlink
  ? labels[overview.xlink.status] + (overview.xlink.expiry_utc ? " · " + at(overview.xlink.expiry_utc) : "")
  : "Unavailable");
field($("overview-details"), "Creator", created ? reference(created.sender, "address") : "Unavailable");
field($("overview-details"), "Creation transaction", created ? reference(created.transaction_hash, "tx") : "Unavailable");
const states = ["success", "failed", "unknown"].map((key) =>
  Object.values(activity.counts).reduce((total, direction) => total + direction[key], 0));
const selfCount = Object.values(activity.counts.self).reduce((total, value) => total + value, 0);
const metrics = [
  ["Transactions", count(activity.transaction_count), count(selfCount) + " self-transactions"],
  ["Successful", count(states[0]), count(states[1]) + " failed · " + count(states[2]) + " unknown"],
  ["Native received", native(activity.successful_incoming_value_native), "Successful incoming transfers"],
  ["Native sent", native(activity.successful_outgoing_value_native), "Successful outgoing transfers"],
  ["Counterparties", count(activity.unique_counterparty_count), "Distinct direct addresses"],
  ["Known fees paid", activity.unknown_outgoing_fee_count && !activity.known_outgoing_fee_count
    ? "Unavailable" : native(activity.known_outgoing_fee_native),
    count(activity.unknown_outgoing_fee_count) + " unavailable"],
  ["Zero-value interactions", count(activity.zero_value_count), count(activity.positive_value_count) + " with positive requested value"],
  ["Contract calls", count(contract.calls.filter((row) => row.classification === "contract_call").length),
    count(contract.creations.length) + " observed creations"],
];
for (const [label, value, note] of metrics) {
  const box = element("div", null, "metric");
  box.append(element("div", label, "metric-label"), element("strong", value), element("small", note));
  $("metrics").append(box);
}

function swatch(color) {
  const node = element("i");
  node.style.setProperty("--bar", tones[color]);
  return node;
}
function legend(container, series) {
  const row = element("div", null, "legend");
  for (const [label, color] of series) {
    const slot = element("span");
    slot.append(swatch(color), text(label));
    row.append(slot);
  }
  container.append(row);
}
function ratio(n, d) {
  return d === 0n ? 0 : Number(n * 100000n / d) / 1000;
}
function timeline(id, keys, series, monetary = false) {
  const container = $(id), buckets = activity.activity_buckets;
  if (!buckets.length) {
    container.append(empty("No direct transactions in this dataset."));
    return;
  }
  const width = activity.bucket_seconds * 1000, dates = buckets.map((row) => Date.parse(row.from_utc));
  const span = dates.at(-1) - dates[0] + width;
  const peak = buckets.reduce((max, row) => keys.reduce((m, key) => {
    const value = BigInt(row[key]);
    return value > m ? value : m;
  }, max), 0n);
  const plot = element("div", null, "plot");
  plot.setAttribute("aria-hidden", "true");
  for (const [index, row] of buckets.entries()) {
    const group = element("div", null, "bar-group");
    group.style.left = (dates[index] - dates[0]) * 100 / span + "%";
    group.style.width = Math.min(42, width * 75 / span) + "%";
    group.title = at(row.from_utc) + " · " + series.map(([label], j) =>
      label + " " + (monetary ? native(row[keys[j].replace("_atomic", "_native")]) : count(row[keys[j]]))).join(" · ");
    for (const [j, key] of keys.entries()) {
      const bar = swatch(series[j][1]), value = BigInt(row[key]);
      bar.style.height = ratio(value, peak) + "%";
      if (value) bar.style.minHeight = "2px";
      group.append(bar);
    }
    plot.append(group);
  }
  let max = count(peak);
  if (monetary) {
    const digits = peak.toString().padStart(19, "0");
    max = native(digits.slice(0, -18) + "." + digits.slice(-18));
  }
  container.append(element("p", "Scale 0–" + max, "subtle"), plot);
  const axis = element("div", null, "axis");
  axis.append(element("span", at(buckets[0].from_utc)),
    element("span", at(new Date(dates.at(-1) + width).toISOString().replace(".000Z", "Z"))));
  container.append(axis);
  legend(container, series);
}
function segments(id, values) {
  const total = values.reduce((sum, [, , n]) => sum + n, 0), bar = element("div", null, "segment");
  bar.setAttribute("aria-hidden", "true");
  for (const [label, color, value] of values) {
    const part = swatch(color);
    part.style.width = (total ? value * 100 / total : 0) + "%";
    part.title = label + " · " + count(value);
    bar.append(part);
  }
  $(id).append(bar);
  legend($(id), values.map(([label, color, value]) => [label + " " + count(value), color]));
}
const bucketLabels = { 10: "10-second", 60: "1-minute", 3600: "Hourly", 86400: "Daily", 604800: "7-day" };
$("chart-period").textContent = bucketLabels[activity.bucket_seconds] + " UTC intervals · Observed transactions";
timeline("frequency", ["transaction_count"], [["Transactions", "navy"]]);
timeline("values", ["successful_incoming_value_atomic", "successful_outgoing_value_atomic"], [["Incoming", "teal"], ["Outgoing", "navy"]], true);
segments("statuses", [["Success", "teal", states[0]], ["Failed", "red", states[1]], ["Unknown", "gold", states[2]]]);
segments("value-split", [["Zero", "gray", activity.zero_value_count], ["Positive", "navy", activity.positive_value_count]]);
if (activity.activity_buckets.length) $("bucket-details").append(details("View exact activity by interval", (body) => {
  body.append(table(["UTC interval start", "Transactions", "Incoming QANX", "Outgoing QANX"],
    activity.activity_buckets.map((row) => [at(row.from_utc), count(row.transaction_count),
      amount(row.successful_incoming_value_native), amount(row.successful_outgoing_value_native)])));
}));

for (const key of ["incoming", "outgoing"]) {
  const host = $(key), result = report.relationships[key], pairs = result.counterparties;
  if (!pairs.length) {
    host.append(empty("No direct counterparties observed."));
    continue;
  }
  host.append(element("p", count(result.transaction_count) + " transactions · " +
    native(result.successful_value_native) + " successful · " + count(result.repeated_counterparty_count)
    + " repeated counterparties", "subtle"));
  const share = result.top_counterparty_value_share_bps;
  if (share != null)
    host.append(element("p", "Largest share of successful value " + (share / 100).toFixed(2) + "%", "subtle"));
  const ranks = element("ul", null, "rank-list");
  for (const pair of pairs.slice(0, 6)) {
    const item = element("li"), track = element("div", null, "track"), bar = element("i");
    bar.style.width = pair.transaction_count * 100 / pairs[0].transaction_count + "%";
    track.append(bar);
    item.append(reference(pair.address, "address"), track, text(count(pair.transaction_count) + " tx"));
    ranks.append(item);
  }
  host.append(ranks, details("Counterparties · " + count(pairs.length), (body) => {
    body.append(table(["Address", "Transactions", "Successful QANX", "Transaction references"], pairs.map((pair) =>
      [reference(pair.address, "address", false), count(pair.transaction_count),
        amount(pair.successful_value_native), references(pair.transaction_hashes, "tx")])));
  }));
  if (result.largest_transfers.length) host.append(details("Largest successful transfers", (body) => {
    body.append(table(["Transaction", "Counterparty", "UTC", "QANX"], result.largest_transfers.map((row) =>
      [reference(row.transaction_hash, "tx"), reference(key === "incoming" ? row.source : row.target, "address"),
        at(row.timestamp_utc), amount(row.value_native)])));
  }));
}

const patternLabels = {
  repeated_amount: "Repeated amounts", high_frequency: "High-frequency activity",
  circular: "Circular paths", reactivation: "Outgoing reactivation",
  activity_change: "Activity changes", dispersion: "Dispersion",
  consolidation: "Consolidation",
};
function patternDescription(event) {
  const out = [];
  if (event.repeated_value_native != null) out.push(native(event.repeated_value_native));
  if (event.transactions_per_window != null) out.push(count(event.transactions_per_window) + " transactions");
  if (event.inactivity_seconds != null) out.push(count(event.inactivity_seconds) + " seconds since last outgoing transaction");
  if (event.graph_depth != null) out.push(count(event.graph_depth) + " hops");
  if (event.subsequent_consolidations?.length) out.push(count(event.subsequent_consolidations.length) + " convergences");
  if (event.change) out.push(event.change + " to " + count(event.current_transaction_count) + " transactions");
  return out.join(" · ") || count(event.transaction_hashes.length) + " transactions";
}
for (const [key, name] of Object.entries(patternLabels)) {
  const result = report.patterns[key];
  const label = name + " · " + (result.unavailable ? "Unavailable" : count(result.events.length) + " observed");
  $("pattern-results").append(details(label, (body) => {
    if (result.unavailable || !result.events.length)
      body.append(empty(result.unavailable || "No matches in the available transactions."));
    if (result.truncation_reasons?.length)
      body.append(element("p", "Search limits reached · " + result.truncation_reasons.join(", ").replaceAll("_", " "), "subtle"));
    for (const event of result.events) {
      const start = event.window_start_utc || event.first_utc || event.previous_utc || event.from_utc || event.first_timestamp_utc;
      const end = event.window_end_utc || event.last_utc || event.current_utc || event.to_utc || event.last_timestamp_utc;
      const addresses = [...new Set([event.focal_address, event.address, ...(event.addresses || []),
        ...(event.counterparties || []), ...(event.group || []).filter((item) => /^0x[0-9a-f]{40}$/i.test(item))].filter(Boolean))];
      const hashes = event.transaction_hashes || [];
      body.append(details(patternDescription(event) + (start ? " · " + at(start) : ""), (item) => {
        if (start) item.append(element("p", at(start) + (end ? " – " + at(end) : "")));
        if (addresses.length) item.append(references(addresses, "address"));
        item.append(references(hashes, "tx"));
        for (const convergence of event.subsequent_consolidations || []) {
          const row = element("p", "Convergence at ");
          row.append(reference(convergence.destination, "address", false));
          item.append(row, references(convergence.transaction_hashes, "tx"));
        }
      }));
    }
  }));
}

const contractPanel = $("contract-details");
const runtime = overview.bytecode;
const receiptCoverage = contract.receipt_log_coverage;
contractPanel.append(facts([
  [runtime ? "Runtime · block " + count(runtime.block_number) : "Runtime bytecode",
    runtime ? count(runtime.size_bytes) + " bytes" : "Unavailable"],
  ["Observed callers", count(contract.unique_callers)],
  ["Observed calls and calldata interactions", count(contract.calls.length)],
  ["Recorded logs from address", receiptCoverage.transactions_with_logs_available
    ? count(contract.events.length) : "Unavailable"],
]));
if (contract.call_statistics.transaction_count) {
  const cs = contract.call_status_counts, total = contract.call_statistics;
  contractPanel.append(element("p", count(cs.success || 0) + " successful · " + count(cs.failed || 0)
    + " failed · " + count(cs.unknown || 0) + " unknown · " + native(total.successful_value_native)
    + " successful native value · " + (total.unknown_fee_count === total.transaction_count
      ? "fees unavailable" : native(total.known_fee_native) + " in known fees"), "subtle"));
}
if (contract.functions.length) contractPanel.append(details("Selectors · " + count(contract.functions.length), (body) => {
  body.append(table(["Selector", "Calls", "Callers", "First observed", "Last observed", "Successful QANX", "Known fees QANX"],
    contract.functions.map((row) => [row.selector || "No selector", count(row.transaction_count), count(row.unique_callers),
      at(row.first_utc), at(row.last_utc), amount(row.successful_value_native),
      row.unknown_fee_count === row.transaction_count ? "Unavailable" : amount(row.known_fee_native)])));
}));
function evidence(item) {
  const block = element("div");
  block.append(reference(item.transaction_hash, "tx", false));
  const line = element("p", at(item.timestamp_utc) + " · " + (item.selector || item.topics?.[0] || "No selector or topic"));
  block.append(line);
  if (item.input_data !== undefined)
    block.append(element("p", "Requested value " + native(item.value_native) + " · Fee " + native(item.fee_native)));
  block.append(element("pre", JSON.stringify(item.input_data !== undefined ?
    { calldata: item.input_data, decoded: item.decoded } :
    { topics: item.topics, data: item.data, decoded: item.decoded }, null, 2)));
  return block;
}
if (contract.calls.length) contractPanel.append(details("Call data and decoded arguments", (body) => {
  for (const call of contract.calls) body.append(details(
    (call.decoded?.signature || call.selector || "No selector") + " · " + at(call.timestamp_utc),
    (item) => item.append(evidence(call))));
}));
if (contract.repeated_call_sequences.length) contractPanel.append(details("Repeated call sequences", (body) => {
  for (const row of contract.repeated_call_sequences) body.append(details(
    row.selectors.join(" → ") + " · " + count(row.count) + " observations", (item) => {
      item.append(table(["Caller", "From UTC", "To UTC", "Transactions"], row.observations.map((observation) =>
        [reference(observation.caller, "address"), at(observation.from_utc), at(observation.to_utc),
          references(observation.transaction_hashes, "tx")])));
    }));
}));
if (contract.events.length) contractPanel.append(details("Event topics and raw logs", (body) => {
  body.append(table(["First topic", "Occurrences"], contract.topic_counts.map((row) => [
    element("code", row.topic || "No topic"), count(row.count)])));
  for (const item of contract.events) body.append(details(
    (item.decoded?.signature || (item.topics[0] ? short(item.topics[0]) : "No topic")) + " · " + at(item.timestamp_utc),
    (target) => target.append(evidence(item))));
}));
if (contract.abi_source) contractPanel.append(element("p", "Argument and event decoding uses the analyst-supplied ABI.", "subtle"));

const graph = report.graph_details;
$("graph-summary").textContent = count(graph.node_count) + " addresses · " +
  count(graph.transaction_count) + " transactions in view";
const multiHop = graph.paths.filter((path) => path.depth > 1);
if (multiHop.length) $("graph-paths").append(details("Chronological paths · " + count(multiHop.length), (body) => {
  for (const path of multiHop) body.append(details(
    labels[path.direction] + " · " + path.depth + " hops", (route) => {
      route.append(references(path.addresses, "address"), references(path.transaction_hashes, "tx"));
    }));
}));

let historyPage = 0, sortKey = "timestamp_utc", descending = true;
const pageSize = 25;
const historyOrder = new Map(report.transactions.map((row, index) => [row.transaction_hash, index]));
function sortHistory(key) {
  descending = sortKey === key ? !descending : false;
  sortKey = key;
  historyPage = 0;
  renderHistory();
}
function fullRow(row) {
  return facts([
    ["Transaction", reference(row.transaction_hash, "tx", false)],
    ["Sender", reference(row.sender, "address", false)],
    ["Recipient", reference(row.recipient, "address", false)],
    ["Created address", reference(row.contract_address, "address", false)],
    ["Block · index", count(row.block_number) + " · " + shown(row.transaction_index)],
    ["Interaction", labels[row.interaction] || row.interaction],
    ["Native value (atomic)", row.value_atomic], ["Fee (atomic)", row.fee_atomic],
  ]);
}
function renderHistory() {
  const query = $("tx-search").value.trim().toLowerCase(), direction = $("tx-direction").value.toLowerCase();
  const state = $("tx-status").value.toLowerCase(), filter = $("tx-value").value;
  const matching = report.transactions.filter((row) =>
    (!query || [row.transaction_hash, row.sender, row.recipient, row.contract_address, row.selector].some((value) => value?.includes(query))) &&
    (!direction || row.direction === direction) && (!state || (row.status || "unknown") === state) &&
    (!filter || (row.value_atomic === "0") === (filter === "zero")));
  const numeric = new Set(["value_atomic", "fee_atomic"]);
  matching.sort((a, b) => {
    if (sortKey === "timestamp_utc") {
      const order = historyOrder.get(a.transaction_hash) - historyOrder.get(b.transaction_hash);
      return descending ? -order : order;
    }
    let left = a[sortKey], right = b[sortKey];
    if (left == null || right == null) return left == null && right == null ? 0 : left == null ? 1 : -1;
    if (numeric.has(sortKey)) [left, right] = [BigInt(left), BigInt(right)];
    const comparison = left > right ? 1 : left < right ? -1 : 0;
    return descending ? -comparison : comparison;
  });
  const start = historyPage * pageSize, visible = matching.slice(start, start + pageSize);
  $("history-count").textContent = visible.length ? count(start + 1) + "–" +
    count(start + visible.length) + " of " + count(matching.length) : "0 transactions";
  $("tx-previous").disabled = historyPage === 0;
  $("tx-next").disabled = start + pageSize >= matching.length;
  $("transactions").replaceChildren(visible.length ? table(
    ["UTC", "Transaction", "Sender", "Recipient", "Direction", "Requested QANX", "Status", "Fee QANX", "Selector", "Details"],
    visible.map((row) => {
      const button = element("button", "Details", "screen-only");
      button.type = "button";
      button.setAttribute("aria-expanded", "false");
      button.setAttribute("aria-label", "Details for " + row.transaction_hash);
      return [at(row.timestamp_utc).replace(" UTC", ""), reference(row.transaction_hash, "tx"),
        reference(row.sender, "address"), reference(row.recipient || row.contract_address, "address"),
        labels[row.direction], amount(row.value_native), status(row.status),
        amount(row.fee_native), row.selector || "—", button];
    }),
    {
      sortable: ["timestamp_utc", "transaction_hash", "sender", "recipient", "direction", "value_atomic", "status", "fee_atomic", "selector", null],
      selected: sortKey, descending, detailsFor: (i) => fullRow(visible[i]),
    },
  ) : empty("No transactions match the current filters."));
}
for (const id of ["tx-search", "tx-direction", "tx-status", "tx-value"]) {
  $(id).addEventListener(id === "tx-search" ? "input" : "change", () => {
    historyPage = 0;
    renderHistory();
  });
}
$("tx-previous").onclick = () => { historyPage -= 1; renderHistory(); };
$("tx-next").onclick = () => { historyPage += 1; renderHistory(); };
renderHistory();

const printMedia = window.matchMedia("print");
function syncPrint(active) {
  document.querySelector("iframe").contentWindow?.postMessage({
    type: "qan-investigation-print", active,
  }, "*");
}
printMedia.addEventListener("change", (event) => syncPrint(event.matches));
window.addEventListener("beforeprint", () => syncPrint(true));
window.addEventListener("afterprint", () => syncPrint(false));

function ranges(list) {
  return list.map(([first, last]) => first === last ? count(first) : count(first) + "–" + count(last)).join(", ");
}
$("coverage-status").textContent = coverage.complete_collection ? "Complete source block scan" : "Partial block coverage";
const range = coverage.requested_range;
const logs = contract.receipt_log_coverage;
[
  ["Collection method", labels[coverage.collection_method]],
  ["Requested blocks (inclusive)", ranges([[range.from_block, range.to_block]])],
  ["Scanned blocks", count(coverage.scanned_block_count)],
  ["Source transactions", count(coverage.source_transaction_count) + (coverage.selected_transactions ? " · selected subset" : "")],
  ["Missing receipts", count(coverage.missing_receipts.length)],
  ["Receipt logs available", count(logs.transactions_with_logs_available) + " of " + count(coverage.source_transaction_count) + " source transactions"],
  ["Collection completed UTC", at(coverage.collection_finished_at_utc)],
  ["Toolkit version", metadata.tool_version],
].forEach(([name, value]) => field($("coverage-details"), name, value));
$("coverage-more").append(details("Collected ranges, state queries and analysis settings", (body) => {
  const entries = [
    ["Scanned ranges", ranges(coverage.scanned_ranges) || "None"],
    ["Uncovered ranges", ranges(coverage.uncovered_ranges) || "None"],
    ["Failed or missing ranges", ranges(coverage.missing_ranges) || "None recorded"],
    ["Intentionally unscanned", ranges(coverage.intentionally_unscanned_ranges) || "None recorded"],
    ["Balance query height", balance ? count(balance.block_number) : "Unavailable"],
    ["Bytecode query height", runtime ? count(runtime.block_number) : "Unavailable"],
    ["XLINK queried at (current state)", at(overview.xlink?.observed_at_utc)],
    ["Collection started UTC", at(coverage.collection_started_at_utc)],
    ["Graph limits", "Depth " + metadata.parameters.max_depth + " · " + count(metadata.parameters.max_nodes) +
      " addresses · " + count(metadata.parameters.max_edges) + " edges · " +
      count(metadata.parameters.max_paths) + " paths · " + count(metadata.parameters.max_states) + " states"],
    ["Pattern settings", "Window " + count(metadata.parameters.window_seconds) + " s · Inactivity " +
      count(metadata.parameters.inactive_seconds) + " s · " + count(metadata.parameters.max_results) + " matches per pattern"],
  ];
  if (coverage.scanned_time_bounds.first_block_utc)
    entries.push(["Scanned block times (UTC)", at(coverage.scanned_time_bounds.first_block_utc) +
      " – " + at(coverage.scanned_time_bounds.last_block_utc)]);
  if (coverage.collection_note) entries.push(["Source collection note", coverage.collection_note]);
  if (coverage.row_selection) entries.push(["Recorded row selection", coverage.row_selection]);
  if (coverage.event_discovery) entries.push(["Event discovery", element("pre", JSON.stringify(coverage.event_discovery, null, 2))]);
  if (coverage.source_analysis) entries.push(["Source analysis", coverage.source_analysis]);
  if (coverage.source_selections.length) entries.push(["Source selection", element("pre", JSON.stringify(coverage.source_selections, null, 2))]);
  if (graph.truncation_reasons.length)
    entries.push(["Graph limits reached", graph.truncation_reasons.join(", ").replaceAll("_", " ")]);
  if (Object.keys(overview.state_query_errors).length)
    entries.push(["Unavailable state queries", Object.keys(overview.state_query_errors).join(", ")]);
  body.append(facts(entries));
  body.append(element("p", "Scope includes observed top-level native transactions and available logs emitted by the selected address.", "subtle"));
}));
