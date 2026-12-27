/**
 * Chat session screen (1c decision 1 — `/chat/$sessionId`): header (title —
 * neutral placeholder while `""`; "Learning session" chip when stance on;
 * depth select) → transcript → suggested chips → composer. Streams via
 * `useSessionStream` (decision 3); the depth PATCH invalidates
 * `sessions.detail` (decision 16) and is allowed mid-stream (shapes the
 * next turn only). Detail states per decision 13: pending → skeleton,
 * error → banner + retry, 404 → guidance + History link. G-6: the composer
 * draft is cleared on send and restored on a stream error. 1e decision 5
 * (resume): the transcript scrolls to the last message once per mount, and
 * the recap pill's Continue focuses the composer.
 */

import { useEffect, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useParams } from '@tanstack/react-router';
import { Alert, Box, Button, Chip, MenuItem, Skeleton, TextField, Typography } from '@mui/material';

import { ApiError, apiFetch } from '../api/client';
import { queryKeys } from '../api/queryClient';
import { EmptyState } from '../app/EmptyState';
import { Composer } from './Composer';
import { CondensationNotice } from './CondensationNotice';
import { ResumePill } from './ResumePill';
import { SuggestedChips } from './SuggestedChips';
import { Transcript } from './Transcript';
import { VersionDialog } from './VersionDialog';
import {
  DEPTH_LABELS,
  DEPTHS,
  type ChatMessage,
  type SessionDetail,
  type SessionDepth,
} from './types';
import { useSessionStream } from './useSessionStream';

/** Decision 13's conflict copy (another tab holds the session's stream). */
const CONFLICT_MESSAGE = 'A reply is already streaming in this session';

export function ChatSessionPage() {
  const queryClient = useQueryClient();
  // Code-based route without registered path-param types (1.171): the
  // unstrict hook reads `$sessionId` off the match.
  const { sessionId } = useParams({ strict: false });
  const detail = useQuery({
    queryKey: queryKeys.sessions.detail({ sessionId }),
    queryFn: () => apiFetch<SessionDetail>(`/api/sessions/${sessionId}`),
  });
  const stream = useSessionStream(sessionId);
  const [draft, setDraft] = useState('');
  const [versionMessage, setVersionMessage] = useState<ChatMessage | null>(null);
  const [depthError, setDepthError] = useState<ApiError | null>(null);
  // G-6 (decision 13): the sent text comes back to the composer on a stream
  // error — the draft is never lost on the error paths 1c owns.
  const restoreRef = useRef<string | null>(null);

  useEffect(() => {
    if (stream.state === 'error' && restoreRef.current !== null) {
      setDraft(restoreRef.current);
      restoreRef.current = null;
    }
  }, [stream.state]);

  // 1e decision 5 (resume): scroll the transcript to the last message once
  // per mount (hooks stay above the early returns); Continue focuses the
  // composer via the additive inputRef passthrough.
  const scrollRef = useRef<HTMLDivElement>(null);
  const composerRef = useRef<HTMLTextAreaElement>(null);
  const scrolledRef = useRef(false);
  const messageCount = detail.data?.messages.length ?? 0;

  useEffect(() => {
    if (scrolledRef.current || messageCount === 0 || scrollRef.current === null) return;
    scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    scrolledRef.current = true;
  }, [messageCount]);

  const sendFromComposer = (text: string) => {
    restoreRef.current = text;
    setDraft('');
    stream.send(text);
  };

  // Decision 6/16: the depth-only PATCH invalidates `sessions.detail`.
  const depthMutation = useMutation({
    mutationFn: (depth: SessionDepth) =>
      apiFetch<SessionDetail>(`/api/sessions/${sessionId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ depth }),
      }),
    onSuccess: () => {
      setDepthError(null);
      void queryClient.invalidateQueries({ queryKey: queryKeys.sessions.detail({ sessionId }) });
    },
    onError: (error: unknown) => {
      setDepthError(error instanceof ApiError ? error : null);
    },
  });

  const streaming = stream.state === 'streaming';
  const notFound = detail.error instanceof ApiError && detail.error.code === 'not_found';
  const bannerError = stream.error ?? depthError;

  if (detail.isPending) {
    return (
      <Box data-testid="chat-page">
        {bannerError !== null && <ErrorBanner error={bannerError} />}
        <Skeleton data-testid="detail-skeleton" variant="rounded" height={320} />
      </Box>
    );
  }

  if (detail.isError) {
    return (
      <Box data-testid="chat-page">
        {bannerError !== null && <ErrorBanner error={bannerError} />}
        {notFound ? (
          <EmptyState
            title="Session not found"
            hint="This session doesn't exist. Browsing history arrives with the history list — for now, head home."
            action={
              <Button component={Link} to="/history" variant="outlined">
                Go to History
              </Button>
            }
          />
        ) : (
          <Box>
            <Alert severity="error" role="alert" data-testid="detail-error" sx={{ mb: 2 }}>
              {detail.error instanceof ApiError
                ? detail.error.message
                : 'Could not load the session.'}
            </Alert>
            <Button onClick={() => void detail.refetch()}>Retry</Button>
          </Box>
        )}
      </Box>
    );
  }

  const session = detail.data;

  return (
    <Box
      data-testid="chat-page"
      sx={{ display: 'flex', flexDirection: 'column', gap: 2, height: '100%' }}
    >
      {bannerError !== null && <ErrorBanner error={bannerError} />}
      <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
        <Typography component="h1" variant="h5" sx={{ mr: 1 }}>
          {session.title === '' ? 'New session' : session.title}
        </Typography>
        {session.learning_stance && (
          <Chip data-testid="stance-chip" label="Learning session" size="small" />
        )}
        <Box sx={{ ml: 'auto' }}>
          <TextField
            select
            size="small"
            label="Depth"
            value={session.depth}
            onChange={(event) => depthMutation.mutate(event.target.value as SessionDepth)}
          >
            {DEPTHS.map((depth) => (
              <MenuItem key={depth} value={depth}>
                {DEPTH_LABELS[depth]}
              </MenuItem>
            ))}
          </TextField>
        </Box>
      </Box>
      <CondensationNotice session={session} />
      <Box ref={scrollRef} sx={{ flex: 1, overflowY: 'auto', minHeight: 0 }}>
        <Transcript
          messages={session.messages}
          transient={stream.transient}
          live={stream.live}
          onSend={stream.send}
          onOpenVersions={setVersionMessage}
        />
      </Box>
      <SuggestedChips onSend={stream.send} />
      <ResumePill session={session} onContinue={() => composerRef.current?.focus()} />
      <Composer
        value={draft}
        onChange={setDraft}
        onSend={sendFromComposer}
        streaming={streaming}
        onStop={stream.stop}
        regenerateEnabled={!streaming && (session.message_count > 0 || stream.transient !== null)}
        onRegenerate={() => stream.regenerate()}
        inputRef={composerRef}
      />
      <VersionDialog message={versionMessage} onClose={() => setVersionMessage(null)} />
    </Box>
  );
}

/** Decision 13's banner: message + code; the model_not_configured fix path
 *  links /settings (0e); conflict carries its specific copy. */
function ErrorBanner({ error }: { error: ApiError }) {
  return (
    <Alert severity="error" role="alert" data-testid="error-banner">
      {error.code === 'conflict' ? CONFLICT_MESSAGE : error.message} ({error.code})
      {error.code === 'model_not_configured' && (
        <Button component={Link} to="/settings" color="inherit" size="small" sx={{ ml: 1 }}>
          Configure the model
        </Button>
      )}
    </Alert>
  );
}
