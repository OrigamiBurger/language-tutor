/**
 * Playwright config (slice 1f decision 7/8): the E2E specs run under
 * `make e2e` only — `make check` stays fast and hermetic. Chromium is the
 * v1 harness browser (COMPAT-1's floor); one worker (the lifecycle is
 * global — parallel workers would fight over the same processes); traces
 * retain on failure and capture canned fixture text only (Security).
 */

import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  globalSetup: './e2e/globalSetup.ts',
  workers: 1,
  fullyParallel: false,
  retries: 0,
  reporter: 'list',
  timeout: 90_000,
  use: {
    baseURL: 'http://localhost:5173',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [{ name: 'chromium', use: { browserName: 'chromium' } }],
});
