// Browser smoke test for the built or previewed site.
// Usage: node tests/smoke.mjs http://localhost:4173/posEye/
// Needs a browser Playwright can launch: BROWSER picks chromium, firefox or webkit; PLAYWRIGHT_CHROMIUM names a Chromium binary.
// It does not change the site.
import { readFileSync } from 'node:fs';
import * as playwright from 'playwright';

const release = JSON.parse(readFileSync(new URL('../src/release.json', import.meta.url)));
const engine = process.env.BROWSER || 'chromium';

const base = (process.argv[2] || 'http://localhost:4173/posEye/').replace(/\/?$/, '/');
const routes = ['', 'pipeline/', 'viewer/', 'architecture/', 'docs/', 'faq/', 'download/', 'contact/'];
const widths = [320, 390, 768, 1024, 1440, 1920];
const failures = [];

const browser = await playwright[engine].launch(engine === 'chromium' ? {
  executablePath: process.env.PLAYWRIGHT_CHROMIUM || undefined,
  args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
} : {});
const check = (ok, message) => { if (!ok) failures.push(message); };

const links = new Set();
const anchors = [];

await Promise.all(routes.map(async (route) => {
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
      unlabelled: [...document.images].filter((i) => !i.hasAttribute('alt')).length,
      placeholder: document.body.innerText.includes('{{'),
      links: [...document.querySelectorAll('a[href]')].map((a) => a.href),
      media: [...document.querySelectorAll('[srcset], img[src], source[src], link[imagesrcset]')].flatMap((e) =>
        (e.srcset || e.imageSrcset || e.getAttribute('src') || '').split(',').map((x) => x.trim().split(' ')[0]).filter(Boolean).map((x) => new URL(x, document.baseURI).href)),
      overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    }));
    if (!meta.lang) failures.push(`${label}: no lang attribute`);
    if (!meta.title) failures.push(`${label}: empty title`);
    if (meta.h1 !== 1) failures.push(`${label}: ${meta.h1} h1 elements`);
    if (!meta.skip) failures.push(`${label}: no skip link`);
    if (!meta.canonical) failures.push(`${label}: no canonical link`);
    check(!meta.unlabelled, `${label}: ${meta.unlabelled} images without alt`);
    check(!meta.placeholder, `${label}: unfilled release text`);
    for (const url of [...meta.links, ...meta.media]) {
      if (!url.startsWith(base)) continue;
      links.add(url.split('#')[0]);
      if (/#./.test(url)) anchors.push(url);
    }
    if (meta.overflow > 1) failures.push(`${label}: horizontal overflow ${meta.overflow}px`);

    // The GitHub release call and the 3D viewer may fail offline. Those are expected, so ignore them.
    const real = errors.filter((e) => !/api\.github\.com|WebGL|GLB|models\/|net::ERR/.test(e));
    for (const e of real) failures.push(`${label}: ${e}`);
    await page.close();
  }
}));

// Every internal link, picture and video exists, and every #target is on its page. Vite preview answers unknown paths with the home page.
await Promise.all([...links].map(async (url) => {
  const res = await fetch(url, { method: 'HEAD' });
  const isPage = url.endsWith('/') || url.endsWith('.html');
  check(res.ok && (isPage || !/html/.test(res.headers.get('content-type') || '')), `missing file: ${url}`);
}));
for (const url of new Set(anchors)) {
  const html = await (await fetch(url.split('#')[0])).text();
  check(html.includes(`id="${url.split('#')[1]}"`), `missing anchor: ${url}`);
}

// Home: the video costs nothing until it is played, the slider follows the keyboard, the full film brings its captions.
{
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const videos = [];
  page.on('request', (r) => { if (r.url().includes('/video/')) videos.push(r.url()); });
  await page.goto(base, { waitUntil: 'networkidle' });
  check(videos.length === 0, `home: video requested before play: ${videos}`);
  check(await page.$eval('#film-player', (v) => v.controls && !v.autoplay && v.preload === 'none'), 'home: film player settings');

  await page.focus('#compare-slider input');
  await page.keyboard.press('Home');
  check(await page.$eval('#compare-slider', (e) => e.style.getPropertyValue('--cut')) === '0%', 'home: slider does not follow the keyboard');

  await page.click('#film-full');
  await page.waitForFunction(() => document.querySelector('#film-player').textTracks[0]?.cues?.length > 0, null, { timeout: 15000 })
    .catch(() => failures.push('home: full film has no captions'));
  // Playwright's own Chromium has no H.264, so playback is checked only where the browser can decode it.
  if (await page.$eval('#film-player', (v) => v.canPlayType('video/mp4; codecs="avc1.640028, mp4a.40.2"') !== '')) {
    await page.waitForFunction(() => document.querySelector('#film-player').currentTime > 0, null, { timeout: 20000 })
      .catch(() => failures.push('home: full film does not play'));
  } else console.log('note: this browser cannot decode H.264, playback not checked');
  await page.close();
}

// Blocked video and model: both say so in words. The model can be retried.
{
  const page = await browser.newPage();
  await page.route(/\.(mp4|glb)$/, (r) => r.abort());
  await page.goto(base);
  await page.click('#film-full');
  await page.waitForFunction(() => document.querySelector('#film-status').textContent.includes('could not be loaded'), null, { timeout: 10000 })
    .catch(() => failures.push('home: no message when the video is blocked'));
  await page.goto(`${base}viewer/`);
  await page.waitForSelector('.webgl-fallback button', { timeout: 20000 }).catch(() => failures.push('viewer: no retry when the model is blocked'));
  await page.unroute(/\.(mp4|glb)$/);
  await page.click('.webgl-fallback button').catch(() => {});
  await page.waitForFunction(() => document.querySelector('#stat-tris').textContent === '211,870' && !document.querySelector('.webgl-fallback'), null, { timeout: 40000 })
    .catch(() => failures.push('viewer: retry does not load the model'));
  await page.close();
}

// Download: the page shows the stable release, not a newer pre-release, and moves on when a newer stable one appears.
for (const [name, releases, expected] of [
  ['offline', null, release.installer],
  ['pre-release first', [['v9.1.0-beta.1', true], ['v9.0.0', false]], 'posEye.Setup.9.0.0.exe'],
]) {
  const page = await browser.newPage();
  await page.route('https://api.github.com/**', (r) => (releases ? r.fulfill({ json: releases.map(([tag, prerelease]) => ({
    tag_name: tag, prerelease, draft: false, published_at: '2030-01-02T00:00:00Z', html_url: 'https://github.com/', body: '<img src=x onerror=alert(1)> [Notes](NOTES.md)',
    assets: [{ name: `posEye.Setup.${tag.slice(1)}.exe`, size: 1048576, digest: 'sha256:abc', browser_download_url: `https://github.com/${tag}` }],
  })) }) : r.abort()));
  await page.goto(`${base}download/`, { waitUntil: 'networkidle' });
  check((await page.textContent('#btn-download-exe')).includes(expected), `download (${name}): wrong installer`);
  check((await page.textContent('#verify-cmd')).includes(expected), `download (${name}): wrong file in the check command`);
  check(await page.locator('#release-notes-content img').count() === 0, `download (${name}): release notes are not escaped`);
  await page.close();
}

// No JavaScript: the content is still there.
{
  const context = await browser.newContext({ javaScriptEnabled: false });
  const page = await context.newPage();
  await page.goto(base);
  check(await page.locator('.compare-b img').isVisible(), 'home without JavaScript: comparison picture hidden');
  await page.goto(`${base}docs/`);
  check(await page.locator('.faq-item').count() >= 8, 'faq without JavaScript: no questions');
  await context.close();
}

// Theme choice survives navigation; the menu opens on a phone.
{
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, colorScheme: 'light' });
  const page = await context.newPage();
  await page.goto(base);
  await page.click('.theme-toggle');
  await page.goto(`${base}docs/`);
  check(await page.getAttribute('html', 'data-theme') === 'dark', 'theme is not remembered');
  await page.click('.menu-btn');
  check(await page.locator('.navlinks a').first().isVisible(), 'menu does not open');
  await context.close();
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
console.log(`PASS (${engine}) ${routes.length} routes x ${widths.length} widths, plus 404.html`);
