// Open a finished job in the real renderer's 3D viewer and capture what it reports.
const { chromium } = require("playwright");
const [jobId, shotPath] = process.argv.slice(2);
(async () => {
  const browser = await chromium.launch({ args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
  const page = await browser.newPage({ viewport: { width: 1600, height: 1000 }, deviceScaleFactor: 1 });
  page.on("pageerror", (e) => console.log("pageerror", e.message));
  await page.addInitScript(() => {
    const env = { apiBase: "http://127.0.0.1:8765", apiToken: "qual", version: "qual", isPackaged: false };
    window.dt = { env: () => Promise.resolve(env), envSync: () => env };
  });
  await page.goto(`http://127.0.0.1:5173/#/viewer/${jobId}`);
  await page.waitForFunction(() => !/Loading…/.test(document.body.innerText), null, { timeout: 120000 }).catch(() => {});
  await page.waitForTimeout(5000);
  await page.screenshot({ path: shotPath });
  console.log((await page.locator("body").innerText()).replace(/\n+/g, " | "));
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
