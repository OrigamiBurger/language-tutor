/**
 * The streaming-hook state machine (1c decision 3 — settles the phase
 * decision "TanStack Query keys and the streaming hook's state machine"):
 * plain React state + 0f's `sseFetch`, stream outside Query, `sessions.detail`
 * invalidated once on any terminal. `idle → streaming → done | error |
 * stopped`; deltas append O(1) into the transient turn (PERF-1); the user
 * message is optimistic (decision 4 — the server commits the user row
 * pre-first-byte, 1b decision 2). SR announcements coalesce per 0f decision
 * 12 (≤ 1/1000 ms + exactly-one terminal flush). Unmount aborts (decision
 * 14); the committed user row stands, no assistant row (0f decision 4).
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';

import { ApiError, UNEXPECTED_RESPONSE_MESSAGE } from '../api/client';
import { queryKeys } from '../api/queryClient';
import { sseFetch, type StreamEvent } from '../api/sse';
import type { SessionDetail } from './types';

export type StreamState = 'idle' | 'streaming' | 'done' | 'error' | 'stopped';

/** The optimistic user text + the in-flight (or failed) partial. Kept while
 *  streaming; on done/stopped it clears once the detail refetch lands (the
 *  server rows take over); on error the partial stays as the failed-turn
 *  artifact (failure table) and the user text is dropped — the committed
 *  user row arrives with the refetch. */
export interface TransientTurn {
  userText: string;
  assistantText: string;
  stopped: boolean;
}

export interface UseSessionStreamResult {
  state: StreamState;
  error: ApiError | null;
  transient: TransientTurn | null;
  /** Coalesced SR-facing text (0f decision 12). */
  live: string;
  send(text: string): void;
  stop(): void;
  regenerate(userText?: string): void;
}

// Decision 12 (A11Y-4): the SR-facing text updates at most once per 1000 ms
// during streaming; the terminal state flushes exactly once (0f's pattern).
const ANNOUNCE_INTERVAL_MS = 1000;

export function useSessionStream(sessionId: string): UseSessionStreamResult {
  const queryClient = useQueryClient();
  const [state, setState] = useState<StreamState>('idle');
  const [error, setError] = useState<ApiError | null>(null);
  const [transient, setTransient] = useState<TransientTurn | null>(null);
  const [live, setLive] = useState('');

  const abortRef = useRef<AbortController | null>(null);
  const answerRef = useRef('');
  const userTextRef = useRef('');
  const lastAnnouncedRef = useRef(0);
  // Rapid Stop→Regenerate: each start() takes a run token; continuations
  // whose await spans a newer start() bail out (terminal-state-exactly-
  // once is 0f's contract; the hook reaches a terminal state once).
  const runRef = useRef(0);

  // Decision 14: unmount always aborts the in-flight fetch.
  useEffect(() => () => abortRef.current?.abort(), []);

  const flushLive = useCallback(() => {
    lastAnnouncedRef.current = Date.now();
    setLive(answerRef.current);
  }, []);

  const start = useCallback(
    async (path: string, body: unknown, userText: string) => {
      const run = ++runRef.current;
      abortRef.current?.abort(); // one in-flight stream per page (0f decision 6)
      const controller = new AbortController();
      abortRef.current = controller;
      answerRef.current = '';
      userTextRef.current = userText;
      lastAnnouncedRef.current = 0;
      setLive('');
      setError(null);
      setTransient({ userText, assistantText: '', stopped: false });
      setState('streaming');
      const onEvent = (event: StreamEvent) => {
        if (event.event !== 'delta') return;
        answerRef.current += event.data.text; // O(1) append (PERF-1)
        setTransient((prev) =>
          prev === null ? prev : { ...prev, assistantText: answerRef.current },
        );
        if (Date.now() - lastAnnouncedRef.current >= ANNOUNCE_INTERVAL_MS) flushLive();
      };
      const invalidate = () =>
        queryClient.invalidateQueries({ queryKey: queryKeys.sessions.detail({ sessionId }) });
      try {
        const result = await sseFetch(path, body, controller.signal, onEvent);
        if (runRef.current !== run) return; // a newer start owns the screen now
        if (result.stopped) {
          // Stop: the partial persists labeled server-side (1b); the stopped
          // state shows until the refetch lands, then the server rows take over.
          setTransient((prev) => (prev === null ? prev : { ...prev, stopped: true }));
          setState('stopped');
        } else {
          setState('done');
        }
        flushLive(); // final flush at the terminal state (decision 12)
        await invalidate();
        if (runRef.current !== run) return;
        if (result.stopped) {
          // 1f E2E finding (E-1f-1): the post-abort refetch can land
          // before the backend's abort-path write commits — the server
          // observes the disconnect a beat after the browser's FIN.
          // Handing over to the refetched rows at that instant drops the
          // labeled partial before the server row takes over (and nothing
          // refetches again), so wait — bounded, a failed write can't
          // wedge the UI — for the stopped row to be actually visible.
          const detailKey = queryKeys.sessions.detail({ sessionId });
          for (let attempt = 0; attempt < 20; attempt += 1) {
            const detail = queryClient.getQueryData<SessionDetail>(detailKey);
            const last = detail?.messages[detail.messages.length - 1];
            if (last !== undefined && last.role === 'assistant' && last.stopped) break;
            await new Promise((resolve) => setTimeout(resolve, 150));
            if (runRef.current !== run) return;
            await invalidate();
            if (runRef.current !== run) return;
          }
        }
        setTransient(null);
      } catch (caught) {
        const apiError =
          caught instanceof ApiError
            ? caught
            : new ApiError('unexpected_response', UNEXPECTED_RESPONSE_MESSAGE, null, {});
        if (runRef.current !== run) return;
        setError(apiError);
        setState('error');
        flushLive();
        // The committed user row arrives with the refetch; the partial stays
        // on screen as the failed-turn artifact (failure table).
        setTransient((prev) => (prev === null ? prev : { ...prev, userText: '', stopped: false }));
        await invalidate();
      }
    },
    [flushLive, queryClient, sessionId],
  );

  const send = useCallback(
    (text: string) => {
      if (state === 'streaming') return;
      void start(`/api/sessions/${sessionId}/messages`, { text }, text);
    },
    [sessionId, start, state],
  );

  const regenerate = useCallback(
    (userText?: string) => {
      if (state === 'streaming') return;
      const text = userText ?? userTextRef.current;
      void start(`/api/sessions/${sessionId}/regenerate`, {}, text);
    },
    [sessionId, start, state],
  );

  const stop = useCallback(() => {
    abortRef.current?.abort(); // sseFetch resolves { stopped: true } (0f contract)
  }, []);

  return { state, error, transient, live, send, stop, regenerate };
}
