/**
 * Recent sessions card (slice 1e, decision 8 — HIST-2 entry point): the
 * top 5 sessions by updated_at (NOT the API's pinned-first order — the
 * card is time-ordered by design), each row navigating to /chat/$id.
 * Zero sessions → one guidance line; no stats/streak/due-card elements
 * (3f/5c/3d own those). G-15: pending → skeleton, error → banner + retry.
 */

import { useQuery } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { Alert, Box, Button, Skeleton, Typography } from '@mui/material';

import { ApiError, apiFetch } from '../api/client';
import { queryKeys } from '../api/queryClient';
import type { SessionSummary } from '../chat/types';
import { relativeTime } from '../history/relativeTime';

/** Decision 8's bound: top 5, time-ordered, no stats. */
const CARD_SIZE = 5;

export function RecentSessionsCard() {
  // The unfiltered key shape (1e's design): Home's card shares the list
  // feature key without params — PATCH invalidations (prefix) cover it.
  const list = useQuery({
    queryKey: queryKeys.sessions.list(),
    queryFn: () => apiFetch<SessionSummary[]>('/api/sessions'),
  });

  return (
    <Box data-testid="recent-sessions" sx={{ display: 'grid', gap: 1 }}>
      <Typography component="h2" variant="h6">
        Recent sessions
      </Typography>
      {list.isPending && (
        <Box data-testid="recent-skeleton" sx={{ display: 'grid', gap: 0.5 }}>
          <Skeleton variant="rounded" height={32} />
          <Skeleton variant="rounded" height={32} />
        </Box>
      )}
      {list.isError && (
        <Box>
          <Alert severity="error" role="alert" data-testid="recent-error" sx={{ mb: 1 }}>
            {list.error instanceof ApiError
              ? `${list.error.message} (${list.error.code})`
              : 'Could not load recent sessions.'}
          </Alert>
          <Button onClick={() => void list.refetch()}>Retry</Button>
        </Box>
      )}
      {list.data !== undefined && list.data.length === 0 && (
        <Typography data-testid="recent-empty" color="text.secondary">
          No sessions yet — ask a question from Home.
        </Typography>
      )}
      {list.data !== undefined && list.data.length > 0 && (
        <Box
          component="ul"
          aria-label="Recent sessions"
          sx={{ listStyle: 'none', p: 0, m: 0, display: 'grid', gap: 0.5 }}
        >
          {[...list.data]
            .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
            .slice(0, CARD_SIZE)
            .map((session) => (
              <Box component="li" key={session.id}>
                <Link
                  to="/chat/$sessionId"
                  params={{ sessionId: String(session.id) }}
                  data-testid={`recent-row-${session.id}`}
                >
                  {session.title === '' ? 'Untitled session' : session.title} ·{' '}
                  {relativeTime(session.updated_at)}
                </Link>
              </Box>
            ))}
        </Box>
      )}
    </Box>
  );
}
