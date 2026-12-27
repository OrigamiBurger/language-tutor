/**
 * One history row (slice 1e, HIST-1): title (neutral "Untitled session"
 * while ""), mode chip, language, tag chips, relative last activity, turn
 * count, and the "Pinned" indicator. The row is a listitem (the design's
 * a11y spec): focusable, click or Enter opens /chat/$sessionId. Actions
 * live in SessionRowActions and stop propagation; a failed PATCH banners
 * the ApiError message + code on the row (1e's failure table).
 */

import { Alert, Box, Chip, Typography } from '@mui/material';

import type { ApiError } from '../api/client';
import { MODE_LABELS, type SessionMode, type SessionSummary } from '../chat/types';
import { relativeTime } from './relativeTime';
import { SessionRowActions } from './SessionRowActions';

export interface SessionRowProps {
  session: SessionSummary;
  onOpen(sessionId: number): void;
  onPatch(fields: Record<string, unknown>): void;
  error: ApiError | null;
}

export function SessionRow({ session, onOpen, onPatch, error }: SessionRowProps) {
  return (
    <Box
      component="li"
      data-testid={`session-row-${session.id}`}
      tabIndex={0}
      onClick={() => onOpen(session.id)}
      onKeyDown={(event) => {
        if (event.key === 'Enter') onOpen(session.id);
      }}
      sx={{
        display: 'grid',
        gap: 0.5,
        p: 1.5,
        border: 1,
        borderColor: 'divider',
        borderRadius: 1,
        cursor: 'pointer',
      }}
    >
      <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
        <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>
          {session.title === '' ? 'Untitled session' : session.title}
        </Typography>
        {session.pinned && (
          <Chip size="small" label="Pinned" data-testid={`pinned-${session.id}`} />
        )}
        <Chip
          size="small"
          variant="outlined"
          label={MODE_LABELS[session.mode as SessionMode] ?? session.mode}
        />
        <Chip size="small" variant="outlined" label={session.target_language} />
        {session.tags.map((tag) => (
          <Chip key={tag} size="small" label={tag} />
        ))}
        <Typography variant="body2" color="text.secondary">
          {relativeTime(session.updated_at)} · {session.message_count} turns
        </Typography>
        <Box sx={{ ml: 'auto' }}>
          <SessionRowActions session={session} onPatch={onPatch} />
        </Box>
      </Box>
      {error !== null && (
        <Alert severity="error" role="alert" data-testid={`row-error-${session.id}`}>
          {error.message} ({error.code})
        </Alert>
      )}
    </Box>
  );
}
