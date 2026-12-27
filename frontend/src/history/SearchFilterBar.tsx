/**
 * Search + filter bar (slice 1e, HIST-1): the `q` input and the mode /
 * language selects. Controlled — HistoryPage owns the state and the 300 ms
 * debounce (decision: "Search debounced 300 ms; filters apply on change").
 * The selects only offer valid choices, so the server's 400 is unreachable
 * from the UI (1b decision 11's pattern; 1e's failure table).
 */

import { Box, MenuItem, TextField } from '@mui/material';

import { LANGUAGES, LANGUAGE_LABELS, MODES, MODE_LABELS } from '../chat/types';

export interface SearchFilterBarProps {
  q: string;
  mode: string;
  targetLanguage: string;
  onQInput(value: string): void;
  onMode(value: string): void;
  onTargetLanguage(value: string): void;
}

export function SearchFilterBar({
  q,
  mode,
  targetLanguage,
  onQInput,
  onMode,
  onTargetLanguage,
}: SearchFilterBarProps) {
  return (
    <Box
      data-testid="search-filter-bar"
      sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center' }}
    >
      <TextField
        label="Search sessions"
        value={q}
        onChange={(event) => onQInput(event.target.value)}
        data-testid="search-input"
        sx={{ minWidth: 260 }}
      />
      <TextField
        select
        label="Mode"
        value={mode}
        onChange={(event) => onMode(event.target.value)}
        data-testid="mode-filter"
        sx={{ minWidth: 150 }}
      >
        <MenuItem value="">All modes</MenuItem>
        {MODES.map((value) => (
          <MenuItem key={value} value={value}>
            {MODE_LABELS[value]}
          </MenuItem>
        ))}
      </TextField>
      <TextField
        select
        label="Language"
        value={targetLanguage}
        onChange={(event) => onTargetLanguage(event.target.value)}
        data-testid="language-filter"
        sx={{ minWidth: 180 }}
      >
        <MenuItem value="">All languages</MenuItem>
        {LANGUAGES.map((value) => (
          <MenuItem key={value} value={value}>
            {LANGUAGE_LABELS[value]}
          </MenuItem>
        ))}
      </TextField>
    </Box>
  );
}
