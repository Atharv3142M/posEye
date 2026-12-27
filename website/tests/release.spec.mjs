// The download page shows the build-time release snapshot, and updates only when GitHub has a newer one.
import { test, expect } from '@playwright/test';
import snapshot from '../src/data/release.json' with { type: 'json' };

const API = 'https://api.github.com/repos/Atharv3142M/posEye/releases?per_page=10';

function release(overrides) {
  return {
    draft: false,
    prerelease: false,
    tag_name: 'v1.0.0',
    name: 'posEye 1.0.0',
    published_at: '2027-01-15T10:00:00Z',
    html_url: 'https://github.com/Atharv3142M/posEye/releases/tag/v1.0.0',
    body: 'Notes for 1.0.0.',
    assets: [{ name: 'posEye.Setup.1.0.0.exe', size: 200000000, browser_download_url: 'https://github.com/Atharv3142M/posEye/releases/download/v1.0.0/posEye.Setup.1.0.0.exe' }],
    ...overrides,
  };
}

async function openWithApi(page, respond) {
  await page.route(API, respond);
  await page.goto('/posEye/download/', { waitUntil: 'load' });
  await page.waitForTimeout(1200);
}

test('shows the build-time snapshot when GitHub cannot be reached', async ({ page }) => {
  await openWithApi(page, (r) => r.fulfill({ status: 503, body: '' }));
  await expect(page.locator('#release-tag')).toHaveText(snapshot.tag_name);
  await expect(page.locator('#smartscreen-note')).toBeHidden();
});

test('keeps the snapshot when the newest release is the same one', async ({ page }) => {
  await openWithApi(page, (r) => r.fulfill({ json: [release({ tag_name: snapshot.tag_name, name: snapshot.name, published_at: snapshot.published_at, prerelease: snapshot.prerelease, assets: snapshot.assets, body: snapshot.body, html_url: snapshot.html_url })] }));
  await expect(page.locator('#release-tag')).toHaveText(snapshot.tag_name);
  await expect(page.locator('#smartscreen-note')).toBeHidden();
});

test('keeps the snapshot when GitHub only has an older release', async ({ page }) => {
  await openWithApi(page, (r) => r.fulfill({ json: [release({ tag_name: 'v0.0.9', name: 'posEye 0.0.9', published_at: '2026-01-01T00:00:00Z' })] }));
  await expect(page.locator('#release-tag')).toHaveText(snapshot.tag_name);
});

test('updates to a newer release, with the Smart App Control note for 1.0.0 and later', async ({ page }) => {
  await openWithApi(page, (r) => r.fulfill({ json: [release({})] }));
  await expect(page.locator('#release-tag')).toHaveText('v1.0.0');
  await expect(page.locator('#release-title')).toHaveText('posEye 1.0.0');
  await expect(page.locator('#btn-download-exe')).toHaveAttribute('href', /posEye\.Setup\.1\.0\.0\.exe$/);
  await expect(page.locator('#smartscreen-note')).toBeVisible();
});

test('drafts are ignored', async ({ page }) => {
  await openWithApi(page, (r) => r.fulfill({ json: [release({ draft: true })] }));
  await expect(page.locator('#release-tag')).toHaveText(snapshot.tag_name);
});
