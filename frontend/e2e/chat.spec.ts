/**
 * E-1f-1 (slice 1f): free chat works end to end — the globalSetup
 * lifecycle proven (app loads from the spawned frontend against the
 * stub-configured backend), create session → send → streamed reply
 * renders → Stop mid-answer keeps the partial labeled → History shows the
 * session. Phase-1 exit: "E2E free chat works".
 */

import { expect, test } from '@playwright/test';

import { FAST_KNOBS, SLOW_KNOBS, stubControl } from './helpers';

test('free chat works end to end', async ({ page }) => {
  // The app loads from the spawned frontend against the stub-configured
  // backend (the lifecycle's proof).
  await page.goto('/');
  await expect(page.getByTestId('ask-question')).toBeVisible();

  // Create session → send → the streamed reply renders in the transcript.
  await page.getByTestId('ask-question').click();
  await page.getByTestId('create-button').click();
  await page.waitForURL(/\/chat\/\d+/);
  const composer = page.getByRole('textbox', { name: /message/i });
  await composer.fill('hola');
  await composer.press('Enter');
  await expect(page.getByTestId('transcript')).toContainText('stub reply text', {
    timeout: 15_000,
  });

  // Stop mid-answer keeps the partial labeled (slow mode widens the window).
  await stubControl(SLOW_KNOBS);
  await composer.fill('otra');
  await composer.press('Enter');
  const stop = page.getByTestId('stop-button');
  await expect(stop).toBeVisible({ timeout: 10_000 });
  await stop.click();
  await expect(page.getByTestId('stopped-chip')).toBeVisible({ timeout: 10_000 });
  await stubControl(FAST_KNOBS);

  // History shows the session.
  await page.goto('/history');
  await expect(page.getByTestId('history-page')).toBeVisible();
  await expect(page.locator('[data-testid^="session-row-"]').first()).toBeVisible();
});
