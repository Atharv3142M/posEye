// Visual regression and smoke tests. Development only: nothing here is part of the shipped site.
// Run with `npm run test:visual` (baselines in tests/visual.spec.mjs-snapshots/).
// Set PLAYWRIGHT_CHROMIUM to a Chromium binary if the bundled download is not installed.
import { defineConfig, devices } from '@playwright/test';

const port = 4173;

export default defineConfig({
  testDir: 'tests',
  testMatch: /.*\.spec\.mjs/,
  workers: 2,
  timeout: 120000,
  retries: 1, // WebGL pages can time out under load on integrated graphics; one retry keeps the run honest without hiding a real failure.
  reporter: [['list']],
  use: {
    baseURL: `http://localhost:${port}/posEye/`,
    colorScheme: 'light',
    reducedMotion: 'reduce',
    launchOptions: process.env.PLAYWRIGHT_CHROMIUM
      ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM, args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] }
      : { args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] },
  },
  expect: {
    timeout: 30000,
    toHaveScreenshot: { maxDiffPixelRatio: 0.01, animations: 'disabled' },
  },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } } },
    { name: 'phone', use: { ...devices['Desktop Chrome'], viewport: { width: 390, height: 844 } } },
  ],
  webServer: {
    command: `npx vite preview --port ${port} --strictPort`,
    url: `http://localhost:${port}/posEye/`,
    reuseExistingServer: true,
    timeout: 60000,
  },
});
