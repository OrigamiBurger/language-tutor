/**
 * E-1f-2 (slice 1f): the 1f kill-and-reopen exit check — SIGKILL the
 * backend mid-turn, restart it, reopen the app: transcript intact up to
 * the last completed turn, the in-flight turn absent (0f decision 4 —
 * the documented no-resume loss, asserted honestly), the composer usable,
 * and a resend succeeding. Proves the G-6/HIST-4/REL-1/S5/E2E-6 chat
 * legs through a real kill through the UI.
 */

import { expect, test } from '@playwright/test';

import {
  BACKEND_BASE,
  FAST_KNOBS,
  SLOW_KNOBS,
  killPid,
  spawnBackend,
  stubControl,
  waitForUrl,
} from './helpers';

test('kill mid-turn, restart, transcript intact, resend works', async ({ page, request }) => {
  // Deterministic setup: a fresh session through the API.
  const created = await request.post(`${BACKEND_BASE}/api/sessions`, { data: {} });
  expect(created.ok()).toBeTruthy();
  const { id } = (await created.json()) as { id: number };

  // One completed turn first (fast mode — the deterministic reply).
  await stubControl(FAST_KNOBS);
  await page.goto(`/chat/${id}`);
  const composer = page.getByRole('textbox', { name: /message/i });
  await composer.fill('first turn');
  await composer.press('Enter');
  await expect(page.getByTestId('transcript')).toContainText('stub reply text', {
    timeout: 15_000,
  });

  // Mid-turn kill: send in slow mode, wait for streaming, SIGKILL the
  // backend (the stub's slow-delta mode makes the window by design, not
  // by wall-clock luck).
  await stubControl(SLOW_KNOBS);
  await composer.fill('crash turn');
  await composer.press('Enter');
  await expect(page.getByTestId('stop-button')).toBeVisible({ timeout: 10_000 });
  killPid('backend', 'SIGKILL');

  // Restart with the same env; wait for health before asserting.
  spawnBackend();
  await waitForUrl(`${BACKEND_BASE}/api/health`);

  // Reopen: committed turns intact, the in-flight turn absent (no resume).
  await page.goto(`/chat/${id}`);
  await expect(page.getByTestId('transcript')).toContainText('stub reply text');
  // The user row committed pre-first-byte (1b decision 2)…
  await expect(page.getByTestId('transcript')).toContainText('crash turn');
  // …but nothing half-written: no partial assistant, no stopped label.
  await expect(page.getByTestId('transcript')).not.toContainText('slow stream text');
  await expect(page.getByTestId('stopped-chip')).toHaveCount(0);

  // The composer is usable and a resend succeeds and completes. Slow mode
  // keeps the turn observable end to end — fast mode finishes in
  // milliseconds and a stop-button assertion would race it: streaming
  // starts, completes on its own, no error stands.
  await stubControl(SLOW_KNOBS);
  await composer.fill('resend');
  await composer.press('Enter');
  await expect(page.getByTestId('stop-button')).toBeVisible({ timeout: 10_000 });
  await expect(page.getByTestId('stop-button')).toBeHidden({ timeout: 20_000 });
  await expect(page.getByTestId('transcript')).toContainText('resend');
  await expect(page.getByTestId('error-banner')).toHaveCount(0);
});
