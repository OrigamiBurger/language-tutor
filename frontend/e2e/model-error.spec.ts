/**
 * E-1f-3 (slice 1f): G-8's acceptance check end to end — "Stop the model
 * server and send a message: clear error, draft intact, retry succeeds
 * after restart." Kill the stub model server; send → specific error
 * banner (the code visible) with the composer draft intact; restart the
 * stub; Regenerate → succeeds.
 */

import { expect, test } from '@playwright/test';

import { BACKEND_BASE, STUB_BASE, killPid, spawnStub, waitForUrl } from './helpers';

test('stub death shows a specific error, the draft survives, retry succeeds', async ({
  page,
  request,
}) => {
  const created = await request.post(`${BACKEND_BASE}/api/sessions`, { data: {} });
  expect(created.ok()).toBeTruthy();
  const { id } = (await created.json()) as { id: number };
  await page.goto(`/chat/${id}`);

  // Kill the stub; send → the specific banner (code visible), draft intact.
  killPid('stub', 'SIGKILL');
  const composer = page.getByRole('textbox', { name: /message/i });
  await composer.fill('hola');
  await composer.press('Enter');
  const banner = page.getByTestId('error-banner');
  await expect(banner).toContainText('model_unreachable', { timeout: 30_000 });
  await expect(composer).toHaveValue('hola');

  // Restart the stub; Regenerate → succeeds (the errored turn wrote no
  // assistant row, so regenerate retries the user row — 1b decision 3).
  spawnStub();
  await waitForUrl(`${STUB_BASE}/v1/models`);
  await page.getByTestId('regenerate-button').click();
  await expect(page.getByTestId('transcript')).toContainText('stub reply text', {
    timeout: 15_000,
  });
  await expect(banner).toBeHidden();
});
