import { IconButton, Tooltip } from '@mui/material';
import type { ThemePreference } from '../appearance/appearance';
import { useAppearance } from '../appearance/useAppearance';

/** Cycle order per slice doc decision 8 / G-11: light → dark → system. */
const NEXT_THEME: Record<ThemePreference, ThemePreference> = {
  light: 'dark',
  dark: 'system',
  system: 'light',
};

/** No icon library in 0a's closed dep set — text glyphs; the accessible name carries the state. */
const GLYPH: Record<ThemePreference, string> = {
  light: '☀',
  dark: '🌙',
  system: '🖥',
};

export function ThemeToggle() {
  const { appearance, setTheme } = useAppearance();
  const next = NEXT_THEME[appearance.theme];
  return (
    <Tooltip title={`Theme: ${appearance.theme} — activate for ${next}`}>
      <IconButton
        color="inherit"
        aria-label={`Theme: ${appearance.theme}. Activate to switch to ${next}.`}
        onClick={() => setTheme(next)}
      >
        <span aria-hidden="true">{GLYPH[appearance.theme]}</span>
      </IconButton>
    </Tooltip>
  );
}
