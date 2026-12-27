import { describe, expect, it } from 'vitest';
import { screen } from '@testing-library/react';
import { renderApp } from '../test-utils';

describe('app bar layout', () => {
  it('test_appbar_status_and_toggle_slots', async () => {
    await renderApp('/');
    // G-2 placement (decision 8): the status indicator lives in the AppBar
    // right slot, reading "Model: not configured" until 0e's live probe.
    expect(screen.getByTestId('model-status')).toHaveTextContent('Model: not configured');
    // ThemeToggle present with an accessible name.
    expect(screen.getByRole('button', { name: /^theme:/i })).toBeInTheDocument();
  });
});
