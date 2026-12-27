/**
 * Appearance state shape (0d decision 4 — the contract 0b's
 * `AppSettings.appearance` group will adopt when a settings API exists).
 *
 * Persistence is localStorage (`tutor.appearance.v1`) until 5d. The shape is
 * not re-litigate-able without a design doc; migration rule when the API
 * lands: DB wins when the group is set, seed from localStorage when empty.
 */

export type ThemePreference = 'system' | 'light' | 'dark';

export interface Appearance {
  theme: ThemePreference;
  /** Root font-size scale; clamped to 0.75–1.5 (decision 4). */
  fontScale: number;
  reducedMotion: boolean;
}

export const STORAGE_KEY = 'tutor.appearance.v1';

export const MIN_FONT_SCALE = 0.75;
export const MAX_FONT_SCALE = 1.5;

export const DEFAULT_APPEARANCE: Appearance = {
  theme: 'system',
  fontScale: 1.0,
  reducedMotion: false,
};

export function clampFontScale(scale: number): number {
  if (!Number.isFinite(scale)) return DEFAULT_APPEARANCE.fontScale;
  return Math.min(MAX_FONT_SCALE, Math.max(MIN_FONT_SCALE, scale));
}

/**
 * Parse + validate persisted state: missing or corrupt → clean defaults
 * (T-0d-5); per-field validation so one bad field cannot corrupt the rest;
 * out-of-range fontScale is clamped, not rejected.
 */
export function parseAppearance(raw: string | null): Appearance {
  if (raw === null) return { ...DEFAULT_APPEARANCE };
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return { ...DEFAULT_APPEARANCE };
  }
  if (typeof parsed !== 'object' || parsed === null) return { ...DEFAULT_APPEARANCE };
  const record = parsed as Record<string, unknown>;
  const { theme, fontScale, reducedMotion } = record;
  return {
    theme:
      theme === 'system' || theme === 'light' || theme === 'dark'
        ? theme
        : DEFAULT_APPEARANCE.theme,
    fontScale:
      typeof fontScale === 'number' ? clampFontScale(fontScale) : DEFAULT_APPEARANCE.fontScale,
    reducedMotion:
      typeof reducedMotion === 'boolean' ? reducedMotion : DEFAULT_APPEARANCE.reducedMotion,
  };
}

export function serializeAppearance(appearance: Appearance): string {
  return JSON.stringify(appearance);
}
