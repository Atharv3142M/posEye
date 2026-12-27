// Browser smoke test for the built or previewed site.
// Usage: node tests/smoke.mjs http://localhost:4173/posEye/
// Needs the Playwright package and a Chromium it can launch. It does not change the site.
import { chromium } from 'playwright';

const base = (process.argv[2] || 'http://localhost:4173/posEye/').replace(/\/?$/, '/');
const routes = ['', 'pipeline/', 'viewer/', 'architecture/', 'docs/', 'faq/', 'download/', 'contact/'];
const widths = [390, 1440];
const failures = [];

const browser = await chromium.launch({
  args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
});

for (const route of routes) {
  for (const width of widths) {
    const page = await browser.newPage({ viewport: { width, height: 900 } });
    const errors = [];
    page.on('pageerror', (e) => errors.push(`pageerror: ${e.message}`));
    page.on('console', (m) => {
      if (m.type() === 'error') errors.push(`console: ${m.text()}`);
    });
    const label = `${route || 'home'} @${width}`;
    const res = await page.goto(base + route, { waitUntil: 'load' });
    if (!res || res.status() !== 200) failures.push(`${label}: status ${res && res.status()}`);

    const meta = await page.evaluate(() => ({
      lang: document.documentElement.lang,
      title: document.title,
      h1: document.querySelectorAll('h1').length,
      skip: !!document.querySelector('.skip-link'),
      canonical: !!document.querySelector('link[rel="canonical"]'),
      overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    }));
    if (!meta.lang) failures.push(`${label}: no lang attribute`);
    if (!meta.title) failures.push(`${label}: empty title`);
    if (meta.h1 !== 1) failures.push(`${label}: ${meta.h1} h1 elements`);
    if (!meta.skip) failures.push(`${label}: no skip link`);
    if (!meta.canonical) failures.push(`${label}: no canonical link`);
    if (meta.overflow > 1) failures.push(`${label}: horizontal overflow ${meta.overflow}px`);

    // The GitHub release call and the 3D viewer may fail offline. Those are expected, so ignore them.
    const real = errors.filter((e) => !/api\.github\.com|WebGL|GLB|models\/|net::ERR/.test(e));
    for (const e of real) failures.push(`${label}: ${e}`);
    await page.close();
  }
}

// The 404 page is served by GitHub Pages for unknown paths. Vite preview does not do that, so load the file directly.
{
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const res = await page.goto(base + '404.html', { waitUntil: 'load' });
  if (!res || res.status() !== 200) failures.push(`404.html: status ${res && res.status()}`);
  const robots = await page.$eval('meta[name="robots"]', (m) => m.content).catch(() => '');
  if (!/noindex/.test(robots)) failures.push('404.html: missing noindex');
  await page.close();
}

await browser.close();

if (failures.length) {
  console.error(`FAIL ${failures.length} problem(s):`);
  for (const f of failures) console.error('  ' + f);
  process.exit(1);
}
console.log(`PASS ${routes.length} routes x ${widths.length} widths, plus 404.html`);
