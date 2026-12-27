/**
 * Appearance context + hook (0d decision 11: appearance is React context —
 * client-only UI state; server state is TanStack Query only).
 *
 * Kept out of AppearanceProvider.tsx so that file exports a component only
 * (react-refresh/only-export-components).
 */

import { createContext, useContext } from 'react';

import type { Appearance, ThemePreference } from './appearance';

export interface AppearanceApi {
  appearance: Appearance;
  setTheme: (theme: ThemePreference) => void;
  setFontScale: (scale: number) => void;
  setReducedMotion: (reduced: boolean) => void;
}

export const AppearanceContext = createContext<AppearanceApi | null>(null);

export function useAppearance(): AppearanceApi {
  const context = useContext(AppearanceContext);
  if (context === null) {
    throw new Error('useAppearance must be used within an AppearanceProvider');
  }
  return context;
}
