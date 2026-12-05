// Optional browser regression checks using an existing HTML export as a template.
// Usage and Playwright/browser environment variables match browser_graph.mjs.
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFile } from "node:fs/promises";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const html = await readFile(process.argv[2], "utf8");
const payload =
  /(<script id="graph-data" type="application\/json">)(.*?)(<\/script>)/s;
const original = JSON.parse(html.match(payload)[2]);
const row = original.transactions.find(
  (r) => r.target && r.source !== r.target,
);
assert.ok(
  row,
  "Template must contain a transaction between different addresses",
);
const connected = [row.source, row.target].map((address) => ({
  ...original.nodes.find((n) => n.address === address),
  category: "connected",
}));
const isolated = {
  address: "0x" + "0".repeat(40),
  kind: "address",
  label: "Isolated reference",
  category: "reference",
  label_source: "analyst",
};
assert.ok(!connected.some((n) => n.address === isolated.address));
const browser = await chromium.launch({
  headless: true,
  executablePath: process.env.BROWSER_EXECUTABLE || undefined,
});
const errors = [],
  requests = [];
async function open(nodes, transactions) {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 1000 },
  });
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("request", (r) => {
    if (/^https?:/.test(r.url())) requests.push(r.url());
  });
  const data = { ...original, nodes, transactions };
  const safe = JSON.stringify(data).replaceAll("<", "\\u003c");
  await page.setContent(
    html.replace(payload, (_, start, _body, end) => start + safe + end),
  );
  return page;
}
async function checkNodes(page, count) {
  assert.equal(await page.locator("[data-node]").count(), count);
  assert.equal(await page.locator("#empty").isVisible(), count === 0);
  const radii = await page
    .locator(".node circle")
    .evaluateAll((nodes) => nodes.map((n) => Number(n.getAttribute("r"))));
  assert.ok(radii.every((r) => Number.isFinite(r) && r > 0));
}
try {
  const mixed = await open([...connected, isolated], [row]);
  await checkNodes(mixed, 3);
  await mixed.locator("#search").fill(isolated.label);
  await mixed.locator("#find").click();
  assert.ok(
    (await mixed.locator("#detail-body").innerText()).includes(
      isolated.address,
    ),
  );
  assert.equal(
    await mixed
      .locator("#detail-body dt")
      .filter({ hasText: /^Matching transactions$/ })
      .evaluate((n) => n.nextElementSibling.textContent),
    "0",
  );
  await mixed.locator("#category").selectOption("reference");
  await checkNodes(mixed, 1);
  assert.equal(await mixed.locator(".edge").count(), 0);
  await mixed.locator("#reset").click();
  const aboveValue = (BigInt(row.value_atomic) + 1n)
    .toString()
    .padStart(19, "0");
  await mixed
    .locator("#minimum")
    .fill(aboveValue.slice(0, -18) + "." + aboveValue.slice(-18));
  await checkNodes(mixed, 1); // Filtered endpoints do not become isolated references.
  for (const id of ["size", "weight"]) {
    await mixed.locator("#" + id).selectOption("value");
    await checkNodes(mixed, 1);
  }
  await mixed.locator("#reset").click();
  await mixed
    .locator("#status")
    .selectOption(row.status === "success" ? "failed" : "success");
  await checkNodes(mixed, 1);
  await mixed.locator("#reset").click();
  await mixed.locator("#to-time").fill(row.timestamp_utc.slice(0, 19));
  await checkNodes(mixed, 1);
  await mixed.locator("#reset").click();
  await checkNodes(mixed, 3);
  await mixed.locator("#category").selectOption("connected");
  await checkNodes(mixed, 2);
  const only = await open([isolated], []);
  await checkNodes(only, 1);
  await only.locator("#fit").click();
  const box = await only.locator("[data-node]").boundingBox();
  const canvas = await only.locator("#canvas").boundingBox();
  assert.ok(box.x >= canvas.x && box.y >= canvas.y);
  assert.ok(box.x + box.width <= canvas.x + canvas.width);
  assert.ok(box.y + box.height <= canvas.y + canvas.height);
  await only.locator("#search").fill(isolated.address);
  await only.locator("#find").click();
  assert.ok(
    (await only.locator("#detail-body").innerText()).includes(isolated.address),
  );
  const empty = await open([], []);
  await checkNodes(empty, 0);
  assert.deepEqual(errors, []);
  assert.deepEqual(requests, []);
  console.log(
    "Isolated-node checks passed: mixed/zero-edge/empty graphs, selection, fit, category, amount, status, UTC and reset.",
  );
} finally {
  await browser.close();
}
