import { describe, expect, it, vi } from 'vitest';
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { renderApp } from '../test-utils';

const NAV_LABELS = [
  'Home',
  'Textbook',
  'History',
  'Progress',
  'Profile & Memory',
  'Settings',
] as const;

describe('navigation', () => {
  it('test_nav_keyboard_focus_and_current', async () => {
    const { router } = await renderApp('/');
    const user = userEvent.setup();
    // G-10 foundation: the nav landmark has an accessible name.
    expect(screen.getByRole('navigation', { name: 'Main navigation' })).toBeInTheDocument();
    // G-9 foundation: Tab reaches skip link → six nav items → theme toggle.
    await user.tab();
    expect(document.activeElement).toHaveTextContent('Skip to content');
    for (const label of NAV_LABELS) {
      await user.tab();
      expect(document.activeElement).toHaveTextContent(label);
    }
    await user.tab();
    const toggle = document.activeElement as HTMLElement;
    expect(toggle.getAttribute('aria-label')).toMatch(/^Theme: system/i);
    // Focus-visible styling on the MUI toggle under keyboard focus.
    expect(toggle).toHaveClass('Mui-focusVisible');
    // The active item carries aria-current="page".
    expect(screen.getByRole('link', { name: 'Home' })).toHaveAttribute('aria-current', 'page');
    // Enter on the skip link moves focus to <main>.
    screen.getByText('Skip to content').focus();
    await user.keyboard('{Enter}');
    expect(document.activeElement).toHaveAttribute('id', 'main-content');
    // Enter/Space activate the theme toggle.
    screen.getByRole('button', { name: /^theme: system/i }).focus();
    await user.keyboard('{Enter}');
    expect(storedTheme()).toMatchObject({ theme: 'light' });
    screen.getByRole('button', { name: /^theme: light/i }).focus();
    await user.keyboard(' ');
    expect(storedTheme()).toMatchObject({ theme: 'dark' });
    // Enter navigates; aria-current follows the route.
    screen.getByRole('link', { name: 'Textbook' }).focus();
    await user.keyboard('{Enter}');
    await vi.waitFor(() => expect(router.state.location.pathname).toBe('/books'));
    expect(screen.getByRole('link', { name: 'Textbook' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('link', { name: 'Home' })).not.toHaveAttribute('aria-current');
  });
});

function storedTheme(): unknown {
  const raw = localStorage.getItem('tutor.appearance.v1');
  return raw === null ? null : JSON.parse(raw);
}
