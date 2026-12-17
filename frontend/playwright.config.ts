import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './tests',
  fullyParallel: true,
  workers: process.env.CI ? 2 : 2,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  reporter: [['list'], ['html', { open: 'never' }]],
  expect: { toHaveScreenshot: { animations: 'disabled', maxDiffPixelRatio: 0.001 } },
  use: { baseURL: 'http://127.0.0.1:8779', browserName: 'chromium', locale: 'en-US',
    timezoneId: 'UTC', colorScheme: 'light', reducedMotion: 'reduce', trace: 'retain-on-failure' },
  webServer: { command: 'python3 tests/serve.py', url: 'http://127.0.0.1:8779', reuseExistingServer: false },
});
