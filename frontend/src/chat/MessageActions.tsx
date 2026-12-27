/**
 * Message actions (1c decision 7 — CHAT-7 partial): Copy, Explain simpler,
 * Go deeper on tutor (assistant) messages only. Copy writes the message to
 * the local clipboard (failure → an inline banner, no crash); the two
 * presets send their fixed learner-side template through the normal send
 * flow (the response behavior belongs to 1d's bundle). No audio/
 * flashcard/quiz stub buttons — those arrive with 4c/3d/3c.
 */

import { useState } from 'react';
import { Alert, Box, Button, Stack } from '@mui/material';

import { EXPLAIN_SIMPLER_TEXT, GO_DEEPER_TEXT } from './types';

export interface MessageActionsProps {
  text: string;
  onSend(text: string): void;
}

export function MessageActions({ text, onSend }: MessageActionsProps) {
  const [copyFailed, setCopyFailed] = useState(false);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopyFailed(false);
    } catch {
      // Clipboard unavailable/denied: banner, never a crash (failure table).
      setCopyFailed(true);
    }
  };

  return (
    <Box data-testid="message-actions">
      <Stack direction="row" spacing={1} sx={{ mt: 0.5, flexWrap: 'wrap' }}>
        <Button size="small" variant="outlined" onClick={() => void copy()}>
          Copy
        </Button>
        <Button size="small" variant="outlined" onClick={() => onSend(EXPLAIN_SIMPLER_TEXT)}>
          Explain simpler
        </Button>
        <Button size="small" variant="outlined" onClick={() => onSend(GO_DEEPER_TEXT)}>
          Go deeper
        </Button>
      </Stack>
      {copyFailed && (
        <Alert severity="error" role="alert" data-testid="copy-error" sx={{ mt: 1 }}>
          Copy failed.
        </Alert>
      )}
    </Box>
  );
}
