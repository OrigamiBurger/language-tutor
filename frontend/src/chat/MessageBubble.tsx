/**
 * One transcript bubble (1c decision 12): user messages render as plain
 * whitespace-preserving text; assistant messages render markdown (decision
 * 2). `stopped` → the "Stopped" chip with `data-state="stopped"` (0f's
 * pattern); `revealed` → a subtle marker (display-only; 1d writes the flag);
 * empty assistant text → the empty-answer hint, never blank silence (0f's
 * pattern; 1b T-1b-11's zero-delta done is valid). Non-empty `versions` →
 * the "Version history (n)" trigger (decision 5). Memoized on message id —
 * completed bubbles do not re-render while a later one streams (PERF-1).
 */

import { memo } from 'react';
import { Box, Button, Chip, Typography } from '@mui/material';

import { Markdown } from './Markdown';
import { MessageActions } from './MessageActions';
import type { ChatMessage } from './types';

export interface MessageBubbleProps {
  message: ChatMessage;
  onSend(text: string): void;
  onOpenVersions(message: ChatMessage): void;
}

function MessageBubbleInner({ message, onSend, onOpenVersions }: MessageBubbleProps) {
  const isUser = message.role === 'user';
  return (
    <Box
      data-testid="message"
      data-role={message.role}
      sx={{
        alignSelf: isUser ? 'flex-end' : 'flex-start',
        maxWidth: '85%',
        p: 1.5,
        borderRadius: 2,
        bgcolor: isUser ? 'action.hover' : 'background.paper',
        border: 1,
        borderColor: 'divider',
      }}
    >
      {isUser ? (
        <Typography sx={{ whiteSpace: 'pre-wrap' }}>{message.text}</Typography>
      ) : message.text === '' ? (
        <Typography data-testid="empty-answer" color="text.secondary">
          The model returned no content.
        </Typography>
      ) : (
        <Markdown>{message.text}</Markdown>
      )}
      {!isUser && (
        <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', mt: 0.5 }}>
          {message.stopped && (
            <Chip data-testid="stopped-chip" data-state="stopped" label="Stopped" size="small" />
          )}
          {message.revealed && (
            <Chip data-testid="revealed-marker" label="Revealed" size="small" variant="outlined" />
          )}
          {(message.versions?.length ?? 0) > 0 && (
            <Button
              size="small"
              data-testid="version-history"
              onClick={() => onOpenVersions(message)}
            >
              Version history ({message.versions?.length})
            </Button>
          )}
        </Box>
      )}
      {!isUser && message.text !== '' && <MessageActions text={message.text} onSend={onSend} />}
    </Box>
  );
}

export const MessageBubble = memo(MessageBubbleInner);
