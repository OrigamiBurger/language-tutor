/**
 * Suggested follow-up chips (1c decision 8 — CHAT-8 partial): a fixed preset
 * row above the composer. Click sends the text as a user message; dismiss
 * removes the chip for the page's lifetime (client state only — G-6 does not
 * cover chip dismissal). Model-generated suggestions are a later design
 * decision; presets are the least-invention reading of CHAT-8.
 */

import { useState } from 'react';
import { Box, Chip, Stack } from '@mui/material';

import { SUGGESTED_CHIPS } from './types';

export interface SuggestedChipsProps {
  onSend(text: string): void;
}

export function SuggestedChips({ onSend }: SuggestedChipsProps) {
  // Dismissal is page-lifetime client state (decision 8).
  const [dismissed, setDismissed] = useState<ReadonlySet<string>>(new Set());
  const visible = SUGGESTED_CHIPS.filter((chip) => !dismissed.has(chip));
  if (visible.length === 0) return null;
  return (
    <Box data-testid="suggested-chips" role="group" aria-label="Suggested follow-ups">
      <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap' }}>
        {visible.map((chip) => (
          <Chip
            key={chip}
            label={chip}
            onClick={() => onSend(chip)}
            onDelete={() => setDismissed((prev) => new Set(prev).add(chip))}
            deleteIcon={
              <span
                aria-label={`Dismiss suggestion: ${chip}`}
                style={{ fontSize: 0, lineHeight: 0 }}
              >
                ×
              </span>
            }
          />
        ))}
      </Stack>
    </Box>
  );
}
