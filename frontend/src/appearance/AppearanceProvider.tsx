/**
 * AppearanceProvider (0d decision 4/9/11): owns appearance state, persists it
 * to `tutor.appearance.v1`, and applies it to the DOM — resolved palette mode
 * via the MUI theme, fontScale via the root font-size, reducedMotion via the
 * `.tutor-reduced-motion` class layered over the OS media rule (A11Y-3:
 * toggle ON forces reduce, toggle OFF defers to the OS setting).
 *
 * Failure modes (slice doc): corrupt/missing storage → clean defaults;
 * setItem throws → caught, console warning, session continues in memory;
 * matchMedia unavailable → light fallback, listener optional-chained.
 */

import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { CssBaseline, ThemeProvider, createTheme } from '@mui/material';

import {
  STORAGE_KEY,
  clampFontScale,
  parseAppearance,
  serializeAppearance,
  type Appearance,
} from './appearance';
import { AppearanceContext, type AppearanceApi } from './useAppearance';

const DARK_QUERY = '(prefers-color-scheme: dark)';

function systemPrefersDark(): boolean {
  return window.matchMedia?.(DARK_QUERY)?.matches ?? false;
}

export function AppearanceProvider({ children }: { children: ReactNode }) {
  const [appearance, setAppearance] = useState<Appearance>(() =>
    parseAppearance(window.localStorage.getItem(STORAGE_KEY)),
  );
  const [systemDark, setSystemDark] = useState<boolean>(systemPrefersDark);

  // System-theme listener (decision 3): optional-chained — jsdom and older
  // environments may lack matchMedia entirely.
  useEffect(() => {
    const mql = window.matchMedia?.(DARK_QUERY);
    if (!mql) return;
    const onChange = (event: MediaQueryListEvent) => setSystemDark(event.matches);
    setSystemDark(mql.matches);
    mql.addEventListener?.('change', onChange);
    return () => mql.removeEventListener?.('change', onChange);
  }, []);

  // Persist + apply on every change. A storage failure degrades to memory
  // only (failure-mode row; T-0d-11) — never a crash.
  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_KEY, serializeAppearance(appearance));
    } catch (error) {
      console.warn('[tutor] appearance could not be persisted:', error);
    }
    document.documentElement.style.fontSize = `${appearance.fontScale * 100}%`;
    document.documentElement.classList.toggle('tutor-reduced-motion', appearance.reducedMotion);
  }, [appearance]);

  const api = useMemo<AppearanceApi>(
    () => ({
      appearance,
      setTheme: (theme) => setAppearance((prev) => ({ ...prev, theme })),
      setFontScale: (scale) =>
        setAppearance((prev) => ({ ...prev, fontScale: clampFontScale(scale) })),
      setReducedMotion: (reduced) => setAppearance((prev) => ({ ...prev, reducedMotion: reduced })),
    }),
    [appearance],
  );

  // Decision 3: one createTheme; system mode resolved manually.
  const resolvedMode =
    appearance.theme === 'system' ? (systemDark ? 'dark' : 'light') : appearance.theme;
  const theme = useMemo(() => createTheme({ palette: { mode: resolvedMode } }), [resolvedMode]);

  return (
    <AppearanceContext.Provider value={api}>
      <ThemeProvider theme={theme}>
        <CssBaseline />
        {children}
      </ThemeProvider>
    </AppearanceContext.Provider>
  );
}
