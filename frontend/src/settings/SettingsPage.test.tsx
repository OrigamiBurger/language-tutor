/**
 * T-0e-11 — the settings screen skeleton: the live model section plus one
 * guidance placeholder per remaining group; the route path is 0d's and is
 * unchanged (decision 9).
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';
import { screen } from '@testing-library/react';

import { renderApp } from '../test-utils';
import { queryClient } from '../api/queryClient';

const GROUP_TITLES = [
  'Voice settings',
  'Learning settings',
  'Textbook settings',
  'Appearance',
  'Data',
  'Privacy',
  'Diagnostics',
];

beforeEach(() => {
  queryClient.clear();
  // No backend in this test: the panel's queries fail closed (the screen
  // still renders its sections — failure-mode row "backend down").
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')));
});

describe('SettingsPage', () => {
  it('test_skeleton_sections', async () => {
    const { router } = await renderApp('/settings');
    // Path unchanged from 0d's route table.
    expect(router.state.location.pathname).toBe('/settings');

    // The live model section (this slice) + its panel. Exact level-1 match —
    // the placeholder headings ("Voice settings", …) also contain "settings".
    expect(screen.getByRole('heading', { level: 1, name: /^settings$/i })).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { level: 2, name: /model connection/i }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText(/base URL/i)).toBeInTheDocument();

    // One guidance placeholder per remaining group (G-15 partial).
    const placeholders = screen.getAllByTestId('empty-state');
    expect(placeholders).toHaveLength(GROUP_TITLES.length);
    for (const title of GROUP_TITLES) {
      expect(screen.getByText(title)).toBeInTheDocument();
    }
  });
});
