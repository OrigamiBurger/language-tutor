/**
 * Settings screen skeleton (slice 0e decision 9): the Model connection
 * section is live; every remaining settings group carries one honest
 * guidance placeholder (0d decision 14 copy) until its owning slice lands.
 * 5d completes this screen — it does not re-litigate the path or layout.
 */

import { Box, Typography } from '@mui/material';

import { PlaceholderScreen } from '../app/PlaceholderScreen';
import { ModelConnectionPanel } from './ModelConnectionPanel';

interface GroupPlaceholder {
  title: string;
  hint: string;
}

/** One placeholder per remaining group (5d/5e own these screens). */
const GROUP_PLACEHOLDERS: ReadonlyArray<GroupPlaceholder> = [
  { title: 'Voice settings', hint: 'Voice settings arrive with Phase 4.' },
  { title: 'Learning settings', hint: 'Learning settings arrive with Phase 3.' },
  { title: 'Textbook settings', hint: 'Textbook settings arrive with Phase 2.' },
  { title: 'Appearance', hint: 'Appearance settings arrive with Phase 5.' },
  { title: 'Data', hint: 'Export and delete arrive with Phase 5.' },
  { title: 'Privacy', hint: 'The privacy screen arrives with Phase 5.' },
  { title: 'Diagnostics', hint: 'Diagnostics arrive with Phase 5.' },
];

export function SettingsPage() {
  return (
    <Box sx={{ display: 'grid', gap: 3, maxWidth: 720 }}>
      <Typography component="h1" variant="h4">
        Settings
      </Typography>
      <Box component="section" aria-labelledby="model-connection-heading">
        <Typography id="model-connection-heading" component="h2" variant="h5" sx={{ mb: 1 }}>
          Model connection
        </Typography>
        <ModelConnectionPanel />
      </Box>
      {GROUP_PLACEHOLDERS.map((group) => (
        <PlaceholderScreen key={group.title} title={group.title} hint={group.hint} />
      ))}
    </Box>
  );
}
