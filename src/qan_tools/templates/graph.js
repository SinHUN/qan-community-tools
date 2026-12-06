"use strict";
const data = JSON.parse(document.getElementById("graph-data").textContent);
const $ = (id) => document.getElementById(id),
  NS = "http://www.w3.org/2000/svg";
const svg = $("canvas"),
  scene = $("scene"),
  nodeMap = new Map(data.nodes.map((n) => [n.address, n]));
const incidentAddresses = new Set(
  data.transactions.flatMap((r) => [r.source, r.target].filter(Boolean)),
);
const isolatedNodes = data.nodes.filter((n) => !incidentAddresses.has(n.address));
const categories = [
  ...new Set(data.nodes.map((n) => n.category).filter(Boolean)),
].sort();
const palette = ["#688fac", "#6b9b91", "#9b87ad", "#b59368", "#7e94b1"];
const positions = new Map(),
  camera = { x: 0, y: 0, k: 1 };
let visibleRows = [],
  edges = [],
  activeNodes = [],
  selection = null,
  drag = null,
  initial = true;
function el(tag, attrs = {}, text = null) {
  const n = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, String(v));
  if (text !== null) n.textContent = text;
  return n;
}
function text(tag, value, className = "") {
  const n = document.createElement(tag);
  n.textContent = value;
  if (className) n.className = className;
  return n;
}
function field(parent, name, value, link = null) {
  parent.append(text("dt", name));
  const dd = text("dd", "");
  if (link && data.viewer.allow_explorer) {
    const a = text("a", value, "mono");
    a.href = link;
    a.target = "_blank";
    a.rel = "noreferrer noopener";
    dd.append(a);
  } else {
    dd.textContent = value === null ? "Unavailable" : String(value);
  }
  parent.append(dd);
  return dd;
}
function native(v) {
  const n = BigInt(v),
    s = n.toString().padStart(19, "0");
  return s.slice(0, -18) + "." + s.slice(-18);
}
function amount(v) {
  const m = v.trim().match(/^(\d+)(?:\.(\d{0,18}))?$/);
  if (!m)
    throw Error("Use a nonnegative amount with at most 18 decimal places.");
  return BigInt(m[1]) * 10n ** 18n + BigInt((m[2] || "").padEnd(18, "0"));
}
function short(v) {
  return v.slice(0, 8) + "…" + v.slice(-6);
}
function transform() {
  scene.setAttribute(
    "transform",
    "translate(" + camera.x + "," + camera.y + ") scale(" + camera.k + ")",
  );
}
function fit() {
  if (!activeNodes.length) return;
  const xs = activeNodes.map((n) => positions.get(n.address).x),
    ys = activeNodes.map((n) => positions.get(n.address).y);
  const loX = Math.min(...xs) - 85,
    hiX = Math.max(...xs) + 85,
    loY = Math.min(...ys) - 85,
    hiY = Math.max(...ys) + 85;
  if (document.body.classList.contains("print-view")) {
    svg.setAttribute("viewBox", [loX, loY, hiX - loX, hiY - loY].join(" "));
    scene.removeAttribute("transform");
    return;
  }
  svg.removeAttribute("viewBox");
  camera.k = Math.min(
    2,
    (svg.clientWidth - 60) / (hiX - loX),
    (svg.clientHeight - 85) / (hiY - loY),
  );
  camera.x = svg.clientWidth / 2 - ((loX + hiX) / 2) * camera.k;
  camera.y = svg.clientHeight / 2 - ((loY + hiY) / 2) * camera.k;
  transform();
}
function rank(values) {
  const sorted = [...new Set(values.map(String))].sort((a, b) =>
    BigInt(a) < BigInt(b) ? -1 : BigInt(a) > BigInt(b) ? 1 : 0,
  );
  return new Map(sorted.map((v, i) => [v, i / Math.max(1, sorted.length - 1)]));
}
function layout() {
  const n = data.nodes.length;
  if (!n) return;
  const degree = new Map(data.nodes.map((n) => [n.address, 0]));
  for (const row of data.transactions) {
    degree.set(row.source, (degree.get(row.source) || 0) + 1);
    if (row.target) degree.set(row.target, (degree.get(row.target) || 0) + 1);
  }
  const ordered = [...data.nodes].sort(
    (a, b) =>
      Number(b.address === data.viewer.focus) -
        Number(a.address === data.viewer.focus) ||
      degree.get(b.address) - degree.get(a.address) ||
      (a.address < b.address ? -1 : 1),
  );
  positions.set(ordered[0].address, { x: 0, y: 0 });
  const ringCapacity = data.viewer.focus ? 32 : 24;
  for (let i = 1; i < n; i++) {
    const ring = Math.floor((i - 1) / ringCapacity) + 1,
      index = (i - 1) % ringCapacity,
      count = Math.min(ringCapacity, n - 1 - (ring - 1) * ringCapacity),
      angle = (index / count) * Math.PI * 2 - Math.PI / 2;
    positions.set(ordered[i].address, {
      x: Math.cos(angle) * ring * 240,
      y: Math.sin(angle) * ring * 240,
    });
  }
}
function filterRows() {
  const minimum = amount($("minimum").value || "0");
  const from = $("from-time").value
      ? Date.parse($("from-time").value + "Z")
      : -Infinity,
    to = $("to-time").value ? Date.parse($("to-time").value + "Z") : Infinity;
  if (from >= to)
    throw Error("The UTC interval must have a positive duration.");
  const status = $("status").value,
    category = $("category").value;
  return data.transactions.filter(
    (row) =>
      BigInt(row.value_atomic) >= minimum &&
      (!$("positive").checked || BigInt(row.value_atomic) > 0n) &&
      Date.parse(row.timestamp_utc) >= from &&
      Date.parse(row.timestamp_utc) < to &&
      (status === "any" || (row.status || "unknown") === status) &&
      (!category ||
        nodeMap.get(row.source)?.category === category ||
        nodeMap.get(row.target)?.category === category),
  );
}
function buildEdges(rows) {
  if ($("mode").value === "individual")
    return rows
      .filter((r) => r.target !== null)
      .map((r) => ({
        key: r.transaction_hash,
        source: r.source,
        target: r.target,
        rows: [r],
        count: 1,
        value: r.status === "success" ? BigInt(r.value_atomic) : 0n,
      }));
  const groups = new Map();
  for (const row of rows) {
    if (row.target === null) continue;
    const key = row.source + ">" + row.target;
    if (!groups.has(key))
      groups.set(key, {
        key,
        source: row.source,
        target: row.target,
        rows: [],
        count: 0,
        value: 0n,
      });
    const e = groups.get(key);
    e.rows.push(row);
    e.count++;
    if (row.status === "success") e.value += BigInt(row.value_atomic);
  }
  return [...groups.values()].sort((a, b) => (a.key < b.key ? -1 : 1));
}
function showTransaction(row) {
  $("details").classList.add("active");
  $("detail-title").textContent = "Individual transaction";
  const body = $("detail-body");
  body.replaceChildren();
  const dl = text("dl", "");
  body.append(dl);
  field(
    dl,
    "Transaction hash",
    row.transaction_hash,
    data.viewer.transaction_url + row.transaction_hash,
  );
  field(dl, "Status", row.status || "Unknown").className =
    "status " + (row.status || "unknown");
  field(dl, "Source", row.source, data.viewer.address_url + row.source);
  field(
    dl,
    "Destination",
    row.target,
    row.target ? data.viewer.address_url + row.target : null,
  );
  field(
    dl,
    "Block / transaction index",
    row.block_number +
      " / " +
      (row.transaction_index === null ? "Unavailable" : row.transaction_index),
  );
  field(dl, "Block hash", row.block_hash).className = "mono";
  field(dl, "UTC timestamp", row.timestamp_utc);
  field(dl, "Requested native value", row.value_native);
  field(dl, "Requested atomic value", row.value_atomic).className = "mono";
  field(
    dl,
    "Successful atomic value",
    row.status === "success" ? row.value_atomic : null,
  );
  field(dl, "Transaction fee (native)", row.fee_native);
  field(dl, "Gas used", row.gas_used);
  field(dl, "Effective gas price (atomic)", row.effective_gas_price_atomic);
  field(dl, "Asset", row.asset_id);
  field(dl, "Input data", row.input_data).className = "mono";
  if (row.contract_address)
    field(
      dl,
      "Created contract",
      row.contract_address,
      data.viewer.address_url + row.contract_address,
    );
}
function transactionList(parent, rows) {
  const list = text("div", "", "tx-list");
  for (const row of rows) {
    const button = text("button", row.transaction_hash);
    button.onclick = () => showTransaction(row);
    list.append(button);
  }
  parent.append(list);
}
function selectEdge(edge) {
  selection = { type: "edge", key: edge.key };
  highlight();
  if (edge.rows.length === 1 && $("mode").value === "individual") {
    showTransaction(edge.rows[0]);
    return;
  }
  $("details").classList.add("active");
  $("detail-title").textContent = "Aggregated address pair";
  const body = $("detail-body");
  body.replaceChildren();
  const dl = text("dl", "");
  body.append(dl);
  field(dl, "Source", edge.source, data.viewer.address_url + edge.source);
  field(dl, "Destination", edge.target, data.viewer.address_url + edge.target);
  field(dl, "Transactions", edge.count);
  field(dl, "Successful native value", native(edge.value));
  field(
    dl,
    "Requested native value",
    native(edge.rows.reduce((s, r) => s + BigInt(r.value_atomic), 0n)),
  );
  const fees = edge.rows.filter((r) => r.fee_atomic !== null);
  field(
    dl,
    "Known fees (native)",
    native(fees.reduce((s, r) => s + BigInt(r.fee_atomic), 0n)),
  );
  field(dl, "Unknown fee count", edge.count - fees.length);
  field(
    dl,
    "Success / failed / unknown",
    edge.rows.filter((r) => r.status === "success").length +
      " / " +
      edge.rows.filter((r) => r.status === "failed").length +
      " / " +
      edge.rows.filter((r) => r.status === null).length,
  );
  body.append(text("h2", "Individual transaction references"));
  transactionList(body, edge.rows);
}
function selectNode(id) {
  selection = { type: "node", key: id };
  highlight();
  $("details").classList.add("active");
  const node = nodeMap.get(id),
    rows = visibleRows.filter((r) => r.source === id || r.target === id);
  $("detail-title").textContent =
    node.kind === "contract" ? "Contract address" : "Address";
  const body = $("detail-body");
  body.replaceChildren();
  const dl = text("dl", "");
  body.append(dl);
  field(dl, "Address", id, data.viewer.address_url + id);
  if (node.label) field(dl, "Label", node.label);
  if (node.category) field(dl, "Category", node.category);
  if (node.label_source) field(dl, "Label origin", node.label_source);
  const provenance = node.label_provenance;
  if (provenance) {
    field(dl, "Source", provenance.source);
    field(dl, "Added", provenance.added_date);
    field(dl, "Last reviewed", provenance.last_reviewed_date);
    if (provenance.notes) field(dl, "Notes", provenance.notes);
  }
  field(dl, "Matching transactions", rows.length);
  field(
    dl,
    "Successful / failed / unknown",
    rows.filter((r) => r.status === "success").length +
      " / " +
      rows.filter((r) => r.status === "failed").length +
      " / " +
      rows.filter((r) => r.status === null).length,
  );
  body.append(text("h2", "Transaction references"));
  transactionList(body, rows);
}
function clearSelection() {
  selection = null;
  $("details").classList.remove("active");
  $("detail-title").textContent = "Selection";
  $("detail-body").replaceChildren(
    text("p", "Select an address or transaction.", "hint"),
  );
  highlight();
}
function highlight() {
  for (const element of scene.querySelectorAll("[data-edge]")) {
    const e = edges[Number(element.dataset.edge)];
    const match =
      !selection ||
      (selection.type === "edge"
        ? e.key === selection.key
        : e.source === selection.key || e.target === selection.key);
    element.style.opacity = match ? ".78" : ".08";
  }
  for (const element of scene.querySelectorAll("[data-node]")) {
    const id = element.dataset.node;
    let match =
      !selection || (selection.type === "node" && id === selection.key);
    if (selection?.type === "node")
      match =
        match ||
        edges.some(
          (e) =>
            (e.source === selection.key && e.target === id) ||
            (e.target === selection.key && e.source === id),
        );
    if (selection?.type === "edge") {
      const e = edges.find((e) => e.key === selection.key);
      match = e && (e.source === id || e.target === id);
    }
    element.style.opacity = match ? "1" : ".22";
  }
}
function render() {
  try {
    visibleRows = filterRows();
    $("error").textContent = "";
  } catch (error) {
    $("error").textContent = error.message;
    return;
  }
  edges = buildEdges(visibleRows);
  const ids = new Set(
    visibleRows.flatMap((r) => (r.target ? [r.source, r.target] : [r.source])),
  );
  if (data.viewer.focus) ids.add(data.viewer.focus);
  for (const n of isolatedNodes)
    if (!$("category").value || n.category === $("category").value)
      ids.add(n.address);
  activeNodes = data.nodes.filter((n) => ids.has(n.address));
  const counts = new Map(activeNodes.map((n) => [n.address, 0])),
    values = new Map(activeNodes.map((n) => [n.address, 0n]));
  for (const row of visibleRows) {
    for (const id of new Set([row.source, row.target].filter(Boolean))) {
      counts.set(id, (counts.get(id) || 0) + 1);
      if (row.status === "success")
        values.set(id, (values.get(id) || 0n) + BigInt(row.value_atomic));
    }
  }
  const sizeRank = rank(
    activeNodes.map((n) =>
      $("size").value === "value"
        ? values.get(n.address)
        : counts.get(n.address),
    ),
  );
  const radii = new Map(
    activeNodes.map((n) => [
      n.address,
      $("size").value === "uniform"
        ? 9
        : 8 +
          sizeRank.get(
            String(
              $("size").value === "value"
                ? values.get(n.address)
                : counts.get(n.address),
            ),
          ) *
            11,
    ]),
  );
  const edgeRank = rank(
    edges.map((e) => ($("weight").value === "value" ? e.value : e.count)),
  );
  scene.replaceChildren();
  const pairs = new Map();
  for (const e of edges) {
    const key = e.source + ">" + e.target;
    if (!pairs.has(key)) pairs.set(key, []);
    pairs.get(key).push(e);
  }
  for (let i = 0; i < edges.length; i++) {
    const e = edges[i],
      a = positions.get(e.source),
      b = positions.get(e.target),
      group = pairs.get(e.source + ">" + e.target),
      index = group.indexOf(e);
    let path;
    if (e.source === e.target) {
      const r = radii.get(e.source),
        lift = 40 + (index % 9) * 7;
      path =
        "M" +
        (a.x + r) +
        "," +
        a.y +
        " C" +
        (a.x + lift) +
        "," +
        (a.y - lift * 2) +
        " " +
        (a.x - lift) +
        "," +
        (a.y - lift * 2) +
        " " +
        (a.x - r) +
        "," +
        a.y;
    } else {
      const dx = b.x - a.x,
        dy = b.y - a.y,
        length = Math.hypot(dx, dy) || 1,
        ux = dx / length,
        uy = dy / length,
        startR = radii.get(e.source) + 2,
        endR = radii.get(e.target) + 10,
        offset =
          ((index % 9) - 4) * 5 +
          (pairs.has(e.target + ">" + e.source) ? 18 : 0);
      path =
        "M" +
        (a.x + ux * startR) +
        "," +
        (a.y + uy * startR) +
        " Q" +
        ((a.x + b.x) / 2 - uy * offset) +
        "," +
        ((a.y + b.y) / 2 + ux * offset) +
        " " +
        (b.x - ux * endR) +
        "," +
        (b.y - uy * endR);
    }
    const width =
      $("weight").value === "uniform"
        ? 1.5
        : 1.2 +
          edgeRank.get(
            String($("weight").value === "value" ? e.value : e.count),
          ) *
            4;
    const p = el("path", {
      d: path,
      class: "edge",
      "data-edge": i,
      "stroke-width": width,
      "marker-end": "url(#arrow)",
    });
    if (e.rows.every((r) => r.status === "failed")) {
      p.style.stroke = "#b66b6b";
      p.style.strokeDasharray = "5 4";
    }
    p.append(
      el(
        "title",
        {},
        e.count + " transaction(s) · successful value " + native(e.value),
      ),
    );
    p.addEventListener("click", (event) => {
      event.stopPropagation();
      selectEdge(e);
    });
    scene.append(p);
  }
  for (const n of activeNodes) {
    const p = positions.get(n.address),
      r = radii.get(n.address),
      g = el("g", {
        "data-node": n.address,
        transform: "translate(" + p.x + "," + p.y + ")",
        class: n.address === data.viewer.focus ? "node focused" : "node",
        tabindex: 0,
        role: "button",
        "aria-label": n.address,
      });
    const fill = n.category
      ? palette[(categories.indexOf(n.category) + 1) % palette.length]
      : palette[0];
    g.append(
      n.kind === "contract"
        ? el("rect", {
            x: -r,
            y: -r,
            width: r * 2,
            height: r * 2,
            rx: 3,
            fill,
            stroke: "white",
            "stroke-width": 2,
          })
        : el("circle", { r, fill, stroke: "white", "stroke-width": 2 }),
    );
    g.append(el("title", {}, n.address + (n.label ? " · " + n.label : "")));
    g.append(
      el(
        "text",
        { y: r + 16, "text-anchor": "middle" },
        n.label || short(n.address),
      ),
    );
    g.addEventListener("click", (event) => {
      event.stopPropagation();
      selectNode(n.address);
    });
    g.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        selectNode(n.address);
      }
    });
    scene.append(g);
  }
  $("summary").textContent =
    activeNodes.length +
    " addresses · " +
    visibleRows.length +
    " transactions · " +
    edges.length +
    ($("mode").value === "aggregated"
      ? " aggregated pairs"
      : " individual edges");
  $("empty").hidden = activeNodes.length !== 0;
  clearSelection();
  if (initial) {
    fit();
    initial = false;
  }
}
function find() {
  const q = $("search").value.trim().toLowerCase();
  if (!q) return;
  const matches = activeNodes.filter(
    (n) => n.address.includes(q) || (n.label || "").toLowerCase().includes(q),
  );
  $("search-result").textContent = matches.length
    ? matches.length + " matching address(es)"
    : "No matching address in this view";
  if (matches.length) {
    const n = matches[0],
      p = positions.get(n.address);
    camera.k = 1.5;
    camera.x = svg.clientWidth / 2 - p.x * camera.k;
    camera.y = svg.clientHeight / 2 - p.y * camera.k;
    transform();
    selectNode(n.address);
  }
}
for (const category of categories) {
  const option = text("option", category);
  option.value = category;
  $("category").append(option);
}
$("network").textContent = data.metadata.network;
$("origin").textContent = (data.metadata.dataset.data_origin || "").includes(
  "synthetic",
)
  ? "Synthetic example"
  : "";
$("mode").value = data.viewer.initial_mode;
if (data.viewer.focus) {
  document.body.classList.add("embedded");
  $("positive-control").hidden = false;
  document.querySelector("header h1").textContent = "Address relationships";
  window.addEventListener("message", (event) => {
    if (event.source !== window.parent || event.data?.type !== "qan-investigation-print")
      return;
    document.body.classList.toggle("print-view", event.data.active === true);
    fit();
  });
}
const coverage = $("coverage"),
  dataset = data.metadata.dataset;
field(
  coverage,
  "Blocks (inclusive)",
  dataset.requested_range.from_block + "–" + dataset.requested_range.to_block,
);
field(coverage, "Collection", dataset.complete ? "Complete" : "Incomplete");
field(
  coverage,
  "Scanned / missing blocks",
  dataset.scanned_blocks.length + " / " + (dataset.missing_blocks || []).length,
);
field(coverage, "Missing receipts", (dataset.missing_receipts || []).length);
if (data.metadata.truncated || data.metadata.source_truncated)
  field(coverage, "Source selection", "Truncated search result");
if (data.metadata.source_rows_omitted)
  field(coverage, "Source transactions", "Recorded count mismatch");
field(coverage, "Asset", data.metadata.asset_id);
for (const id of [
  "mode",
  "from-time",
  "to-time",
  "status",
  "category",
  "size",
  "weight",
  "positive",
])
  $(id).addEventListener("change", render);
$("minimum").addEventListener("input", render);
$("find").onclick = find;
$("search").addEventListener("keydown", (event) => {
  if (event.key === "Enter") find();
});
$("fit").onclick = fit;
$("clear").onclick = clearSelection;
$("reset").onclick = () => {
  $("positive").checked = false;
  $("minimum").value = "0";
  $("from-time").value = "";
  $("to-time").value = "";
  $("status").value = "any";
  $("category").value = "";
  $("search").value = "";
  $("search-result").textContent = "";
  render();
  fit();
};
$("download").onclick = () => {
  const { viewer, ...dataset } = data;
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(dataset, null, 2)], { type: "application/json" }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = "transaction-graph.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};
svg.addEventListener(
  "wheel",
  (event) => {
    event.preventDefault();
    const bounds = svg.getBoundingClientRect(),
      x = event.clientX - bounds.left,
      y = event.clientY - bounds.top,
      k = Math.max(
        0.15,
        Math.min(6, camera.k * Math.exp(-event.deltaY * 0.001)),
      );
    camera.x = x - ((x - camera.x) / camera.k) * k;
    camera.y = y - ((y - camera.y) / camera.k) * k;
    camera.k = k;
    transform();
  },
  { passive: false },
);
svg.addEventListener("pointerdown", (event) => {
  if (event.target.closest("[data-node],[data-edge]")) return;
  drag = {
    x: event.clientX,
    y: event.clientY,
    cx: camera.x,
    cy: camera.y,
    moved: false,
  };
  svg.setPointerCapture(event.pointerId);
  svg.classList.add("panning");
});
svg.addEventListener("pointermove", (event) => {
  if (!drag) return;
  const dx = event.clientX - drag.x,
    dy = event.clientY - drag.y;
  drag.moved = drag.moved || Math.abs(dx) + Math.abs(dy) > 4;
  camera.x = drag.cx + dx;
  camera.y = drag.cy + dy;
  transform();
});
svg.addEventListener("pointerup", () => {
  if (drag && !drag.moved) clearSelection();
  drag = null;
  svg.classList.remove("panning");
});
new ResizeObserver(() => {
  if (!initial) fit();
}).observe(svg);
layout();
render();
