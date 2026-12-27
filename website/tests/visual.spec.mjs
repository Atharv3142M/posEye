// Full-page visual baselines for every public page at desktop and phone widths.
// WebGL canvases and the live GitHub release panel are masked because they change between runs.
import { test, expect } from '@playwright/test';

const routes = [
  { name: 'home', path: '' },
  { name: 'pipeline', path: 'pipeline/' },
  { name: 'viewer', path: 'viewer/' },
  { name: 'architecture', path: 'architecture/' },
  { name: 'docs', path: 'docs/' },
  { name: 'download', path: 'download/' },
  { name: 'contact', path: 'contact/' },
];

for (const route of routes) {
  test(`${route.name} matches its baseline`, async ({ page }) => {
    // Answer GitHub API calls with a fixed failure so the download page always shows its static fallback.
    await page.route('https://api.github.com/**', (r) => r.fulfill({ status: 503, contentType: 'application/json', body: '{}' }));
    await page.goto(route.path, { waitUntil: 'load' });
    await page.evaluate(() => document.fonts.ready);
    // Scroll once so lazy images load, then return to the top.
    await page.evaluate(async () => {
      for (let y = 0; y < document.body.scrollHeight; y += 600) {
        window.scrollTo(0, y);
        await new Promise((r) => setTimeout(r, 40));
      }
      window.scrollTo(0, 0);
    });
    await page.waitForTimeout(300);
    const mask = [page.locator('canvas'), page.locator('#latest-release-panel')];
    await expect(page).toHaveScreenshot(`${route.name}.png`, { fullPage: true, mask });
  });
}

test('404 page matches its baseline', async ({ page }) => {
  await page.goto('404.html', { waitUntil: 'load' });
  await page.evaluate(() => document.fonts.ready);
  await expect(page).toHaveScreenshot('404.png', { fullPage: true });
});
