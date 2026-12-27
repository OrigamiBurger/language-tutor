/**
 * Recap pill (slice 1e, HIST-2 / decision 5): deterministic client-side —
 * last activity (relative), turn count, and the verbatim first 80 chars
 * (whitespace-collapsed) of the last assistant message; it cannot disagree
 * with the transcript by construction (the risk table's pin). Rendered
 * above the composer on mount with ≥ 1 message; dismissal is per-mount
 * client state; Continue focuses the composer. Zero messages → nothing
 * renders (1c's guidance state covers it).
 */

import { useState } from 'react';
import { Box, Button, Typography } from '@mui/material';

import { relativeTime } from '../history/relativeTime';
import type { SessionDetail } from './types';

export interface ResumePillProps {
  session: SessionDetail;
  onContinue(): void;
}

/** Decision 5's snippet bound. */
const SNIPPET_MAX = 80;

export function ResumePill({ session, onContinue }: ResumePillProps) {
  const [dismissed, setDismissed] = useState(false);
  if (dismissed || session.messages.length === 0) return null;
  const lastAssistant = [...session.messages]
    .reverse()
    .find((message) => message.role === 'assistant');
  const snippet =
    lastAssistant === undefined
      ? ''
      : lastAssistant.text.trim().replace(/\s+/g, ' ').slice(0, SNIPPET_MAX);
  return (
    <Box
      role="region"
      aria-label="Session recap"
      data-testid="resume-pill"
      sx={{
        display: 'flex',
        gap: 1,
        alignItems: 'center',
        flexWrap: 'wrap',
        p: 1,
        border: 1,
        borderColor: 'divider',
        borderRadius: 1,
      }}
    >
      <Typography variant="body2" data-testid="recap-text">
        Resumed · last activity {relativeTime(session.updated_at)} · {session.message_count} turns
      </Typography>
      {snippet !== '' && (
        <Typography
          variant="body2"
          color="text.secondary"
          sx={{ fontStyle: 'italic' }}
          data-testid="recap-snippet"
        >
          {snippet}
        </Typography>
      )}
      <Box sx={{ ml: 'auto', display: 'flex', gap: 1 }}>
        <Button size="small" onClick={onContinue} data-testid="continue-button">
          Continue
        </Button>
        <Button
          size="small"
          onClick={() => setDismissed(true)}
          aria-label="Dismiss recap"
          data-testid="dismiss-pill"
        >
          Dismiss
        </Button>
      </Box>
    </Box>
  );
}
