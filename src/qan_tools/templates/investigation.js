// All report input is inserted as text or as a validated TestNet identifier.
const $ = (id) => document.getElementById(id);
const report = JSON.parse($("investigation-data").textContent);
const { overview, activity, coverage, contract, metadata } = report;
const addressLabels = report.address_labels || {};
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
const numberFormat = new Intl.NumberFormat("en-GB");
const dayFormat = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const tickDayFormat = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
const count = (value) => numberFormat.format(value);
const quantity = (value, unit, plural = unit + "s") => count(value) + " " + (value === 1 ? unit : plural);
const shown = (value) => value === null || value === undefined ? "Unavailable" : value;
function amount(value) {
  if (value == null) return "Unavailable";
  const [whole, fraction = ""] = String(value).split(".");
  const places = fraction.replace(/0+$/, "");
  const integer = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return places ? integer + "." + places : integer;
}
function decimalAtomic(value, decimals) {
  if (!decimals) return count(value);
  const digits = value.toString().padStart(decimals + 1, "0");
  return amount(digits.slice(0, -decimals) + "." + digits.slice(-decimals));
}
const clock = (value, withSeconds = true) => value.slice(11, withSeconds ? 19 : 16);
const at = (value, withSeconds = true) => value
  ? dayFormat.format(new Date(value)) + ", " + clock(value, withSeconds) + " UTC"
  : "Unavailable";
function period(start, end) {
  if (!end || start === end) return at(start);
  if (start.slice(0, 10) !== end.slice(0, 10)) return at(start) + " – " + at(end);
  return dayFormat.format(new Date(start)) + ", " + clock(start) + "–" + clock(end) + " UTC";
}
function duration(total) {
  const parts = [];
  for (const [seconds, unit, plural] of [[86400, "day"], [3600, "hour"], [60, "min", "min"], [1, "sec", "sec"]]) {
    const units = Math.floor(total / seconds);
    if (units) parts.push(quantity(units, unit, plural));
    total %= seconds;
  }
  return parts.join(" ") || "0 sec";
}
const short = (value) => value.slice(0, 10) + "…" + value.slice(-6);
function reference(value, type, abbreviated = true) {
  if (!value) return text("—");
  const valid = type === "tx" ? /^0x[0-9a-f]{64}$/i : /^0x[0-9a-f]{40}$/i;
  const link = report.explorer_url && valid.test(value);
  const annotation = type === "address" ? addressLabels[value] : null;
  const provenance = annotation?.label_provenance;
  const display = abbreviated ? annotation?.label || short(value) : value;
  const node = element(link ? "a" : "code", display, abbreviated ? "id-link" : "identifier");
  node.title = [value, annotation?.label, annotation?.category, provenance?.source,
    provenance && "Added " + provenance.added_date + " · Reviewed " + provenance.last_reviewed_date,
    provenance?.notes].filter(Boolean).join("\n");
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
  const summary = element("summary");
  summary.append(title);
  panel.append(summary, body);
  panel.addEventListener("toggle", () => {
    if (panel.open && !body.childNodes.length) fill(body);
  });
  return panel;
}
function fundingPaths(paths, title) {
  return details(title + " · " + count(paths.length), (body) => {
    for (const path of paths) body.append(details(
      quantity(path.depth, "hop") + " · " + period(path.first_timestamp_utc, path.last_timestamp_utc),
      (route) => route.append(references(path.addresses, "address"), references(path.transaction_hashes, "tx"))));
  });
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
function toggleSection(id, visible) {
  $(id).hidden = !visible;
  document.querySelector('nav a[href="#' + id + '"]').hidden = !visible;
}
const status = (value) => element("span", labels[value || "unknown"], "status-" + (value || "unknown"));
$("network").textContent = metadata.network + " · Chain " + metadata.chain_id;
$("subject").append(reference(overview.address, "address", false));
$("address-type").hidden = overview.address_type === "unknown";
$("address-type").textContent = labels[overview.address_type];
$("observed-period").textContent = overview.first_activity_utc
  ? "Observed " + period(overview.first_activity_utc, overview.last_activity_utc)
  : "No activity observed";
const balance = overview.balance;
const created = overview.creation;
const contractRelevant = overview.address_type === "contract" || contract.calls.length || contract.events.length || created;
const unavailableState = [];
function optionalField(list, name, value) {
  if (value != null) {
    field(list, name, value);
    list.hidden = false;
  } else unavailableState.push([name, "Unavailable"]);
}
optionalField($("overview-details"), balance ? "Balance at block " + count(balance.block_number) : "Native balance",
  balance ? native(balance.value_native) : null);
optionalField($("overview-details"), "XLINK validity", overview.xlink
  ? labels[overview.xlink.status] + (overview.xlink.expiry_utc ? " · " + at(overview.xlink.expiry_utc) : "")
  : null);
const subjectLabel = addressLabels[overview.address];
if (subjectLabel) {
  const provenance = subjectLabel.label_provenance;
  const fields = [["Label", subjectLabel.label], ["Category", subjectLabel.category],
    ["Label source", provenance?.source || subjectLabel.label_source],
    ["Added", provenance?.added_date], ["Last reviewed", provenance?.last_reviewed_date], ["Notes", provenance?.notes]];
  $("overview-more").append(details("Address label", (body) =>
    body.append(facts(fields.filter(([, value]) => value)))));
}
if (created) {
  field($("overview-details"), "Creator", reference(created.sender, "address"));
  field($("overview-details"), "Creation transaction", reference(created.transaction_hash, "tx"));
  $("overview-details").hidden = false;
} else if (overview.address_type === "contract") {
  unavailableState.push(["Contract creation", "Unavailable in this dataset"]);
}
if (overview.address_type === "unknown") unavailableState.push(["Address type", "Unavailable"]);
if (unavailableState.length)
  $("overview-more").append(details("Unavailable address details", (body) => body.append(facts(unavailableState))));
const states = ["success", "failed", "unknown"].map((key) =>
  Object.values(activity.counts).reduce((total, direction) => total + direction[key], 0));
const selfCount = Object.values(activity.counts.self).reduce((total, value) => total + value, 0);
const paidFees = activity.unknown_outgoing_fee_count && !activity.known_outgoing_fee_count
  ? null : activity.known_outgoing_fee_native;
const metrics = [
  ["Transactions", count(activity.transaction_count), selfCount ? quantity(selfCount, "self-transfer") : ""],
  ["Received", amount(activity.successful_incoming_value_native), "Successful native value", true],
  ["Sent", amount(activity.successful_outgoing_value_native), "Successful native value", true],
  ["Counterparties", count(activity.unique_counterparty_count), ""],
  ["Known fees paid", amount(paidFees), activity.unknown_outgoing_fee_count
    ? quantity(activity.unknown_outgoing_fee_count, "fee") + " unavailable" : "", paidFees != null],
];
if (contractRelevant) {
  metrics.push(["Observed calls", count(contract.calls.length),
    created ? quantity(contract.creations.length, "creation") : ""]);
}
for (const [label, value, note, monetary] of metrics) {
  const box = element("div", null, "metric");
  const total = element("strong", value, value.length > 12 ? "long-number" : "");
  if (monetary) total.append(element("span", " QANX", "metric-unit"));
  box.append(element("div", label, "metric-label"), total);
  if (note) box.append(element("small", note));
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
function chartScale(peak, monetary) {
  const rough = (peak + 3n) / 4n || 1n;
  const magnitude = 10n ** BigInt(rough.toString().length - 1);
  const step = [1n, 2n, 5n, 10n].map((n) => n * magnitude).find((n) => n >= rough);
  const intervals = Number((peak + step - 1n) / step);
  const top = step * BigInt(intervals || 1);
  const ticks = Array.from({ length: intervals + 1 }, (_, index) => BigInt(index) * step);
  if (!monetary) return { ticks, top, unit: "Transactions", format: count };
  if (!peak) return { ticks, top, unit: "QANX", format: count };
  if (step < 1000000000n) return { ticks, top, unit: "Atomic units", format: count };
  if (step < 1000000000000n)
    return { ticks, top, unit: "nQANX", format: (value) => decimalAtomic(value, 9) };
  const exponent = Math.max(0, Math.floor((top.toString().length - 19) / 3) * 3);
  const unit = exponent >= 6 ? "QANX × 10^" + exponent : "QANX";
  return { ticks, top, unit, format: (value) => decimalAtomic(value, exponent >= 6 ? 18 + exponent : 18) };
}
function timeAxis(start, end, size) {
  const labels = element("div", null, "time-ticks");
  const first = new Date(start).toISOString(), last = new Date(end).toISOString();
  const sameDay = first.slice(0, 10) === last.slice(0, 10);
  const sameYear = first.slice(0, 4) === last.slice(0, 4);
  const slots = (end - start) / size, divisions = Math.min(4, slots);
  for (let index = 0; index <= divisions; index++) {
    const position = Math.round(index * slots / divisions);
    const tick = new Date(start + position * size), iso = tick.toISOString();
    const day = sameYear ? tickDayFormat.format(tick) : dayFormat.format(tick);
    const mark = element("span", null, "time-tick");
    if (divisions === 4 && index % 2) mark.classList.add("secondary-tick");
    mark.style.left = position * 100 / slots + "%";
    if (!sameDay) mark.append(element("span", day));
    if (size < 86400000) mark.append(element("span", clock(iso, size < 60000)));
    labels.append(mark);
  }
  const axis = element("div", null, "time-axis");
  axis.append(labels, element("div", sameDay ? dayFormat.format(new Date(start)) + " · UTC" : "UTC", "axis-caption"));
  return axis;
}
function timeline(id, keys, series, monetary = false) {
  const container = $(id), buckets = activity.activity_buckets;
  if (!buckets.length) {
    container.append(empty("No direct transactions in this dataset."));
    return;
  }
  const width = activity.bucket_seconds * 1000, dates = buckets.map((row) => Date.parse(row.from_utc));
  const end = dates.at(-1) + width, span = end - dates[0];
  const peak = buckets.reduce((max, row) => keys.reduce((m, key) => {
    const value = BigInt(row[key]);
    return value > m ? value : m;
  }, max), 0n);
  const scale = chartScale(peak, monetary);
  const chart = element("div", null, "timeline"), marks = element("div", null, "value-axis");
  const plot = element("div", null, "plot"), tooltip = element("div", null, "chart-tooltip");
  tooltip.hidden = true;
  tooltip.id = id + "-tooltip";
  tooltip.setAttribute("role", "tooltip");
  for (const tick of scale.ticks) {
    const bottom = ratio(tick, scale.top) + "%";
    const label = element("span", scale.format(tick), "value-tick");
    const line = element("i", null, "gridline");
    label.style.bottom = bottom;
    line.style.bottom = bottom;
    marks.append(label);
    plot.append(line);
  }
  marks.style.minWidth = Math.max(...scale.ticks.map((tick) => scale.format(tick).length)) + "ch";
  for (const [index, row] of buckets.entries()) {
    const group = element("button", null, "bar-group");
    const readings = series.map(([label], j) => label + " " + (
      monetary ? native(row[keys[j].replace("_atomic", "_native")]) : count(row[keys[j]])
    ));
    const interval = period(row.from_utc, new Date(dates[index] + width).toISOString());
    group.type = "button";
    group.style.left = (dates[index] - dates[0]) * 100 / span + "%";
    group.style.width = width * 100 / span + "%";
    group.setAttribute("aria-label", [interval, ...readings].join(" · "));
    const show = () => {
      tooltip.style.setProperty("--anchor", (dates[index] - dates[0] + width / 2) * 100 / span + "%");
      tooltip.replaceChildren(element("strong", interval), ...readings.map((value) => element("span", value)));
      tooltip.hidden = false;
    };
    const hide = () => {
      if (!group.matches(":hover, :focus")) tooltip.hidden = true;
    };
    group.addEventListener("pointerenter", show);
    group.addEventListener("pointerleave", hide);
    group.addEventListener("click", show);
    group.addEventListener("focus", show);
    group.addEventListener("blur", hide);
    group.addEventListener("keydown", (event) => {
      if (event.key === "Escape") tooltip.hidden = true;
    });
    for (const [j, key] of keys.entries()) {
      const bar = swatch(series[j][1]), value = BigInt(row[key]);
      bar.style.height = ratio(value, scale.top) + "%";
      if (value) bar.classList.add("positive-bar");
      group.append(bar);
    }
    plot.append(group);
  }
  plot.append(tooltip);
  chart.append(element("div", scale.unit, "axis-caption value-unit"), marks, plot, timeAxis(dates[0], end, width));
  container.append(chart);
  if (series.length > 1) legend(container, series);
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
$("chart-period").textContent = bucketLabels[activity.bucket_seconds] + " intervals";
toggleSection("activity", activity.activity_buckets.length > 0);
timeline("frequency", ["transaction_count"], [["Transactions", "navy"]]);
timeline("values", ["successful_incoming_value_atomic", "successful_outgoing_value_atomic"], [["Incoming", "teal"], ["Outgoing", "navy"]], true);
segments("statuses", [["Success", "teal", states[0]], ["Failed", "red", states[1]], ["Unknown", "gold", states[2]]]);
segments("value-split", [["Zero", "gray", activity.zero_value_count], ["Positive", "navy", activity.positive_value_count]]);
if (activity.activity_buckets.length) $("bucket-details").append(details("View exact activity by interval", (body) => {
  body.append(table(["UTC interval start", "Transactions", "Incoming QANX", "Outgoing QANX"],
    activity.activity_buckets.map((row) => [at(row.from_utc), count(row.transaction_count),
      amount(row.successful_incoming_value_native), amount(row.successful_outgoing_value_native)])));
}));

toggleSection("relationships", Object.values(report.relationships).some((side) => side.counterparties.length));
for (const key of ["incoming", "outgoing"]) {
  const host = $(key), result = report.relationships[key], pairs = result.counterparties;
  if (!pairs.length) {
    host.append(empty("No direct counterparties observed."));
    continue;
  }
  const total = quantity(result.transaction_count, "transaction") + " · " +
    native(result.successful_value_native) + " successful";
  const repeats = result.repeated_counterparty_count
    ? " · " + quantity(result.repeated_counterparty_count, "repeat counterparty", "repeat counterparties") : "";
  host.append(element("p", total + repeats, "subtle"));
  const share = result.top_counterparty_value_share_bps;
  if (share != null) {
    const largestShare = Number(share / 100).toLocaleString("en-GB", { maximumFractionDigits: 2 });
    host.append(element("p", "Largest counterparty share " + (share ? largestShare + "%" : "<0.01%"), "subtle"));
  }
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
  if (event.transactions_per_window != null) out.push(quantity(event.transactions_per_window, "transaction"));
  if (event.inactivity_seconds != null) out.push(duration(event.inactivity_seconds) + " since last outgoing transaction");
  if (event.counterparties?.length)
    out.push(quantity(event.counterparties.length, "counterparty", "counterparties"));
  if (event.graph_depth != null) out.push(quantity(event.graph_depth, "hop"));
  if (event.subsequent_consolidations?.length) out.push(quantity(event.subsequent_consolidations.length, "convergence"));
  if (event.change) out.push(event.change + " to " + quantity(event.current_transaction_count, "transaction"));
  return out.join(" · ") || quantity(event.transaction_hashes.length, "transaction");
}
const patternStart = (event) => event.window_start_utc || event.first_utc || event.previous_utc || event.from_utc || event.first_timestamp_utc;
const patternEnd = (event) => event.window_end_utc || event.last_utc || event.current_utc || event.to_utc || event.last_timestamp_utc;
const otherPatterns = [];
toggleSection("patterns", activity.transaction_count > 0);
for (const [key, name] of Object.entries(patternLabels)) {
  const result = report.patterns[key];
  if (!result.events.length && !result.truncation_reasons?.length) {
    otherPatterns.push([name, result.unavailable || "No matches"]);
    continue;
  }
  const score = (event) => event.counterparties?.length ?? event.transactions_per_window ?? event.transaction_count;
  const example = result.events.reduce((best, event) => best == null || score(event) > score(best) ? event : best, null);
  const preview = element("span", null, "pattern-preview");
  preview.append(element("strong", name), element("span", quantity(result.events.length, "match", "matches"), "pattern-count"));
  if (example)
    preview.append(element("span", patternDescription(example), "pattern-evidence"));
  if (result.truncation_reasons?.length)
    preview.append(element("span", "Search limit reached", "pattern-limit"));
  const disclosure = details(preview, (body) => {
    if (result.truncation_reasons?.length)
      body.append(element("p", "Search limits reached · " + result.truncation_reasons.join(", ").replaceAll("_", " "), "subtle"));
    for (const event of result.events) {
      const start = patternStart(event), end = patternEnd(event);
      const addresses = [...new Set([event.focal_address, event.address, ...(event.addresses || []),
        ...(event.counterparties || []), ...(event.group || []).filter((item) => /^0x[0-9a-f]{40}$/i.test(item))].filter(Boolean))];
      const hashes = event.transaction_hashes || [];
      body.append(details(patternDescription(event) + (start ? " · " + at(start) : ""), (item) => {
        if (start) item.append(element("p", (event.window_start_utc ? "Window " : "") + period(start, end)));
        if (addresses.length) item.append(references(addresses, "address"));
        item.append(references(hashes, "tx"));
        for (const convergence of event.subsequent_consolidations || []) {
          const row = element("p", "Convergence at ");
          row.append(reference(convergence.destination, "address", false));
          item.append(row, references(convergence.transaction_hashes, "tx"));
        }
      }));
    }
  });
  disclosure.classList.add("pattern-result");
  $("pattern-results").append(disclosure);
}
const detectedPatterns = $("pattern-results").children.length;
$("pattern-results").style.setProperty("--pattern-columns", Math.min(3, Math.max(1, detectedPatterns)));
if (otherPatterns.length) {
  if (!$("pattern-results").children.length)
    $("pattern-results").append(empty("No transaction patterns matched the available data."));
  $("pattern-results").append(details("Other pattern checks", (body) => body.append(facts(otherPatterns))));
}

const contractPanel = $("contract-details");
const runtime = overview.bytecode;
const receiptCoverage = contract.receipt_log_coverage;
toggleSection("contract", Boolean(contractRelevant));
if (contractRelevant) {
  const contractFacts = [], unavailable = [];
  if (runtime) contractFacts.push(["Runtime at block " + count(runtime.block_number), quantity(runtime.size_bytes, "byte")]);
  else unavailable.push(["Runtime bytecode", "Unavailable"]);
  if (contract.calls.length) contractFacts.push(["Observed callers", count(contract.unique_callers)]);
  if (receiptCoverage.transactions_with_logs_available)
    contractFacts.push(["Recorded logs from address", count(contract.events.length)]);
  else unavailable.push(["Receipt logs", "Unavailable"]);
  if (contractFacts.length) contractPanel.append(facts(contractFacts));
  if (unavailable.length)
    contractPanel.append(details("Unavailable contract details", (body) => body.append(facts(unavailable))));
}
const creator = report.creator_history;
if (creator) contractPanel.append(details("Creator and funding history", (body) => {
  const funding = creator.incoming_funding;
  const upstream = creator.upstream_funding;
  const summary = creator.activity;
  body.append(element("p", "Observed in the report’s source dataset. Upstream paths include only transfers ordered before creation.", "subtle"));
  body.append(facts([
    ["Creator", reference(creator.address, "address", false)],
    ["Creation transaction", reference(creator.creation.transaction_hash, "tx", false)],
    ["Created at", at(creator.creation.timestamp_utc)],
    ["Observed activity", period(summary.first_activity_utc, summary.last_activity_utc)],
    ["Creator transactions", count(summary.transaction_count)],
    ["Successful incoming value", native(summary.successful_incoming_value_native)],
    ["Successful outgoing value", native(summary.successful_outgoing_value_native)],
    ["Known outgoing fees", summary.unknown_outgoing_fee_count ===
      Object.values(summary.counts.outgoing).concat(Object.values(summary.counts.self)).reduce((a, b) => a + b, 0)
      ? "Unavailable" : native(summary.known_outgoing_fee_native)],
  ]));
  if (funding.relationships.length) body.append(details("Incoming funding · " + count(funding.relationships.length), (panel) => {
    panel.append(table(["Sender", "Transfers", "QANX", "First observed", "Last observed"], funding.relationships.map((row) =>
      [reference(row.source, "address"), count(row.transaction_count), amount(row.successful_value_native),
        at(row.first_timestamp_utc), at(row.last_timestamp_utc)])));
    panel.append(references(funding.transactions.map((row) => row.transaction_hash), "tx"));
  }));
  else body.append(empty("No incoming funding observed."));
  if (upstream.paths.length) body.append(fundingPaths(upstream.paths, "Upstream funding paths"));
  else body.append(empty("No pre-creation funding paths observed."));
  if (upstream.depth_limited || !upstream.search_complete)
    body.append(element("p", "Upstream search bounded by " +
      [...(upstream.depth_limited ? ["max_depth"] : []), ...upstream.truncation_reasons].join(", "), "subtle"));
  if (creator.other_creations.length) body.append(details("Other observed creations · " + count(creator.other_creations.length), (panel) => {
    panel.append(table(["Contract", "Created at", "Transaction"], creator.other_creations.map((row) =>
      [reference(row.contract_address, "address"), at(row.timestamp_utc), reference(row.transaction_hash, "tx")])));
  }));
  if (creator.recurring_counterparties.length) body.append(details("Recurring counterparties · " + count(creator.recurring_counterparties.length), (panel) => {
    panel.append(table(["Address", "Transactions"], creator.recurring_counterparties.map((row) =>
      [reference(row.address, "address"), count(row.transaction_count)])));
  }));
}));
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
const multiHop = graph.paths.filter((path) => path.depth > 1);
if (multiHop.length) $("graph-paths").append(details("Chronological paths · " + count(multiHop.length), (body) => {
  for (const path of multiHop) body.append(details(
    labels[path.direction] + " · " + path.depth + " hops", (route) => {
      route.append(references(path.addresses, "address"), references(path.transaction_hashes, "tx"));
    }));
}));
if (graph.creator_funding_paths?.length) $("graph-paths").append(
  fundingPaths(graph.creator_funding_paths, "Creator funding paths in the graph"));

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
  const entries = [
    ["Transaction", reference(row.transaction_hash, "tx", false)],
    ["Sender", reference(row.sender, "address", false)],
    ["Block · index", count(row.block_number) + " · " + shown(row.transaction_index)],
    ["Interaction", labels[row.interaction] || row.interaction],
    ["Native value (atomic)", count(BigInt(row.value_atomic))],
    ["Fee (atomic)", row.fee_atomic == null ? "Unavailable" : count(BigInt(row.fee_atomic))],
  ];
  if (row.recipient) entries.splice(2, 0, ["Recipient", reference(row.recipient, "address", false)]);
  if (row.contract_address) entries.splice(2, 0, ["Created address", reference(row.contract_address, "address", false)]);
  return facts(entries);
}
function renderHistory() {
  const query = $("tx-search").value.trim().toLowerCase(), direction = $("tx-direction").value.toLowerCase();
  const state = $("tx-status").value.toLowerCase(), filter = $("tx-value").value;
  const matching = report.transactions.filter((row) =>
    (!query || [row.transaction_hash, row.sender, row.recipient, row.contract_address, row.selector,
      addressLabels[row.sender]?.label, addressLabels[row.target]?.label].some((value) => value?.toLowerCase().includes(query))) &&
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
      return [row.timestamp_utc.slice(0, 10) + " " + clock(row.timestamp_utc), reference(row.transaction_hash, "tx"),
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
toggleSection("history", report.transactions.length > 0);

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
const range = coverage.requested_range;
const requestedBlocks = range.to_block - range.from_block + 1;
const fullBlockCoverage = coverage.scanned_block_count === requestedBlocks && !coverage.uncovered_ranges.length;
const coverageStatus = $("coverage-status");
coverageStatus.append(element("span", fullBlockCoverage ? "Complete block coverage" : "Partial block coverage",
  fullBlockCoverage ? "pill" : "pill partial"));
if (coverage.selected_transactions)
  coverageStatus.append(element("span", "Selected transaction subset", "pill scope"));
if (coverage.source_truncated)
  coverageStatus.append(element("span", "Source search truncated", "pill partial"));
if (coverage.source_rows_omitted)
  coverageStatus.append(element("span", "Source transaction count mismatch", "pill partial"));
if (fullBlockCoverage && !coverage.complete_collection && !coverage.missing_receipts.length)
  coverageStatus.append(element("span", "Collection checks incomplete", "pill partial"));
const logs = contract.receipt_log_coverage;
[
  ["Block range (inclusive)", ranges([[range.from_block, range.to_block]])],
  ["Blocks scanned", count(coverage.scanned_block_count) + " of " + count(requestedBlocks)],
  ["Transactions analyzed", count(coverage.source_transaction_count)],
  ["Missing receipts", count(coverage.missing_receipts.length)],
].forEach(([name, value]) => field($("coverage-details"), name, value));
$("coverage-note").textContent = [
  labels[coverage.collection_method],
  coverage.collection_finished_at_utc ? "Collected " + at(coverage.collection_finished_at_utc, false) : "",
].filter(Boolean).join(" · ");
$("coverage-more").append(details("Coverage details and analysis settings", (body) => {
  const entries = [
    ["Receipt logs available", logs.transactions_with_logs_available
      ? count(logs.transactions_with_logs_available) + " of " + count(coverage.source_transaction_count) + " transactions"
      : "Unavailable"],
    ["Graph limits", [
      quantity(metadata.parameters.max_depth, "hop"), quantity(metadata.parameters.max_nodes, "address", "addresses"),
      quantity(metadata.parameters.max_edges, "edge"), quantity(metadata.parameters.max_paths, "path"),
      quantity(metadata.parameters.max_states, "state"),
    ].join(" · ")],
    ["Pattern settings", duration(metadata.parameters.window_seconds) + " window · " +
      duration(metadata.parameters.inactive_seconds) + " inactivity · " + count(metadata.parameters.max_results) + " matches per pattern"],
    ["Toolkit version", metadata.tool_version],
  ];
  if (!fullBlockCoverage) entries.unshift(
    ["Scanned ranges", ranges(coverage.scanned_ranges) || "None"],
    ["Uncovered ranges", ranges(coverage.uncovered_ranges) || "None"],
  );
  if (coverage.missing_ranges.length) entries.push(["Missing blocks", ranges(coverage.missing_ranges)]);
  if (coverage.intentionally_unscanned_ranges.length)
    entries.push(["Intentionally unscanned", ranges(coverage.intentionally_unscanned_ranges)]);
  if (balance) entries.push(["Balance query block", count(balance.block_number)]);
  if (runtime) entries.push(["Bytecode query block", count(runtime.block_number)]);
  if (overview.xlink) entries.push(["XLINK observed (current state)", at(overview.xlink.observed_at_utc)]);
  if (coverage.collection_started_at_utc)
    entries.push(["Collection started", at(coverage.collection_started_at_utc)]);
  if (coverage.scanned_time_bounds.first_block_utc)
    entries.push(["Scanned block times", period(coverage.scanned_time_bounds.first_block_utc, coverage.scanned_time_bounds.last_block_utc)]);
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
}));
