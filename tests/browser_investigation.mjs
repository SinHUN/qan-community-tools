// Optional real-browser checks; use PLAYWRIGHT_MODULE and BROWSER_EXECUTABLE as
// for the graph browser tests. Pass a generated report and optional image folder.
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import path from "node:path";
import { pathToFileURL } from "node:url";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const browser = await chromium.launch({
  headless: true,
  executablePath: process.env.BROWSER_EXECUTABLE || undefined,
});
const url = pathToFileURL(path.resolve(process.argv[2])).href;
const screenshots = process.argv[3];
try {
  const context = await browser.newContext({
    viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1.5, offline: true,
    locale: "en-GB", timezoneId: "UTC",
  });
  const errors = [], requests = [];
  context.on("request", (request) => {
    if (/^https?:/.test(request.url())) requests.push(request.url());
  });
  const page = await context.newPage();
  page.on("pageerror", (error) => errors.push(String(error)));
  await page.goto(url);
  const data = await page.locator("#investigation-data").evaluate((node) => JSON.parse(node.textContent));
  const frame = page.frameLocator("iframe");
  await frame.locator(".focused").waitFor();
  assert.equal(await frame.locator(".focused").getAttribute("data-node"), data.overview.address);
  assert.equal(await page.locator("#frequency .bar-group").count(), data.activity.activity_buckets.length);
  assert.equal(await page.locator("#subject").innerText(), data.overview.address);
  assert.equal(await page.evaluate(() => window.__pwned), undefined);
  const chart = page.locator("#activity");
  if (screenshots) {
    const overview = await page.locator("#overview").boundingBox();
    await page.screenshot({
      path: path.join(screenshots, "address-investigation-overview.png"),
      clip: { x: 0, y: 0, width: 1440, height: Math.ceil(overview.y + overview.height + 16) },
    });
    await chart.screenshot({ path: path.join(screenshots, "address-investigation-charts.png") });
    await frame.locator("#fit").click();
    await frame.locator(".focused").press("Enter");
    await page.locator("iframe").screenshot({ path: path.join(screenshots, "address-investigation-graph.png") });
  }
  const initialEdges = await frame.locator(".edge").count();
  await frame.locator("#positive").check();
  assert.ok(await frame.locator(".edge").count() <= initialEdges);
  await frame.locator("#reset").click();
  assert.equal(await frame.locator(".edge").count(), initialEdges);
  await frame.locator("#search").fill(data.overview.address);
  await frame.locator("#find").click();
  assert.ok((await frame.locator("#detail-body").innerText()).includes(data.overview.address));
  await frame.locator("#mode").selectOption("individual");
  assert.ok(await frame.locator(".edge").count() >= initialEdges);
  if (data.creator_history) {
    const creator = data.creator_history;
    await page.getByText("Creator and funding history", { exact: true }).click();
    const section = page.locator("#contract");
    await section.getByText(creator.creation.transaction_hash, { exact: true }).waitFor();
    if (creator.upstream_funding.paths.length) {
      await section.getByText(/^Upstream funding paths/).click();
      const paths = section.getByText(/^\d+ hops? ·/);
      await paths.first().waitFor();
      assert.equal(await paths.count(), creator.upstream_funding.paths.length);
    }
    const label = data.address_labels?.[creator.address];
    if (label?.label) {
      await frame.locator("#search").fill(label.label);
      await frame.locator("#find").click();
      const details = await frame.locator("#detail-body").innerText();
      assert.ok(details.includes(creator.address));
      assert.ok(details.includes(label.label));
      if (label.label_provenance) assert.ok(details.includes(label.label_provenance.source));
      await page.locator("#tx-search").fill(label.label);
      assert.ok(await page.locator("#transactions tbody tr").count() > 0);
      await page.locator("#tx-search").fill("");
    }
  }
  const rows = page.locator("#transactions tbody tr:not(.tx-detail)");
  if (data.transactions.length) {
    const example = data.transactions[0];
    await page.locator("#tx-search").fill(example.transaction_hash);
    assert.equal(await rows.count(), 1);
    await page.locator("#transactions button[aria-expanded]").click();
    assert.ok((await page.locator(".tx-detail").innerText()).includes(example.transaction_hash));
    await page.locator("#tx-search").fill("");
    await page.getByRole("button", { name: "Requested QANX" }).click();
    assert.equal(await page.locator('th[aria-sort="ascending"]').innerText(), "Requested QANX ↑");
    await page.locator("#tx-value").selectOption("zero");
    assert.equal(await rows.count(), Math.min(25, data.activity.zero_value_count));
    await page.locator("#tx-value").selectOption("");
  }
  await page.setViewportSize({ width: 390, height: 844 });
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  assert.ok(await frame.locator("html").evaluate((node) => node.scrollWidth <= innerWidth));
  await page.setViewportSize({ width: 1100, height: 900 });
  await page.emulateMedia({ media: "print" });
  assert.equal(await page.locator("nav").isVisible(), false);
  assert.equal(await page.locator("iframe").isVisible(), true);
  await frame.locator("body.print-view").waitFor();
  assert.equal(await frame.locator("#controls").isVisible(), false);
  if (process.env.INVESTIGATION_PRINT_PDF)
    await page.pdf({ path: process.env.INVESTIGATION_PRINT_PDF, preferCSSPageSize: true, printBackground: true });
  assert.deepEqual(errors, []);
  assert.deepEqual(requests, []);
  console.log("Offline report, chart, highlighted graph, filters, narrow layout and print checks passed.");
} finally {
  await browser.close();
}
