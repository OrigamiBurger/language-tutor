/**
 * Composer (1c decision 9 — CHAT-8 partial): multiline textarea; Enter sends,
 * Shift+Enter newlines (MUI v9 types `onKeyDown` on the root div — 0f's
 * recorded deviation); empty/whitespace send blocked client-side and
 * over-length (> 32,000 after strip) blocked with a specific message, so
 * 1b's 400 is unreachable from the UI (1b decision 11 bounds mirrored).
 * Text over the 2,000-char threshold shows a warning strip; sending
 * over-threshold text opens a confirm dialog ("Send as-is" / "Cancel") —
 * CHAT-8's warn-and-confirm lands here; the summarize action is 1d.
 * While streaming: composer disabled, Stop visible (0f decision 6 / 1b's
 * failure table).
 */

import { useState, type KeyboardEvent as ReactKeyboardEvent, type Ref as ReactRef } from 'react';
import {
  Alert,
  Box,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogContentText,
  DialogTitle,
  TextField,
} from '@mui/material';

import { LONG_PASTE_THRESHOLD, MAX_TEXT } from './types';

export interface ComposerProps {
  value: string;
  onChange(value: string): void;
  onSend(text: string): void;
  streaming: boolean;
  onStop(): void;
  /** Regenerate (1c decision 3): rendered after Stop while available
   *  (stopped partial / failed turn / reload ending at a row). */
  onRegenerate?: () => void;
  regenerateEnabled?: boolean;
  /** 1e decision 5: the recap pill's Continue focuses the composer — an
   *  additive ref passthrough (MUI forwards it to the textarea). */
  inputRef?: ReactRef<HTMLTextAreaElement>;
}

export function Composer({
  value,
  onChange,
  onSend,
  streaming,
  onStop,
  onRegenerate,
  regenerateEnabled,
  inputRef,
}: ComposerProps) {
  const [confirmOpen, setConfirmOpen] = useState(false);
  const stripped = value.trim();
  const overLength = stripped.length > MAX_TEXT;
  const longPaste = stripped.length > LONG_PASTE_THRESHOLD && !overLength;
  const canSend = stripped.length > 0 && !overLength && !streaming;

  const attemptSend = () => {
    if (!canSend) return;
    if (longPaste) {
      setConfirmOpen(true); // decision 9: warn + confirm, never hard-block
      return;
    }
    onSend(stripped);
  };

  const onKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    if (event.key !== 'Enter' || event.shiftKey) return;
    // Only from the textarea itself: Enter on a focused button is already
    // that button's activation — handling both would double-send (G-9).
    if ((event.target as HTMLElement).tagName !== 'TEXTAREA') return;
    event.preventDefault(); // Enter sends; Shift+Enter falls through to a newline
    attemptSend();
  };

  return (
    <Box data-testid="composer" onKeyDown={onKeyDown}>
      {longPaste && (
        <Alert severity="warning" data-testid="paste-warning" sx={{ mb: 1 }}>
          That&apos;s a long message ({stripped.length.toLocaleString()} characters). Send it as-is,
          or edit it first.
        </Alert>
      )}
      {overLength && (
        <Alert severity="error" data-testid="length-error" sx={{ mb: 1 }}>
          Messages are limited to {MAX_TEXT.toLocaleString()} characters — please shorten your
          message.
        </Alert>
      )}
      <Box sx={{ display: 'flex', gap: 1, alignItems: 'flex-start' }}>
        <TextField
          label="Message"
          placeholder="Ask a question — Enter sends, Shift+Enter adds a newline."
          value={value}
          onChange={(event) => onChange(event.target.value)}
          multiline
          minRows={2}
          fullWidth
          disabled={streaming}
          inputRef={inputRef}
        />
        <Button onClick={attemptSend} disabled={!canSend} data-testid="send-button">
          Send
        </Button>
        {streaming && (
          <Button onClick={onStop} color="error" data-testid="stop-button">
            Stop
          </Button>
        )}
        {regenerateEnabled === true && onRegenerate !== undefined && (
          <Button onClick={onRegenerate} data-testid="regenerate-button">
            Regenerate
          </Button>
        )}
      </Box>
      <Dialog open={confirmOpen} onClose={() => setConfirmOpen(false)}>
        <DialogTitle>Send this long message?</DialogTitle>
        <DialogContent>
          <DialogContentText data-testid="send-confirm-text">
            Your message is over {LONG_PASTE_THRESHOLD.toLocaleString()} characters. You can send it
            as-is or cancel and edit it.
          </DialogContentText>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setConfirmOpen(false)}>Cancel</Button>
          <Button
            onClick={() => {
              setConfirmOpen(false);
              onSend(stripped);
            }}
          >
            Send as-is
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
}
