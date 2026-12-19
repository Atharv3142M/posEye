// Drive the real posEye renderer (built dist, served by vite preview) against the live orchestrator:
// open the frame tagger on a job paused for GCPs, type the surveyed points, click each mark on its
// frame, export gcp_list.txt, then "Validate and continue". The Electron bridge is stubbed with the
// API base and token only; no tagger or API code is replaced.
const { chromium } = require("playwright");
const fs = require("fs");
const [jobId, tagsPath, shotDir] = process.argv.slice(2);
const tags = JSON.parse(fs.readFileSync(tagsPath, "utf8"));

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 3400, height: 3300 }, deviceScaleFactor: 1 });
  page.on("pageerror", (e) => console.log("pageerror", e.message));
  await page.addInitScript(() => {
    const env = { apiBase: "http://127.0.0.1:8765", apiToken: "qual", version: "qual", isPackaged: false };
    window.dt = { env: () => Promise.resolve(env), envSync: () => env };
  });
  await page.goto(`http://127.0.0.1:5173/#/processing/${jobId}`);
  await page.getByRole("button", { name: "Open frame tagger" }).click();
  await page.getByPlaceholder(/EPSG:32633/).fill(tags.crsHeader);
  for (const [i, p] of tags.points.entries()) {
    await page.getByRole("button", { name: "Add point" }).click();
    await page.getByLabel(`Point ID, row ${i + 1}`).fill(p.id);
    for (const k of ["x", "y", "z"]) await page.getByLabel(`${p.id} ${k.toUpperCase()}`).fill(String(p[k]));
  }
  for (const o of tags.observations) {
    const frameSel = page.getByLabel("Frame");
    const idx = await frameSel.evaluate((el, n) => [...el.options].findIndex((op) => op.text.startsWith(n)), o.frame);
    await frameSel.selectOption(String(idx));
    const img = page.locator(`img[alt="${o.frame}"]`);
    await img.waitFor();
    await page.getByLabel(`Select ${o.pointId} for marking`).check();
    const fit = await img.evaluate((el) => {
      const r = el.getBoundingClientRect();
      const s = Math.min(r.width / el.naturalWidth, r.height / el.naturalHeight);
      return { left: r.left, top: r.top, s, ox: (r.width - el.naturalWidth * s) / 2, oy: (r.height - el.naturalHeight * s) / 2 };
    });
    await page.mouse.click(fit.left + fit.ox + o.px * fit.s, fit.top + fit.oy + o.py * fit.s);
    await page.getByText(/Marked at \(/).waitFor();
  }
  await page.screenshot({ path: `${shotDir}/tagger_marked.png` });
  await page.getByRole("button", { name: "Export gcp_list.txt" }).click();
  const done = page.getByText(/Exported \d+ control points/);
  await done.waitFor({ timeout: 20000 });
  console.log("export:", await done.innerText());
  const exported = await page.locator("code").filter({ hasText: "gcp_list.txt" }).last().innerText();
  await page.getByLabel("Path to gcp_list.txt").fill(exported);
  await page.getByRole("button", { name: "Validate and continue" }).click();
  await page.waitForTimeout(3000);
  await page.screenshot({ path: `${shotDir}/after_submit.png` });
  console.log("exported path:", exported);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
