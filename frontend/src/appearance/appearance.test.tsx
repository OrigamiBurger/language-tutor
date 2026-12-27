import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useTheme } from '@mui/material';
import { ThemeToggle } from '../app/ThemeToggle';
import { mockMatchMedia } from '../test-utils';
import { STORAGE_KEY } from './appearance';
import { AppearanceProvider } from './AppearanceProvider';
import { useAppearance } from './useAppearance';

function ModeProbe() {
  const theme = useTheme();
  return <span data-testid="palette-mode">{theme.palette.mode}</span>;
}

function ScaleControls() {
  const { setFontScale, setReducedMotion } = useAppearance();
  return (
    <div>
      <button onClick={() => setFontScale(1.25)}>scale-125</button>
      <button onClick={() => setFontScale(0.5)}>scale-050</button>
      <button onClick={() => setFontScale(2)}>scale-200</button>
      <button onClick={() => setReducedMotion(true)}>motion-on</button>
      <button onClick={() => setReducedMotion(false)}>motion-off</button>
    </div>
  );
}

function renderAppearance() {
  return render(
    <AppearanceProvider>
      <ModeProbe />
      <ThemeToggle />
      <ScaleControls />
    </AppearanceProvider>,
  );
}

function storedTheme(): unknown {
  const raw = localStorage.getItem(STORAGE_KEY);
  return raw === null ? null : (JSON.parse(raw) as { theme: unknown }).theme;
}

describe('appearance', () => {
  it('test_theme_cycle_system_and_persistence', async () => {
    mockMatchMedia(false);
    const user = userEvent.setup();
    const first = renderAppearance();
    // Default is system; with the mocked OS light, system resolves to light.
    expect(screen.getByTestId('palette-mode')).toHaveTextContent('light');
    // Cycle: system → light → dark → system.
    await user.click(screen.getByRole('button', { name: /^theme: system/i }));
    expect(storedTheme()).toBe('light');
    expect(screen.getByTestId('palette-mode')).toHaveTextContent('light');
    await user.click(screen.getByRole('button', { name: /^theme: light/i }));
    expect(storedTheme()).toBe('dark');
    expect(screen.getByTestId('palette-mode')).toHaveTextContent('dark');
    await user.click(screen.getByRole('button', { name: /^theme: dark/i }));
    expect(storedTheme()).toBe('system');
    expect(screen.getByTestId('palette-mode')).toHaveTextContent('light');
    // Persists in tutor.appearance.v1 and is restored on remount.
    first.unmount();
    const second = renderAppearance();
    expect(storedTheme()).toBe('system');
    expect(screen.getByTestId('palette-mode')).toHaveTextContent('light');
    // System follows the mocked OS preference: dark OS → system resolves dark.
    second.unmount();
    localStorage.clear();
    mockMatchMedia(true);
    renderAppearance();
    expect(screen.getByTestId('palette-mode')).toHaveTextContent('dark');
  });

  it('test_font_scale_reduced_motion_and_corrupt_state', async () => {
    mockMatchMedia(false);
    const user = userEvent.setup();
    const first = renderAppearance();
    // Decision 9: fontScale → root font-size (decision 4: clamp 0.75–1.5).
    expect(document.documentElement.style.fontSize).toBe('100%');
    await user.click(screen.getByRole('button', { name: 'scale-125' }));
    expect(document.documentElement.style.fontSize).toBe('125%');
    await user.click(screen.getByRole('button', { name: 'scale-050' }));
    expect(document.documentElement.style.fontSize).toBe('75%');
    await user.click(screen.getByRole('button', { name: 'scale-200' }));
    expect(document.documentElement.style.fontSize).toBe('150%');
    // A11Y-3: ON forces the reduce class; OFF removes it (defers to the OS).
    await user.click(screen.getByRole('button', { name: 'motion-on' }));
    expect(document.documentElement.classList.contains('tutor-reduced-motion')).toBe(true);
    await user.click(screen.getByRole('button', { name: 'motion-off' }));
    expect(document.documentElement.classList.contains('tutor-reduced-motion')).toBe(false);
    first.unmount();
    // Corrupt storage → clean defaults, no crash (failure-mode row).
    localStorage.setItem(STORAGE_KEY, '{{{ not json');
    const second = renderAppearance();
    expect(document.documentElement.style.fontSize).toBe('100%');
    expect(screen.getByTestId('palette-mode')).toHaveTextContent('light');
    // Out-of-range stored fontScale is clamped on read; bad fields → defaults.
    second.unmount();
    localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({ theme: 'nonsense', fontScale: 99, reducedMotion: 'yes' }),
    );
    renderAppearance();
    expect(document.documentElement.style.fontSize).toBe('150%');
    expect(screen.getByTestId('palette-mode')).toHaveTextContent('light');
  });

  it('test_storage_write_failure_degrades', async () => {
    mockMatchMedia(false);
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
    const setItem = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('quota exceeded');
    });
    const user = userEvent.setup();
    renderAppearance();
    expect(screen.getByTestId('palette-mode')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'scale-125' }));
    // Applied in memory despite the failed write; console warning only.
    expect(document.documentElement.style.fontSize).toBe('125%');
    expect(warn).toHaveBeenCalled();
    setItem.mockRestore();
    warn.mockRestore();
  });
});
