/**
 * T-0e-9 — the chip's six states from the seeded `model.status` query,
 * testid preserved (T-0d-9 stays green), click navigates to /settings,
 * tooltip names the model (decisions 4/10).
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import { queryClient } from '../api/queryClient';
import { renderApp } from '../test-utils';
import type { ModelStatus } from '../settings/ModelConnectionPanel';

function seedStatus(status: Partial<ModelStatus> | null): void {
  if (status === null) return; // leave the query empty → fallback copy
  queryClient.setQueryData(['model', 'status'], status);
}

beforeEach(() => {
  queryClient.clear();
});

describe('ModelStatusChip', () => {
  it('test_chip_states_and_navigation', async () => {
    const cases: Array<[Partial<ModelStatus> | null, RegExp]> = [
      [null, /model: not configured/i], // no data yet (loading/error) → 0d's copy
      [{ configured: false, status: 'unknown' }, /model: not configured/i],
      [
        {
          configured: true,
          status: 'ok',
          model: 'llama3.1:8b',
          model_present: true,
          latency_ms: 12,
        },
        /model: connected/i,
      ],
    ];
    for (const [status, pattern] of cases) {
      queryClient.clear();
      seedStatus(status);
      const { unmount } = await renderApp('/');
      expect(screen.getByTestId('model-status')).toHaveTextContent(pattern);
      unmount();
    }

    // The remaining states.
    const rest: Array<[ModelStatus, RegExp]> = [
      [
        { configured: true, status: 'ok', model: 'gone-model', model_present: false },
        /model: unavailable/i,
      ],
      [{ configured: true, status: 'unreachable', model: 'llama3.1:8b' }, /model: unreachable/i],
      [{ configured: true, status: 'auth_failed', model: 'llama3.1:8b' }, /model: auth failed/i],
      [{ configured: true, status: 'bad_response', model: 'llama3.1:8b' }, /model: bad response/i],
    ];
    for (const [status, pattern] of rest) {
      queryClient.clear();
      seedStatus(status);
      const { unmount } = await renderApp('/');
      expect(screen.getByTestId('model-status')).toHaveTextContent(pattern);
      unmount();
    }

    // Click navigates to /settings (G-9); the tooltip names the model.
    queryClient.clear();
    seedStatus({
      configured: true,
      status: 'ok',
      model: 'llama3.1:8b',
      model_present: true,
      latency_ms: 12,
    });
    const { router, unmount } = await renderApp('/');
    const chip = screen.getByTestId('model-status');
    const user = userEvent.setup();
    await user.hover(chip);
    expect(await screen.findByRole('tooltip')).toHaveTextContent('llama3.1:8b');
    await user.click(chip);
    await vi.waitFor(() => expect(router.state.location.pathname).toBe('/settings'));
    unmount();
  });
});
