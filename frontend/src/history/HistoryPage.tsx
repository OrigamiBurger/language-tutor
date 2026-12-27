/**
 * History screen (slice 1e — `/history`, 0d's path swapped by 1e): the
 * SearchFilterBar (300 ms-debounced q + mode/language selects) over the
 * session list (pinned-first from the API), per-row management actions,
 * and G-15's states: pending → skeleton, error → banner + retry, zero
 * sessions → guidance, no matches → distinct no-results line + clear.
 * Row actions PATCH and invalidate `sessions.list` + `sessions.detail` on
 * success (decision 2); failures banner the ApiError message + code on the
 * row. No delete control exists (5e owns it).
 */

import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useNavigate } from '@tanstack/react-router';
import { Alert, Box, Button, Skeleton, Typography } from '@mui/material';

import { ApiError, apiFetch } from '../api/client';
import { queryKeys } from '../api/queryClient';
import { EmptyState } from '../app/EmptyState';
import type { SessionSummary } from '../chat/types';
import { SearchFilterBar } from './SearchFilterBar';
import { SessionRow } from './SessionRow';

/** Non-empty params only — the server treats empty as no filter (decision
 *  10), and the key/URL stay stable across no-op changes. */
function listUrl(q: string, mode: string, targetLanguage: string): string {
  const params = new URLSearchParams();
  if (q !== '') params.set('q', q);
  if (mode !== '') params.set('mode', mode);
  if (targetLanguage !== '') params.set('target_language', targetLanguage);
  const query = params.toString();
  return query === '' ? '/api/sessions' : `/api/sessions?${query}`;
}

export function HistoryPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [qInput, setQInput] = useState('');
  const [q, setQ] = useState('');
  const [mode, setMode] = useState('');
  const [targetLanguage, setTargetLanguage] = useState('');

  // Decision: search debounced 300 ms; filters apply on change.
  useEffect(() => {
    const timer = setTimeout(() => setQ(qInput), 300);
    return () => clearTimeout(timer);
  }, [qInput]);

  const list = useQuery({
    queryKey: queryKeys.sessions.list({ q, mode, target_language: targetLanguage }),
    queryFn: () => apiFetch<SessionSummary[]>(listUrl(q, mode, targetLanguage)),
  });

  const patch = useMutation({
    mutationFn: ({ id, fields }: { id: number; fields: Record<string, unknown> }) =>
      apiFetch<SessionSummary>(`/api/sessions/${id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(fields),
      }),
    onSuccess: (_data, { id }) => {
      // The prefix key covers every list variant (this screen's filtered
      // keys and Home's unfiltered card) + the patched session's detail.
      void queryClient.invalidateQueries({ queryKey: queryKeys.sessions.list() });
      void queryClient.invalidateQueries({
        queryKey: queryKeys.sessions.detail({ sessionId: id }),
      });
    },
  });

  const filtered = q !== '' || mode !== '' || targetLanguage !== '';
  const sessions = list.data ?? [];

  return (
    <Box data-testid="history-page" sx={{ display: 'grid', gap: 2, maxWidth: 820 }}>
      <Typography component="h1" variant="h4">
        History
      </Typography>
      <SearchFilterBar
        q={qInput}
        mode={mode}
        targetLanguage={targetLanguage}
        onQInput={setQInput}
        onMode={setMode}
        onTargetLanguage={setTargetLanguage}
      />
      {list.isPending && (
        <Box data-testid="history-skeleton" sx={{ display: 'grid', gap: 1 }}>
          <Skeleton variant="rounded" height={72} />
          <Skeleton variant="rounded" height={72} />
        </Box>
      )}
      {list.isError && (
        <Box>
          <Alert severity="error" role="alert" data-testid="history-error" sx={{ mb: 1 }}>
            {list.error instanceof ApiError
              ? `${list.error.message} (${list.error.code})`
              : 'Could not load the session list.'}
          </Alert>
          <Button onClick={() => void list.refetch()}>Retry</Button>
        </Box>
      )}
      {list.data !== undefined &&
        sessions.length === 0 &&
        (filtered ? (
          <Box data-testid="no-results">
            <Typography>No sessions match.</Typography>
            <Button
              onClick={() => {
                setQInput('');
                setQ('');
                setMode('');
                setTargetLanguage('');
              }}
              data-testid="clear-search"
            >
              Clear search
            </Button>
          </Box>
        ) : (
          <EmptyState title="No sessions yet" hint="Ask a question from Home." />
        ))}
      {sessions.length > 0 && (
        <Box
          component="ul"
          aria-label="Sessions"
          sx={{ listStyle: 'none', p: 0, m: 0, display: 'grid', gap: 1 }}
        >
          {sessions.map((session) => (
            <SessionRow
              key={session.id}
              session={session}
              onOpen={(id) =>
                void navigate({ to: '/chat/$sessionId', params: { sessionId: String(id) } })
              }
              onPatch={(fields) => patch.mutate({ id: session.id, fields })}
              error={
                patch.isError &&
                patch.variables?.id === session.id &&
                patch.error instanceof ApiError
                  ? patch.error
                  : null
              }
            />
          ))}
        </Box>
      )}
    </Box>
  );
}
