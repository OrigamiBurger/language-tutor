/**
 * Transcript (1c decision 12): messages from the `sessions.detail` query
 * (non-superseded, seq order — 1b decision 8) + the transient streaming
 * turn (decision 3/4). User bubbles are plain text; assistant bubbles render
 * markdown (MessageBubble). The SR-facing announcement region follows 0f's
 * recorded decision-12 split: the visible transcript renders every delta
 * (G-3/PERF-2) while a separate visually hidden `aria-live="polite"` region
 * carries the coalesced text from `useSessionStream` (≤ 1 announcement/s +
 * terminal flush — 0f implementation record deviation 2, continued here).
 */

import { Box } from '@mui/material';

import { EmptyState } from '../app/EmptyState';
import { MessageBubble } from './MessageBubble';
import type { ChatMessage } from './types';
import type { TransientTurn } from './useSessionStream';

export interface TranscriptProps {
  messages: ChatMessage[];
  transient: TransientTurn | null;
  live: string;
  onSend(text: string): void;
  onOpenVersions(message: ChatMessage): void;
}

export function Transcript({ messages, transient, live, onSend, onOpenVersions }: TranscriptProps) {
  if (messages.length === 0 && transient === null) {
    return (
      <EmptyState
        title="No messages yet"
        hint="Ask your first question — the answer streams here."
      />
    );
  }
  return (
    <Box data-testid="transcript" sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
      {messages.map((message) => (
        <MessageBubble
          key={message.id}
          message={message}
          onSend={onSend}
          onOpenVersions={onOpenVersions}
        />
      ))}
      {transient !== null && (
        <Box sx={{ display: 'contents' }}>
          {transient.userText !== '' && (
            <MessageBubble
              key="transient-user"
              message={transientUser(transient)}
              onSend={onSend}
              onOpenVersions={onOpenVersions}
            />
          )}
          <MessageBubble
            key="transient-assistant"
            message={transientAssistant(transient)}
            onSend={onSend}
            onOpenVersions={onOpenVersions}
          />
        </Box>
      )}
      {/* Decision 12 (A11Y-4): the coalesced SR-facing region — visible
          transcript renders every delta; this region announces ≤ 1/s. */}
      <Box
        data-testid="transcript-live"
        aria-live="polite"
        sx={{
          position: 'absolute',
          width: 1,
          height: 1,
          overflow: 'hidden',
          clip: 'rect(0 0 0 0)',
          whiteSpace: 'nowrap',
          border: 0,
          margin: -1,
          padding: 0,
        }}
      >
        {live}
      </Box>
    </Box>
  );
}

// The transient turn is rendered through the same bubble as server rows so
// the stopped chip / empty-answer hint / markdown paths are identical.
function transientUser(transient: TransientTurn): ChatMessage {
  return {
    id: -1,
    seq: -1,
    role: 'user',
    text: transient.userText,
    origin: 'typed',
    stopped: false,
    revealed: false,
    superseded: false,
    created_at: '',
  };
}

function transientAssistant(transient: TransientTurn): ChatMessage {
  return {
    id: -2,
    seq: -2,
    role: 'assistant',
    text: transient.assistantText,
    origin: 'typed',
    stopped: transient.stopped,
    revealed: false,
    superseded: false,
    created_at: '',
    versions: [],
  };
}
